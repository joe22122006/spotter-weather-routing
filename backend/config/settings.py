"""Settings. Everything deploy-specific comes from environment variables.

The app is stateless: no database, only an in-memory cache for API responses.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BASE_DIR.parent
FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", REPO_DIR / "frontend" / "dist"))


def env_list(name, default=""):
    return [v.strip() for v in os.getenv(name, default).split(",") if v.strip()]


SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-not-secret")
DEBUG = os.getenv("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,.onrender.com")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "trip",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
DATABASES = {}
TEMPLATES = []

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "OPTIONS": {"MAX_ENTRIES": 20000},
    }
}

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# The built React app is served from the site root (index.html, /assets/...).
WHITENOISE_ROOT = FRONTEND_DIST if FRONTEND_DIST.exists() else None

# Vite dev server runs on :5173 and calls the API on :8000.
CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")

# Room for the forecasts a browser sends back when Open-Meteo refuses this server.
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
}

# OpenStreetMap tiles are refused without a Referer header.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

USE_TZ = True
TIME_ZONE = "UTC"

# External services (all free, no API key needed).
ROUTING_URL = os.getenv("ROUTING_URL", "https://router.project-osrm.org")
WEATHER_URL = os.getenv("WEATHER_URL", "https://api.open-meteo.com/v1/forecast")
GEOCODE_URL = os.getenv("GEOCODE_URL", "https://photon.komoot.io/api/")
# Backups when Photon can't be reached. Open-Meteo also serves suggestions;
# Nominatim only resolves a finished place name (its policy forbids type-ahead).
GEOCODE_FALLBACK_URL = os.getenv("GEOCODE_FALLBACK_URL", "https://geocoding-api.open-meteo.com/v1/search")
NOMINATIM_URL = os.getenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org/search")
GEOCODE_TIMEOUT = float(os.getenv("GEOCODE_TIMEOUT", "6"))
# Seconds between Nominatim calls (one gunicorn worker), keeping under its 1 request/s policy.
NOMINATIM_MIN_INTERVAL = float(os.getenv("NOMINATIM_MIN_INTERVAL", "1.1"))
HTTP_USER_AGENT = os.getenv("HTTP_USER_AGENT", "weather-aware-truck-routing/1.0")
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "20"))

# Truck model.
TRUCK_MAX_MPH = float(os.getenv("TRUCK_MAX_MPH", "65"))

LOGGING = {
    "version": 1,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.getenv("LOG_LEVEL", "INFO")},
}
