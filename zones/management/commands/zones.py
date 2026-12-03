from django.core.management.base import BaseCommand, CommandError

from clubs.models import Club
from football.models import TrainingSession
from zones import services as svc


class Command(BaseCommand):
    help = "Count pitch zones of matches from OpenField's 10 Hz data (matches not counted yet, or one --session)."

    def add_arguments(self, parser):
        parser.add_argument('--club', required=True)
        parser.add_argument('--since', help='YYYY-MM-DD')
        parser.add_argument('--session', type=int, help='Recount this session')
        parser.add_argument('--name', help='Only matches whose name contains this, e.g. rebordosa')
        parser.add_argument('--detect-venue', action='store_true',
                            help='Find the pitch from where the players ran (a draft venue per match) instead of the home venue')

    def handle(self, *args, club, since=None, session=None, detect_venue=False, name=None, **kw):
        c = Club.objects.filter(slug=club).first()
        if c is None:
            raise CommandError(f'No club {club!r}')
        sessions = TrainingSession.objects.filter(club=c, pk=session) if session else svc.pending_sessions(c, since)
        if name:
            sessions = TrainingSession.objects.filter(club=c, session_type='match', name__icontains=name)
        sessions = list(sessions.order_by('start'))
        self.stdout.write(f'{len(sessions)} matches. Each reads every player\'s 10 Hz from OpenField: about a minute per match.')
        for k, s in enumerate(sessions, start=1):
            self.stdout.write(f'[{k}/{len(sessions)}] {s.start:%d.%m.%Y} {s.name}')
            self.stdout.flush()

            def progress(done, total):
                self.stdout.write(f'\r  10 Hz downloaded: {done}/{total} players', ending='')
                self.stdout.flush()
                if done == total:
                    self.stdout.write('')
            try:
                if detect_venue:
                    venue, streams = svc.detect_venue(s, progress=progress)
                    gm = venue.geometry()
                    self.stdout.write(f'  pitch from data: {gm["length"]:.0f}×{gm["width"]:.0f} m, corners BL {venue.bl_lat:.6f},{venue.bl_lon:.6f}')
                    mz = svc.compute_session(s, venue=venue, streams=streams)
                else:
                    mz = svc.compute_session(s, progress=progress)
                self.stdout.write(f'  {mz.players.count()} players, attack {mz.attack_first} '
                                  f'({mz.direction_source}{"" if mz.direction_checked else ", check"})')
            except svc.ZonesError as e:
                self.stdout.write(f'  skipped — {e}')
