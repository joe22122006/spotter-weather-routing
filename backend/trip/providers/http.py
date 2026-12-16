import requests
from django.conf import settings


class ProviderError(Exception):
    """A third-party API failed or answered with something unusable."""


_session = requests.Session()


def get_json(url, params=None, timeout=None):
    try:
        resp = _session.get(
            url,
            params=params,
            timeout=timeout or settings.HTTP_TIMEOUT,
            headers={"User-Agent": settings.HTTP_USER_AGENT},
        )
    except requests.RequestException as exc:
        raise ProviderError(f"Could not reach {url.split('/')[2]}: {exc.__class__.__name__}") from exc
    if resp.status_code == 429:
        raise ProviderError(f"{url.split('/')[2]} rate limit reached. Try again in a minute.")
    if resp.status_code >= 400:
        raise ProviderError(f"{url.split('/')[2]} answered {resp.status_code}: {resp.text[:200]}")
    try:
        return resp.json()
    except ValueError as exc:
        raise ProviderError(f"{url.split('/')[2]} sent invalid JSON") from exc
