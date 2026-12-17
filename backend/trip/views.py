import logging
import time

from django.conf import settings
from django.http import FileResponse, HttpResponse
from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import service
from .providers import geocode, weather
from .providers.http import ProviderError, RateLimited
from .serializers import PlanRequestSerializer

log = logging.getLogger(__name__)

RATE_LIMITED = ("The free weather service (Open-Meteo) is at its limit for this server, which it shares "
                "with other apps. Wait a minute and plan again. Nothing was planned with missing weather.")
PAST_GRACE_S = 3600
FUTURE_LIMIT_S = 15 * 24 * 3600


@api_view(["POST"])
def plan(request):
    ser = PlanRequestSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    v = ser.validated_data
    dep = v["departure"].timestamp()
    now = time.time()
    if dep < now - PAST_GRACE_S:
        return Response({"departure": ["Departure is in the past."]}, status=400)
    if dep > now + FUTURE_LIMIT_S:
        return Response({"departure": ["Forecasts only reach about 15 days ahead."]}, status=400)
    try:
        result = service.plan(v["origin"], v["destination"], v["departure"], v["load_lb"],
                              int(v["interval_mi"]), v["hos"], now=now, browser_weather=v.get("weather"))
    except weather.BrowserWeatherNeeded as exc:
        # The browser fetches these from Open-Meteo itself (its own limit) and sends them back.
        log.warning("plan rate limited, asking the browser for weather: %s", exc)
        body = {"detail": RATE_LIMITED, "weather_requests": [] if v.get("weather") else exc.requests}
        return Response(body, status=503, headers={"Retry-After": "60"})
    except RateLimited as exc:
        log.warning("plan rate limited: %s", exc)
        return Response({"detail": RATE_LIMITED}, status=503, headers={"Retry-After": "60"})
    except ProviderError as exc:
        log.warning("plan failed: %s", exc)
        return Response({"detail": str(exc)}, status=502)
    return Response(result)


@api_view(["GET"])
def geocode_view(request):
    """?q= gives suggestions; ?q=...&exact=1 resolves one finished place name."""
    q = request.query_params.get("q", "")[:200]
    try:
        if request.query_params.get("exact") in ("1", "true"):
            if not q.strip():
                return Response({"detail": "Enter a place."}, status=400)
            return Response({"results": [geocode.resolve(q)]})
        return Response({"results": geocode.search(q)})
    except geocode.PlaceNotFound as exc:
        return Response({"detail": str(exc)}, status=404)
    except ProviderError as exc:
        log.warning("geocode failed: %s", exc)
        return Response({"detail": geocode.UNAVAILABLE}, status=503)


@api_view(["GET"])
def health(request):
    return Response({"status": "ok"})


def spa_index(request):
    index = settings.FRONTEND_DIST / "index.html"
    if index.exists():
        return FileResponse(open(index, "rb"), content_type="text/html")
    return HttpResponse("Frontend not built. Run `npm run build` in frontend/, or use the Vite dev server on :5173.",
                        content_type="text/plain")
