import certifi
import urllib3
from django.conf import settings

from planner.exceptions import UpstreamError

# One pool per process: keeps the TLS connections open between requests.
_pool = urllib3.PoolManager(ca_certs=certifi.where())
# A single retry, for connections the server closed while they were idle.
_retry = urllib3.Retry(total=1, respect_retry_after_header=False)


def get_json(url, params):
    """GET a JSON object or list. 4xx bodies are returned: OSRM explains errors in them."""
    try:
        response = _pool.request(
            "GET",
            url,
            fields=params,
            headers={"User-Agent": settings.HTTP_USER_AGENT, "Accept-Encoding": "gzip"},
            timeout=settings.HTTP_TIMEOUT_SECONDS,
            retries=_retry,
        )
        if response.status == 429 or response.status >= 500:
            raise UpstreamError(f"Map service returned HTTP {response.status}.")
        return response.json()
    except (urllib3.exceptions.HTTPError, ValueError) as exc:
        raise UpstreamError("Map service is unavailable, please try again.") from exc
