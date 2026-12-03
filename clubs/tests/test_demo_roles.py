import io

import pytest
from django.core.management import CommandError, call_command

from accounts.models import User
from clubs.models import StaffMembership


@pytest.mark.django_db
def test_demo_roles(club, settings, monkeypatch):
    settings.DEBUG = True
    monkeypatch.setattr('sys.stdin', io.StringIO('roles-pass-123\n'))
    call_command('demo_roles', club=club.slug, password_stdin=True, stdout=io.StringIO())
    assert StaffMembership.objects.filter(club=club, user__email__endswith='@roles.local').count() == len(StaffMembership.Role.values)
    assert User.objects.get(email='head-coach@roles.local').check_password('roles-pass-123')
    call_command('demo_roles', club=club.slug, remove=True, stdout=io.StringIO())
    assert not User.objects.filter(email__endswith='@roles.local').exists()


@pytest.mark.django_db
def test_demo_roles_refused_when_hosted(club, settings):
    settings.DEBUG = False
    with pytest.raises(CommandError):
        call_command('demo_roles', club=club.slug, password_stdin=True, stdout=io.StringIO())
