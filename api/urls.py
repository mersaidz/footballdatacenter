from django.urls import include, path
from rest_framework.routers import SimpleRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from director import api as director
from medical import api as medical
from planning import api as planning
from wearables import api as wearables
from zones import api as zones
from wellness import api as wellness

from . import views, views_app

club_router = SimpleRouter()
club_router.register('teams', views.TeamViewSet, basename='team')
club_router.register('players', views.PlayerViewSet, basename='player')
club_router.register('matches', views.MatchViewSet, basename='match')
club_router.register('loads', views.PlayerLoadViewSet, basename='load')
club_router.register('availability', views.AvailabilityViewSet, basename='availability')
club_router.register('injuries', medical.InjuryViewSet, basename='injury')
club_router.register('identities', views.ExternalIdentityViewSet, basename='identity')
club_router.register('periods', views.ActivityPeriodViewSet, basename='period')
club_router.register('metrics/definitions', views.MetricDefinitionViewSet, basename='metric-definition')
club_router.register('metrics/requests', views.MetricRequestViewSet, basename='metric-request')
club_router.register('sessions', views_app.SessionViewSet, basename='session')
club_router.register('metric-sets', views.MetricSetViewSet, basename='metric-set')

urlpatterns = [
    path('auth/token/', TokenObtainPairView.as_view(), name='token_obtain'),
    path('auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('me/', views.MeView.as_view(), name='me'),
    path('clubs/', views.MyClubsView.as_view(), name='my_clubs'),
    path('clubs/<int:club_id>/metrics/catalogue/', views.MetricCatalogueView.as_view(), name='metric_catalogue'),
    path('clubs/<int:club_id>/squad-status/', views_app.SquadStatusView.as_view(), name='squad_status'),
    path('clubs/<int:club_id>/logo/', views_app.ClubLogoView.as_view(), name='club_logo'),
    path('clubs/<int:club_id>/load-settings/', views_app.LoadSettingsView.as_view(), name='club_load_settings'),
    path('clubs/<int:club_id>/load-settings/suggest/', views_app.SuggestTargetsView.as_view(), name='club_load_suggest'),
    path('clubs/<int:club_id>/reports/match/<int:pk>.<str:fmt>', views_app.MatchReportView.as_view(), name='match_report'),
    path('clubs/<int:club_id>/reports/daily.<str:fmt>', views_app.DailyReportView.as_view(), name='daily_report'),
    path('clubs/<int:club_id>/reports/session/<int:pk>.<str:fmt>', views_app.SessionReportView.as_view(), name='session_report'),
    path('clubs/<int:club_id>/reports/week.<str:fmt>', views_app.WeeklyReportView.as_view(), name='weekly_report'),
    path('clubs/<int:club_id>/microcycle/', views_app.MicrocycleView.as_view(), name='microcycle'),
    path('clubs/<int:club_id>/players/<int:pk>/load-history/', views_app.PlayerHistoryView.as_view(), name='load_history'),
    path('clubs/<int:club_id>/players/<int:pk>/heart/', views_app.PlayerHeartView.as_view(), name='player_heart'),
    path('clubs/<int:club_id>/plans/', planning.PlansView.as_view(), name='plans'),
    path('clubs/<int:club_id>/plans/parse/', planning.ParseView.as_view(), name='plans_parse'),
    path('clubs/<int:club_id>/plans/copy-week/', planning.CopyWeekView.as_view(), name='plans_copy_week'),
    path('clubs/<int:club_id>/plans/season/', planning.SeasonView.as_view(), name='plans_season'),
    path('clubs/<int:club_id>/plans/library/', planning.LibraryView.as_view(), name='plans_library'),
    path('clubs/<int:club_id>/wearables/', wearables.ClubWearablesView.as_view(), name='club_wearables'),
    path('clubs/<int:club_id>/director/', director.OverviewView.as_view(), name='director'),
    path('clubs/<int:club_id>/venues/', zones.VenuesView.as_view(), name='venues'),
    path('clubs/<int:club_id>/venues/<int:pk>/', zones.VenueView.as_view(), name='venue'),
    path('clubs/<int:club_id>/sessions/<int:sid>/zones/', zones.SessionZonesView.as_view(), name='session_zones'),
    path('clubs/<int:club_id>/players/<int:pk>/zones/', zones.PlayerZonesView.as_view(), name='player_zones'),
    path('clubs/<int:club_id>/zones/export.xlsx', zones.ExportView.as_view(), name='zones_export'),
    path('clubs/<int:club_id>/reports/director.pdf', director.ReportView.as_view(), name='director_pdf'),
    path('clubs/<int:club_id>/wearables/sync/', wearables.ClubWearablesView.as_view(), name='club_wearables_sync'),
    path('clubs/<int:club_id>/players/<int:pk>/recovery/', wearables.PlayerRecoveryView.as_view(), name='player_recovery'),
    path('clubs/<int:club_id>/plans/export.xlsx', planning.ExportView.as_view(), name='plans_export'),
    path('clubs/<int:club_id>/plans/<int:pk>/', planning.PlanView.as_view(), name='plan'),
    path('clubs/<int:club_id>/wellness/', wellness.SquadWellnessView.as_view(), name='squad_wellness'),
    path('clubs/<int:club_id>/rpe/', wellness.StaffRpeView.as_view(), name='staff_rpe'),
    path('clubs/<int:club_id>/players/<int:pk>/wellness/', wellness.PlayerWellnessView.as_view(), name='player_wellness'),
    path('clubs/<int:club_id>/player-links/', wellness.PlayerLinksView.as_view(), name='player_links'),
    path('clubs/<int:club_id>/player-links/<int:pk>/revoke/', wellness.RevokePlayerLinkView.as_view(), name='revoke_player_link'),
    path('clubs/<int:club_id>/', include(club_router.urls)),
    path('p/<str:token>/', wellness.PlayerHomeView.as_view(), name='player_home'),
    path('p/<str:token>/manifest/', wellness.PlayerManifestView.as_view(), name='player_manifest'),
    path('p/<str:token>/checkin/', wellness.PlayerCheckinView.as_view(), name='player_checkin'),
    path('p/<str:token>/rpe/', wellness.PlayerRpeView.as_view(), name='player_rpe'),
    path('p/<str:token>/wearables/', wearables.PlayerWearablesView.as_view(), name='player_wearables'),
    path('p/<str:token>/wearables/<str:provider>/connect/', wearables.PlayerWearableConnectView.as_view(), name='player_wearable_connect'),
    path('p/<str:token>/wearables/<str:provider>/disconnect/', wearables.PlayerWearableDisconnectView.as_view(), name='player_wearable_disconnect'),
    path('wearables/<str:provider>/callback/', wearables.CallbackView.as_view(), name='wearable_callback'),
]
