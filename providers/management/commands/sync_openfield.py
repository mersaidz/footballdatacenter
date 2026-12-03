"""
Pull activities and per-athlete load from Catapult OpenField.

  python manage.py sync_openfield --club demo --team "First Team" --days 90
  python manage.py sync_openfield --club demo --hsr-threshold 21 --sprint-threshold 24   # once
  python manage.py sync_openfield --club demo --team "First Team" --from 2026-09-01 --to 2026-11-30

Token: ProviderAccount.api_key for the club, else OPENFIELD_API_TOKEN from .env.
A club's own token is entered once, hidden, and stored encrypted (never in .env or the shell history):

  python manage.py sync_openfield --club elimai --create-club --set-token
Read-only — the token only needs "Summary Data" scope.
"""
from datetime import datetime, time, timedelta, timezone

from django.core.management.base import BaseCommand, CommandError

from clubs.models import Club, Team
from providers.connectors.openfield import OpenFieldConnector, OpenFieldError
from providers.models import Provider, ProviderAccount
from providers.services.physical_ingest import ingest_physical


def _day(value: str, end_of_day=False) -> datetime:
    d = datetime.strptime(value, '%Y-%m-%d').date()
    return datetime.combine(d, time.max if end_of_day else time.min, tzinfo=timezone.utc)


class Command(BaseCommand):
    help = 'Sync activities and player load from Catapult OpenField (read-only).'

    def add_arguments(self, parser):
        parser.add_argument('--club', required=True, help='Club slug')
        parser.add_argument('--create-club', action='store_true')
        parser.add_argument('--set-token', action='store_true',
                            help="Ask for this club's OpenField API token (hidden input) and store it encrypted")
        parser.add_argument('--team', default='First Team', help="Club's own team these athletes belong to")
        parser.add_argument('--days', type=int, default=90, help='Look-back window (ignored with --from)')
        parser.add_argument('--from', dest='date_from', help='YYYY-MM-DD')
        parser.add_argument('--to', dest='date_to', help='YYYY-MM-DD (default today)')
        parser.add_argument('--region', help='eu / us / au (default from account or OPENFIELD_REGION)')
        parser.add_argument('--hsr-threshold', type=float,
                            help='km/h where OpenField Band 5 starts (saved for the club, e.g. 21)')
        parser.add_argument('--no-zones', action='store_true', help="Don't count pitch zones of new matches")
        parser.add_argument('--sprint-threshold', type=float,
                            help='km/h where OpenField Band 6 starts (saved for the club, e.g. 24)')

    def handle(self, *args, **opts):
        club = Club.objects.filter(slug=opts['club']).first()
        if club is None:
            if not opts['create_club']:
                raise CommandError(f"Club '{opts['club']}' not found (use --create-club)")
            club = Club.objects.create(slug=opts['club'], name=opts['club'].replace('-', ' ').title())

        team, created = Team.objects.get_or_create(club=club, name=opts['team'], defaults={'is_own': True})
        if not team.is_own:
            team.is_own = True
            team.save(update_fields=['is_own', 'updated_at'])
        if created:
            self.stdout.write(f'Created own team "{team.name}"')

        account, _ = ProviderAccount.objects.get_or_create(club=club, provider=Provider.CATAPULT_OPENFIELD)
        if opts['set_token']:
            import getpass
            token = getpass.getpass(f'OpenField API token for {club.name} (input hidden): ').strip()
            if not token:
                raise CommandError('No token entered.')
            account.api_key = token
            account.save(update_fields=['api_key', 'updated_at'])
            self.stdout.write(self.style.SUCCESS('Token saved (encrypted).'))
        changed = False
        for opt, key in (('hsr_threshold', 'hsr_threshold_kmh'), ('sprint_threshold', 'sprint_threshold_kmh')):
            if opts[opt] is not None:
                account.config[key] = opts[opt]
                changed = True
        if changed:
            account.save(update_fields=['config', 'updated_at'])
        if not account.config.get('hsr_threshold_kmh'):
            self.stdout.write(self.style.WARNING(
                'Speed thresholds unknown: pass --hsr-threshold/--sprint-threshold once '
                '(values from OpenField → Settings → Bands).'))

        end = _day(opts['date_to'], end_of_day=True) if opts['date_to'] else datetime.now(timezone.utc)
        start = _day(opts['date_from']) if opts['date_from'] else end - timedelta(days=opts['days'])

        try:
            connector = OpenFieldConnector(account, region=opts['region'])
            summary = ingest_physical(club, connector, team, start, end)
        except OpenFieldError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            f'{summary.activities} activities → {summary.sessions_created} sessions created, '
            f'{summary.sessions_updated} updated, {summary.linked_to_matches} linked to matches, '
            f'{summary.loads} player loads ({summary.flagged} with GPS speed outliers flagged)'
        )
        self.stdout.write(
            f'{summary.periods} periods stored, {summary.period_loads} period loads, '
            f'{summary.periods_to_review} periods need review (GET /api/clubs/<id>/periods/?needs_review=true)'
        )
        self.stdout.write(f'Metric catalogue: {summary.catalogue} parameters available, '
                          f'{summary.custom_metrics} extra metrics tracked (python manage.py metrics --help)')
        cfg = account.config
        if cfg.get('hsr_threshold_kmh'):
            self.stdout.write(f"Thresholds: HSR > {cfg['hsr_threshold_kmh']} km/h, "
                              f"sprint > {cfg.get('sprint_threshold_kmh', '?')} km/h")
        for err in summary.errors:
            self.stderr.write(self.style.ERROR(err))
        if not opts.get('no_zones'):
            # Pitch zones of matches not counted yet (needs a home venue in Settings → Venues).
            from zones import services as zsvc
            from zones.models import Venue
            if Venue.objects.filter(club=club, is_home=True).exists():
                for s in zsvc.pending_sessions(club, start.date() if hasattr(start, 'date') else start):
                    try:
                        mz = zsvc.compute_session(s)
                        self.stdout.write(f'Pitch zones: {s.name} — {mz.players.count()} players'
                                          f'{"" if mz.direction_checked else " (check the attacking direction)"}')
                    except zsvc.ZonesError as e:
                        self.stdout.write(f'Pitch zones: {s.name} skipped — {e}')
            else:
                self.stdout.write('Pitch zones: add the home venue in Settings → Venues to count them.')
        style = self.style.SUCCESS if not summary.errors else self.style.WARNING
        self.stdout.write(style(f'Done ({start:%Y-%m-%d} → {end:%Y-%m-%d}), {len(summary.errors)} errors'))
