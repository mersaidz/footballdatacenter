"""
Football Data Center — Django settings.

All secrets come from environment variables (see .env.example).
"""
import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')


def env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).lower() in {'1', 'true', 'yes', 'on'}


SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', '')
if not SECRET_KEY:
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured('DJANGO_SECRET_KEY is not set')

DEBUG = env_bool('DJANGO_DEBUG', False)
ALLOWED_HOSTS = [h for h in os.getenv('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',') if h]


def _lan_addresses() -> list[str]:
    """This computer's addresses on the local network, so a phone on the same Wi-Fi can open the dev server."""
    import socket
    found = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(('10.255.255.255', 1))            # picks the outgoing interface; nothing is sent
            found.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        found.update(a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    return sorted(a for a in found if not a.startswith('127.'))


if DEBUG:
    # Development only: the Mac's own Wi-Fi address and its Bonjour name (e.g. mersaid-macbook.local).
    ALLOWED_HOSTS += _lan_addresses() + ['.local']

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'rest_framework_simplejwt.token_blacklist',
    # Local apps — order follows the dependency direction.
    'core',
    'accounts',
    'clubs',
    'football',
    'providers',
    'metrics',
    'wellness',
    'planning',
    'medical',
    'wearables',
    'zones',
    'api',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# DB_ENGINE=sqlite gives a zero-setup local database (single file, fine for one
# club's demo data). PostgreSQL is the production target and what CI tests run on.
if os.getenv('DB_ENGINE', 'postgres').lower() == 'sqlite':
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': os.getenv('SQLITE_PATH', str(BASE_DIR / 'db.sqlite3')),
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.getenv('POSTGRES_DB', 'fdc'),
            'USER': os.getenv('POSTGRES_USER', 'postgres'),
            'PASSWORD': os.getenv('POSTGRES_PASSWORD', ''),
            'HOST': os.getenv('POSTGRES_HOST', '127.0.0.1'),
            'PORT': os.getenv('POSTGRES_PORT', '5432'),
        }
    }

AUTH_USER_MODEL = 'accounts.User'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 10}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Russian first; English for foreign staff and demos abroad; Kazakh for KPL clubs.
# Order of choice per request: ?lang= → the user's saved language → Accept-Language → Russian.
LANGUAGE_CODE = 'ru'
LANGUAGES = [('ru', 'Русский'), ('en', 'English'), ('kk', 'Қазақша')]
LOCALE_PATHS = [BASE_DIR / 'locale']
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
# The web app (frontend/, React) is built into frontend/dist and served from here.
STATICFILES_DIRS = [BASE_DIR / 'frontend' / 'dist']
STATIC_ROOT = BASE_DIR / 'staticfiles'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': ('config.rules.FDCJWTAuthentication',),
    'DEFAULT_PERMISSION_CLASSES': ('rest_framework.permissions.IsAuthenticated',),
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.LimitOffsetPagination',
    'PAGE_SIZE': 100,
}

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=15),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'USER_AUTHENTICATION_RULE': 'config.rules.universal_user_authentication_rule',
}

# Provider connectors
STATSBOMB_OPEN_DATA_BASE_URL = os.getenv(
    'STATSBOMB_OPEN_DATA_BASE_URL',
    'https://raw.githubusercontent.com/statsbomb/open-data/master/data',
)
# Optional local mirror of the open-data repo: speeds up dev and makes ingests reproducible.
STATSBOMB_OPEN_DATA_DIR = os.getenv('STATSBOMB_OPEN_DATA_DIR', '')
PROVIDER_HTTP_TIMEOUT = int(os.getenv('PROVIDER_HTTP_TIMEOUT', '30'))

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'root': {'handlers': ['console'], 'level': os.getenv('LOG_LEVEL', 'INFO')},
}


# Wearables (OAuth apps registered by the club / platform). Empty = the device is not offered to players.
WHOOP_CLIENT_ID = os.getenv('WHOOP_CLIENT_ID', '')
WHOOP_CLIENT_SECRET = os.getenv('WHOOP_CLIENT_SECRET', '')
WHOOP_REDIRECT_URI = os.getenv('WHOOP_REDIRECT_URI', '')
OURA_CLIENT_ID = os.getenv('OURA_CLIENT_ID', '')
OURA_CLIENT_SECRET = os.getenv('OURA_CLIENT_SECRET', '')
OURA_REDIRECT_URI = os.getenv('OURA_REDIRECT_URI', '')
