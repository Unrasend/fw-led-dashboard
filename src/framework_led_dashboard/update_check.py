"""Is a newer release out? The settings window asks when it opens, at most once a day.

One HEAD request to github.com: where does releases/latest point? The answer is a redirect to
/releases/tag/vX.Y.Z, which is all that is read; nothing is downloaded and nothing is sent but
the request itself. The answer is kept in the cache folder for a day. Nothing is ever installed
from here: the window only shows the version and a button that opens the README's update
section. `check_for_updates = false` in config.toml turns the check off.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .config import ConfigError, load_config
from .version import VERSION

REPOSITORY_URL = "https://github.com/Unrasend/fw-led-dashboard"
LATEST_RELEASE_URL = f"{REPOSITORY_URL}/releases/latest"
UPDATE_URL = f"{REPOSITORY_URL}#update"  # the README section with the update command
CHECK_INTERVAL_SECONDS = 24 * 60 * 60
REQUEST_TIMEOUT_SECONDS = 4.0
MAX_CACHE_BYTES = 1024
_TAG = re.compile(r"/releases/tag/v(\d+(?:\.\d+){1,3})$")


def parse_version(text: object) -> tuple[int, ...] | None:
    """(1, 7, 0) for "1.7.0" or "v1.7.0"; None for anything that is not a plain version."""
    if not isinstance(text, str) or not re.fullmatch(r"v?\d+(\.\d+){1,3}", text.strip()):
        return None
    return tuple(int(part) for part in text.strip().lstrip("v").split("."))


def is_newer(latest: str, current: str) -> bool:
    latest_parts, current_parts = parse_version(latest), parse_version(current)
    return latest_parts is not None and current_parts is not None and latest_parts > current_parts


def version_from_release_url(url: object) -> str | None:
    """"1.7.0" from https://github.com/Unrasend/fw-led-dashboard/releases/tag/v1.7.0."""
    if not isinstance(url, str):
        return None
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "github.com":
        return None
    match = _TAG.search(parsed.path)
    return match.group(1) if match else None


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args: object, **_kwargs: object) -> None:
        return None  # the redirect itself is the answer


def fetch_latest_version(url: str = LATEST_RELEASE_URL) -> str | None:
    """The latest release's version, or None when GitHub cannot be asked or answers oddly."""
    request = Request(url, method="HEAD", headers={"User-Agent": f"framework-led-dashboard/{VERSION}"})
    try:
        with build_opener(_NoRedirect).open(request, timeout=REQUEST_TIMEOUT_SECONDS):
            return None  # no redirect: there is no release to point at
    except HTTPError as answer:
        if answer.code not in (301, 302, 303, 307, 308):
            return None
        return version_from_release_url(answer.headers.get("Location"))
    except (OSError, ValueError):
        return None


def default_cache_path() -> Path:
    base = os.environ.get("XDG_CACHE_HOME", "")
    root = Path(base) if base and Path(base).is_absolute() else Path.home() / ".cache"
    return root / "framework-led-dashboard" / "update.json"


def default_config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME", "")
    root = Path(base) if base and Path(base).is_absolute() else Path.home() / ".config"
    return root / "framework-led-dashboard" / "config.toml"


def update_checks_enabled(config_path: Path | None = None) -> bool:
    """`check_for_updates` of the config; on, like its default, when the config cannot be read."""
    try:
        return load_config(config_path or default_config_path()).check_for_updates
    except (ConfigError, OSError):
        return True


class UpdateChecker:
    """`newer_version()` is the latest release when it is newer than this copy, else None."""

    def __init__(
        self,
        *,
        current: str = VERSION,
        cache_path: Path | None = None,
        fetch: Callable[[], str | None] = fetch_latest_version,
        interval_seconds: float = CHECK_INTERVAL_SECONDS,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._current = current
        self._cache_path = cache_path or default_cache_path()
        self._fetch = fetch
        self._interval = interval_seconds
        self._clock = clock

    def newer_version(self) -> str | None:
        latest = self._latest()
        return latest if latest is not None and is_newer(latest, self._current) else None

    def _latest(self) -> str | None:
        now = self._clock()
        cached = self._load()
        if cached is not None and 0 <= now - cached[1] < self._interval:
            return cached[0]
        fetched = self._fetch()
        if fetched is None or parse_version(fetched) is None:
            # Offline or an odd answer: what was known before still stands; ask again next time.
            return None if cached is None else cached[0]
        self._save(fetched, now)
        return fetched

    def _load(self) -> tuple[str, float] | None:
        try:
            with self._cache_path.open("rb") as cache_file:
                body = cache_file.read(MAX_CACHE_BYTES + 1)
            raw = json.loads(body) if len(body) <= MAX_CACHE_BYTES else None
        except (OSError, ValueError):
            return None
        if not isinstance(raw, dict):
            return None
        latest, checked_at = raw.get("latest"), raw.get("checked_at")
        if parse_version(latest) is None:
            return None
        if isinstance(checked_at, bool) or not isinstance(checked_at, (int, float)):
            return None
        return str(latest), float(checked_at)

    def _save(self, latest: str, now: float) -> None:
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            temporary = self._cache_path.with_suffix(f"{self._cache_path.suffix}.tmp")
            temporary.write_text(
                json.dumps({"latest": latest, "checked_at": now}, separators=(",", ":")),
                encoding="utf-8",
            )
            temporary.replace(self._cache_path)
        except OSError:
            pass  # without a cache it simply asks again next time
