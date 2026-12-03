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

    def handle(self, *args, club, since=None, session=None, **kw):
        c = Club.objects.filter(slug=club).first()
        if c is None:
            raise CommandError(f'No club {club!r}')
        sessions = TrainingSession.objects.filter(club=c, pk=session) if session else svc.pending_sessions(c, since)
        for s in sessions:
            try:
                mz = svc.compute_session(s)
                self.stdout.write(f'{s.start:%d.%m.%Y} {s.name}: {mz.players.count()} players, attack {mz.attack_first} '
                                  f'({mz.direction_source}{"" if mz.direction_checked else ", check"})')
            except svc.ZonesError as e:
                self.stdout.write(f'{s.start:%d.%m.%Y} {s.name}: skipped — {e}')
