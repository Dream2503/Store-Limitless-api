"""On-demand download and verification of the bundled StoreLimitless server.

The Python SDK intentionally ships without the large platform executables.
They are downloaded from the matching public GitHub release only when a
local server is actually needed, then cached outside site-packages.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path
from platform import system
from threading import Lock

import requests

from .exception import StoreLimitlessConnectionError

GITHUB_REPOSITORY = "Dream2503/StoreLimitless"
RELEASE_TAG = "beta"

# Keep this mapping in sync with the assets published in the StoreLimitless
# GitHub release. SHA-256 is checked before an executable is made runnable.
_ASSETS: dict[str, tuple[str, str]] = {
    "Linux": (
        "StoreLimitlessServer_0.1.0",
        "3372269f3c3e3d32cefbb1f3b0cb43ed11cbda2f6bf543e828d7b4739cf23227",
    ),
    "Windows": (
        "StoreLimitlessServer_0.1.0.exe",
        "6943cf845289c0ede4cb5252ff0388c86d558fac504fb7d2cd43a2b756ed52e7",
    ),
}

_DOWNLOAD_LOCK = Lock()


def _cache_directory() -> Path:
    """Return a per-user cache directory, never a directory inside site-packages."""
    if os.name == "nt":
        root = os.environ.get("LOCALAPPDATA")
        base = Path(root) if root else Path.home() / "AppData" / "Local"
    else:
        root = os.environ.get("XDG_CACHE_HOME")
        base = Path(root) if root else Path.home() / ".cache"

    return base / "StoreLimitless" / "server" / RELEASE_TAG


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _download_asset(asset_name: str, expected_sha256: str, destination: Path) -> Path:
    """Download one release asset to a temporary file and atomically install it."""
    url = (
        f"https://github.com/{GITHUB_REPOSITORY}/releases/download/"
        f"{RELEASE_TAG}/{asset_name}"
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None

    try:
        with requests.get(
            url,
            headers={"Accept": "application/octet-stream", "User-Agent": "StoreLimitless-Python-SDK"},
            stream=True,
            timeout=(15, 180),
        ) as response:
            response.raise_for_status()
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=f".{asset_name}.",
                suffix=".part",
                dir=destination.parent,
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        temporary.write(chunk)
                temporary.flush()
                os.fsync(temporary.fileno())

        actual_sha256 = _sha256(temporary_path)
        if actual_sha256.lower() != expected_sha256.lower():
            raise StoreLimitlessConnectionError(
                f"Downloaded server asset failed SHA-256 verification: {asset_name}"
            )

        os.replace(temporary_path, destination)
        temporary_path = None

        if os.name != "nt":
            destination.chmod(destination.stat().st_mode | 0o111)

        return destination

    except StoreLimitlessConnectionError:
        raise
    except requests.RequestException as error:
        raise StoreLimitlessConnectionError(
            f"Could not download the StoreLimitless server asset {asset_name}: {error}"
        ) from error
    except OSError as error:
        raise StoreLimitlessConnectionError(
            f"Could not install the downloaded StoreLimitless server asset {asset_name}: {error}"
        ) from error
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def get_server_executable(
    *,
    operating_system: str | None = None,
    cache_directory: str | Path | None = None,
) -> Path:
    """Return a verified local server executable, downloading it on first use.

    Linux and Windows binaries are supported. macOS and other platforms must
    provide an explicit server_path to StoreLimitless.initialize().
    """
    current_os = operating_system or system()
    asset = _ASSETS.get(current_os)
    if asset is None:
        raise RuntimeError(
            f"Bundled StoreLimitless server is not available for {current_os}; "
            "pass server_path to StoreLimitless.initialize() instead."
        )

    asset_name, expected_sha256 = asset
    cache_root = Path(cache_directory).expanduser() if cache_directory else _cache_directory()
    destination = cache_root / asset_name

    with _DOWNLOAD_LOCK:
        if destination.is_file():
            try:
                if _sha256(destination).lower() == expected_sha256.lower():
                    if os.name != "nt":
                        destination.chmod(destination.stat().st_mode | 0o111)
                    return destination
            except OSError:
                pass
            destination.unlink(missing_ok=True)

        return _download_asset(asset_name, expected_sha256, destination)
