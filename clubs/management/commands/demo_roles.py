"""
One test login per staff role, to see the platform the way each of them does.

  python manage.py demo_roles --club demo            # asks one password for all of them
  python manage.py demo_roles --club demo --remove   # delete these test logins again

Logins are <role>@roles.local (head-coach@roles.local, doctor@roles.local, ...). Only on a local
copy (DEBUG=True): test logins with a shared password must never exist on the hosted platform.
"""
import getpass

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from clubs.models import Club, StaffMembership

DOMAIN = 'roles.local'


def email_for(role: str) -> str:
    return f"{role.replace('_', '-')}@{DOMAIN}"


class Command(BaseCommand):
    help = 'Create (or remove) one test login per staff role.'

    def add_arguments(self, parser):
        parser.add_argument('--club', required=True)
        parser.add_argument('--remove', action='store_true')
        parser.add_argument('--password-stdin', action='store_true', help='Read the password from stdin (tests)')

    def handle(self, *args, **o):
        if o['remove']:
            n, _ = User.objects.filter(email__endswith='@' + DOMAIN).delete()
            self.stdout.write(self.style.SUCCESS(f'Removed the test logins ({n} rows).'))
            return
        if not settings.DEBUG:
            raise CommandError('Test logins are for a local copy only (DEBUG=True).')
        club = Club.objects.filter(slug=o['club']).first()
        if club is None:
            raise CommandError(f"Club '{o['club']}' not found")
        if o['password_stdin']:
            password = input().strip()
        else:
            password = getpass.getpass('One password for all test logins (10+ characters): ')
            if password != getpass.getpass('Repeat password: '):
                raise CommandError('Passwords do not match.')
        if len(password) < 10:
            raise CommandError('Use at least 10 characters.')
        with transaction.atomic():
            for role, label in StaffMembership.Role.choices:
                email = email_for(role)
                user = User.objects.filter(email=email).first() or User(email=email)
                user.full_name, user.language = f'Test · {label}', 'ru'
                user.set_password(password)
                user.save()
                StaffMembership.objects.update_or_create(user=user, club=club, defaults={'role': role, 'is_active': True})
        self.stdout.write(self.style.SUCCESS(f'Test logins at {club.name}:'))
        for role, label in StaffMembership.Role.choices:
            self.stdout.write(f'  {email_for(role):34} {label}')
        self.stdout.write('Use a private window (or another browser) per role to stay logged in as two at once.')
        self.stdout.write('Remove them with: python manage.py demo_roles --club ' + club.slug + ' --remove')
