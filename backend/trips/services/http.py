import hashlib
import json
import logging

import requests
from django.conf import settings
from django.core.cache import cache
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger(__name__)


class UpstreamError(Exception):
    """A third-party API (routing, weather, geocoding) failed or returned junk."""


def _session():
    s = requests.Session()
    # Retry flaky gateways only. A 429 is not retried: it would just burn more of
    # the free quota, and honouring Retry-After could stall a request for minutes.
    retry = Retry(
        total=2,
        backoff_factor=0.6,
        status_forcelist=(500, 502, 503, 504),
        allowed_methods=("GET",),
        respect_retry_after_header=False,
    )
    s.mount("https://", HTTPAdapter(max_retries=retry, pool_maxsize=8))
    s.headers["User-Agent"] = settings.HTTP_USER_AGENT
    return s


session = _session()


def get_json(url, params=None, timeout=20, cache_seconds=None):
    key = None
    if cache_seconds:
        raw = url + json.dumps(params or {}, sort_keys=True)
        key = "http:" + hashlib.sha1(raw.encode()).hexdigest()
        hit = cache.get(key)
        if hit is not None:
            return hit

    host = url.split("/")[2]
    try:
        resp = session.get(url, params=params, timeout=timeout)
    except requests.RequestException as exc:
        log.warning("GET %s failed: %s", url, exc)
        raise UpstreamError(f"Could not reach {host}") from exc

    if resp.status_code == 429:
        log.warning("GET %s -> 429 %s", url, resp.text[:300])
        raise UpstreamError(f"{host} is rate-limiting requests right now. Please try again in a minute.")
    if resp.status_code >= 400:
        log.warning("GET %s -> %s %s", url, resp.status_code, resp.text[:300])
        raise UpstreamError(f"{host} returned HTTP {resp.status_code}")
    try:
        data = resp.json()
    except ValueError as exc:
        raise UpstreamError(f"{host} returned invalid JSON") from exc

    if key:
        cache.set(key, data, cache_seconds)
    return data
