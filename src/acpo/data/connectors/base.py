"""Interface commune des connecteurs et client HTTP prudent."""

from __future__ import annotations

import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass

from acpo import __version__
from acpo.core.errors import DataImportError

log = logging.getLogger(__name__)

USER_AGENT = f"ACPO/{__version__} (logiciel d'analyse de portefeuille)"
MAX_RESPONSE_BYTES = 10 * 1024 * 1024

Fetcher = Callable[[str], bytes]


@dataclass(slots=True)
class PoliteFetcher:
    """Client HTTP qui respecte un délai minimal entre requêtes (Crawl-delay)."""

    min_interval_s: float = 10.0
    timeout_s: float = 30.0
    _last: float = 0.0

    def __call__(self, url: str) -> bytes:
        wait = self._last + self.min_interval_s - time.monotonic()
        if self._last and wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                   "Accept-Language": "fr"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                data: bytes = resp.read(MAX_RESPONSE_BYTES + 1)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise DataImportError(f"Source inaccessible ({url}) : {exc}") from exc
        finally:
            self._last = time.monotonic()
        if len(data) > MAX_RESPONSE_BYTES:
            raise DataImportError(f"Réponse trop volumineuse : {url}")
        log.info("Téléchargé %s (%d octets)", url, len(data))
        return data
