from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from storelimitless import assets


class AssetDownloadTests(unittest.TestCase):
    def test_cached_executable_is_reused_without_network(self) -> None:
        payload = b"verified server executable"
        expected = hashlib.sha256(payload).hexdigest()

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            target = cache / "server"
            target.write_bytes(payload)

            with patch.dict(assets._ASSETS, {"Linux": ("server", expected)}):
                with patch.object(assets.requests, "get") as get:
                    result = assets.get_server_executable(
                        operating_system="Linux",
                        cache_directory=cache,
                    )

            self.assertEqual(result, target)
            self.assertEqual(result.read_bytes(), payload)
            get.assert_not_called()

    def test_missing_executable_is_downloaded_and_verified(self) -> None:
        payload = b"verified server executable"
        expected = hashlib.sha256(payload).hexdigest()
        response = MagicMock()
        response.__enter__ = MagicMock(return_value=response)
        response.__exit__ = MagicMock(return_value=False)
        response.raise_for_status = MagicMock()
        response.iter_content = MagicMock(return_value=[payload])

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            with patch.dict(assets._ASSETS, {"Linux": ("server", expected)}):
                with patch.object(assets.requests, "get", return_value=response) as get:
                    result = assets.get_server_executable(
                        operating_system="Linux",
                        cache_directory=cache,
                    )

            self.assertEqual(result.read_bytes(), payload)
            get.assert_called_once()
            self.assertFalse(list(cache.glob("*.part")))

    def test_checksum_mismatch_does_not_install_executable(self) -> None:
        response = MagicMock()
        response.__enter__ = MagicMock(return_value=response)
        response.__exit__ = MagicMock(return_value=False)
        response.raise_for_status = MagicMock()
        response.iter_content = MagicMock(return_value=[b"tampered payload"])

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            with patch.dict(assets._ASSETS, {"Linux": ("server", "0" * 64)}):
                with patch.object(assets.requests, "get", return_value=response):
                    with self.assertRaises(assets.StoreLimitlessConnectionError):
                        assets.get_server_executable(
                            operating_system="Linux",
                            cache_directory=cache,
                        )

            self.assertFalse((cache / "server").exists())
            self.assertFalse(list(cache.glob("*.part")))

    def test_unsupported_platform_requires_explicit_server_path(self) -> None:
        with self.assertRaises(RuntimeError):
            assets.get_server_executable(operating_system="Darwin")


if __name__ == "__main__":
    unittest.main()
