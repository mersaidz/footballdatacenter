"""
Wearables.

Player (personal link):
  GET  /api/p/<token>/wearables/                     which devices he can connect and which are connected
  POST /api/p/<token>/wearables/<provider>/connect/  → {url} of the provider's consent page
  POST /api/p/<token>/wearables/<provider>/disconnect/
OAuth:
  GET  /api/wearables/<provider>/callback/?code&state
Staff (S&C, medical: Cap.VIEW_WELLNESS_DETAILS):
  GET  /clubs/{id}/wearables/            connections, last sync, errors
  POST /clubs/{id}/wearables/sync/       fetch the last nights now
  GET  /clubs/{id}/players/{pid}/recovery/?days=28
"""
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.html import escape
from django.utils.translation import gettext as _
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import generics

from api.permissions import ClubScopedMixin, HasClubCapability
from clubs.models import Player
from clubs.permissions import Cap
from wellness.api import PlayerThrottle, _PlayerView

from . import services as svc
from .clients import CLIENTS, WearableError
from .models import WearableAuthState, WearableConnection


def _client(provider):
    if provider not in CLIENTS:
        raise NotFound()
    return CLIENTS[provider]


def _conn_dict(c: WearableConnection | None, provider: str) -> dict:
    return {'provider': provider, 'configured': CLIENTS[provider].configured, 'connected': bool(c and c.is_active),
            'last_sync_at': c.last_sync_at.isoformat() if c and c.last_sync_at else None,
            'needs_reconnect': bool(c and c.last_error in ('reconnect', 'forbidden'))}


class PlayerWearablesView(_PlayerView):
    def get(self, request, token):
        conns = {c.provider: c for c in WearableConnection.objects.filter(player=self.player)}
        return Response({'devices': [_conn_dict(conns.get(p), p) for p in CLIENTS]})


class PlayerWearableConnectView(_PlayerView):
    def post(self, request, token, provider):
        client = _client(provider)
        if not client.configured:
            raise ValidationError(_('The club has not set up this device yet.'))
        return Response({'url': client.authorization_url(WearableAuthState.issue(self.player, provider))})


class PlayerWearableDisconnectView(_PlayerView):
    def post(self, request, token, provider):
        _client(provider)
        WearableConnection.objects.filter(player=self.player, provider=provider).delete()   # tokens gone; past nights stay
        return Response({'disconnected': True})


PAGE = ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>FDC</title><body style="font-family:system-ui;background:#141415;color:#ededed;display:grid;place-items:center;'
        'min-height:90vh;margin:0;padding:16px;text-align:center"><div><h2>{title}</h2><p style="color:#a1a1a6">{text}</p></div>')


class CallbackView(APIView):
    authentication_classes = ()
    permission_classes = (AllowAny,)
    throttle_classes = (PlayerThrottle,)

    def get(self, request, provider):
        client = _client(provider)
        page = lambda title, text, status=200: HttpResponse(PAGE.format(title=escape(title), text=escape(text)), status=status)  # noqa: E731
        st = WearableAuthState.take(request.query_params.get('state'))
        if request.query_params.get('error'):
            return page(_('Not connected'), _('You did not allow access. You can try again from your link.'), 400)
        if st is None or st.provider != provider or not request.query_params.get('code'):
            return page(_('Link expired'), _('Start again from your personal link.'), 400)
        try:
            data = client.exchange(request.query_params['code'])
        except WearableError:
            return page(_('Not connected'), _('The device service did not answer. Try again in a minute.'), 502)
        conn, _created = WearableConnection.objects.get_or_create(club=st.player.club, player=st.player, provider=provider)
        client.store_tokens(conn, data)
        conn.is_active, conn.last_error = True, ''
        conn.save()
        svc.sync(conn, days=28)
        return page(_('Connected'), _('Your {name} is connected. You can close this page.').format(name=provider.capitalize()))


class ClubWearablesView(ClubScopedMixin, generics.GenericAPIView):
    permission_classes = (HasClubCapability,)
    required_cap = Cap.VIEW_WELLNESS_DETAILS
    write_cap = Cap.VIEW_WELLNESS_DETAILS

    def get(self, request, club_id=None):
        rows = [{'player_id': c.player_id, 'player': c.player.display_name, **_conn_dict(c, c.provider), 'error': c.last_error}
                for c in WearableConnection.objects.filter(club=self.club).select_related('player')]
        return Response({'configured': {p: CLIENTS[p].configured for p in CLIENTS}, 'connections': rows})

    def post(self, request, club_id=None):
        return Response(svc.sync_club(self.club, days=int(request.data.get('days') or 14)))


class PlayerRecoveryView(ClubScopedMixin, generics.GenericAPIView):
    permission_classes = (HasClubCapability,)
    required_cap = Cap.VIEW_WELLNESS_DETAILS

    def get(self, request, club_id=None, pk=None):
        player = get_object_or_404(Player, club=self.club, pk=pk)
        days = max(7, min(120, int(request.query_params.get('days') or 28)))
        return Response(svc.recovery(player, days))
