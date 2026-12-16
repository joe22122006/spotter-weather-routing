import time

import requests
from django.conf import settings


class ProviderError(Exception):
    """A third-party API failed or answered with something unusable."""


class RateLimited(ProviderError):
    """The provider answered 429 even after retrying."""


_session = requests.Session()
RETRY_STATUS = {429, 502, 503, 504}


def get_json(url, params=None, timeout=None, retries=0, backoff=1.0):
    """GET JSON. With retries, waits backoff, 2x backoff, ... on 429/5xx or a dropped connection."""
    host = url.split("/")[2]
    for attempt in range(retries + 1):
        last = attempt == retries
        try:
            resp = _session.get(url, params=params, timeout=timeout or settings.HTTP_TIMEOUT,
                                headers={"User-Agent": settings.HTTP_USER_AGENT})
        except requests.RequestException as exc:
            if last:
                raise ProviderError(f"Could not reach {host}: {exc.__class__.__name__}") from exc
        else:
            if resp.status_code not in RETRY_STATUS or last:
                break
            wait = resp.headers.get("Retry-After", "")
            if wait.isdigit() and int(wait) > 10:  # told to wait longer than is worth holding the request
                break
        time.sleep(backoff * 2 ** attempt)
    if resp.status_code == 429:
        raise RateLimited(f"{host} rate limit reached")
    if resp.status_code >= 400:
        raise ProviderError(f"{host} answered {resp.status_code}: {resp.text[:200]}")
    try:
        return resp.json()
    except ValueError as exc:
        raise ProviderError(f"{host} sent invalid JSON") from exc
