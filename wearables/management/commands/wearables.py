from django.core.management.base import BaseCommand

from clubs.models import Club
from wearables import services as svc


class Command(BaseCommand):
    help = 'Fetch the last nights from every connected Whoop / Oura (run it each morning).'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=3)

    def handle(self, *args, days, **kw):
        for club in Club.objects.all():
            r = svc.sync_club(club, days)
            if r['connections']:
                self.stdout.write(f"{club.name}: {r['connections']} devices, {r['rows']} nights, {r['errors']} errors")
