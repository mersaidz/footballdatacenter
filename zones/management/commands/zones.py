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
        parser.add_argument('--detect-venue', action='store_true',
                            help='Find the pitch from where the players ran (a draft venue per match) instead of the home venue')

    def handle(self, *args, club, since=None, session=None, detect_venue=False, **kw):
        c = Club.objects.filter(slug=club).first()
        if c is None:
            raise CommandError(f'No club {club!r}')
        sessions = TrainingSession.objects.filter(club=c, pk=session) if session else svc.pending_sessions(c, since)
        for s in sessions:
            try:
                if detect_venue:
                    venue, streams = svc.detect_venue(s)
                    gm = venue.geometry()
                    self.stdout.write(f'  pitch from data: {gm["length"]:.0f}×{gm["width"]:.0f} m, corners BL {venue.bl_lat:.6f},{venue.bl_lon:.6f}')
                    mz = svc.compute_session(s, venue=venue, streams=streams)
                else:
                    mz = svc.compute_session(s)
                self.stdout.write(f'{s.start:%d.%m.%Y} {s.name}: {mz.players.count()} players, attack {mz.attack_first} '
                                  f'({mz.direction_source}{"" if mz.direction_checked else ", check"})')
            except svc.ZonesError as e:
                self.stdout.write(f'{s.start:%d.%m.%Y} {s.name}: skipped — {e}')
