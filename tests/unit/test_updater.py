import hashlib
import io
import json
import urllib.error
from pathlib import Path

import pytest

from vna_acessivel import updater


class FakeResponse:
    def __init__(self, data):
        self._data = data if isinstance(data, bytes) else data.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self, size=-1):
        if size is None or size < 0:
            data, self._data = self._data, b""
            return data
        data, self._data = self._data[:size], self._data[size:]
        return data


def release_payload(**overrides):
    payload = {
        "tag_name": "v0.2.1",
        "draft": False,
        "prerelease": False,
        "body": "Correções e melhorias.",
        "html_url": "https://github.com/example/repo/releases/tag/v0.2.1",
        "assets": [
            {
                "name": "VNA Acessivel.exe",
                "browser_download_url": "https://example.com/VNA%20Acessivel.exe",
                "size": 123,
            },
            {
                "name": "VNA-Acessivel-Setup-0.2.1.exe",
                "browser_download_url": "https://example.com/VNA-Acessivel-Setup-0.2.1.exe",
                "size": 456,
                "digest": "sha256:" + "a" * 64,
            },
        ],
    }
    payload.update(overrides)
    return payload


def test_parse_version_and_is_newer():
    assert updater.parse_version("v0.2.1") == (0, 2, 1)
    assert updater.parse_version("0.2.0-beta") == (0, 2, 0)
    assert updater.is_newer("v0.2.1", "0.2.0")
    assert not updater.is_newer("v0.2.0", "0.2.0")
    assert not updater.is_newer("0.1.9", "0.2.0")
    with pytest.raises(updater.UpdateError):
        updater.parse_version("abc")


def test_select_installer_asset_ignores_portable():
    asset = updater.select_installer_asset(release_payload())
    assert asset["name"] == "VNA-Acessivel-Setup-0.2.1.exe"
    with pytest.raises(updater.UpdateError):
        updater.select_installer_asset({"assets": [{"name": "VNA Acessivel.exe",
                                                     "browser_download_url": "https://example.com/a.exe"}]})


def test_check_for_update_returns_newer_release():
    seen = []

    def opener(request, timeout=0):
        seen.append((request.full_url, dict(request.header_items()), timeout))
        return FakeResponse(json.dumps(release_payload()))

    info = updater.check_for_update("0.2.0", api_url="https://api.example/releases", opener=opener)
    assert info is not None
    assert info.version == "0.2.1"
    assert info.tag == "v0.2.1"
    assert info.asset_name == "VNA-Acessivel-Setup-0.2.1.exe"
    assert info.download_url == "https://example.com/VNA-Acessivel-Setup-0.2.1.exe"
    assert info.size == 456
    assert info.digest.startswith("sha256:")
    url, headers, timeout = seen[0]
    assert url == "https://api.example/releases"
    lowered = {key.lower(): value for key, value in headers.items()}
    assert "user-agent" in lowered and "VNA-Acessivel/" in lowered["user-agent"]
    assert timeout == updater.UPDATE_TIMEOUT


def test_check_for_update_none_for_same_older_and_prerelease():
    same = updater.check_for_update(
        "0.2.1", opener=lambda request, timeout=0: FakeResponse(json.dumps(release_payload()))
    )
    older = updater.check_for_update(
        "0.3.0", opener=lambda request, timeout=0: FakeResponse(json.dumps(release_payload()))
    )
    pre = updater.check_for_update(
        "0.2.0",
        opener=lambda request, timeout=0: FakeResponse(
            json.dumps(release_payload(prerelease=True))
        ),
    )
    assert same is None and older is None and pre is None


def test_check_for_update_errors():
    with pytest.raises(updater.UpdateError):
        updater.check_for_update(
            opener=lambda request, timeout=0: FakeResponse("não é json")
        )
    with pytest.raises(updater.UpdateError):
        updater.check_for_update(
            opener=lambda request, timeout=0: FakeResponse(
                json.dumps(release_payload(tag_name=""))
            )
        )

    def failing_opener(request, timeout=0):
        raise urllib.error.URLError("sem rede")

    with pytest.raises(updater.UpdateError, match="Não foi possível consultar"):
        updater.check_for_update(opener=failing_opener)


def test_download_update_writes_and_verifies_hash(tmp_path):
    content = b"instalador de teste" * 10
    digest = "sha256:" + hashlib.sha256(content).hexdigest()
    info = updater.UpdateInfo(
        version="0.2.1",
        tag="v0.2.1",
        notes="",
        asset_name="VNA-Acessivel-Setup-0.2.1.exe",
        download_url="https://example.com/setup.exe",
        size=len(content),
        digest=digest,
    )
    seen = []

    def opener(request, timeout=0):
        seen.append(request.full_url)
        return FakeResponse(content)

    path = updater.download_update(info, dest_dir=tmp_path, opener=opener)
    assert path == tmp_path / "VNA-Acessivel-Setup-0.2.1.exe"
    assert path.read_bytes() == content
    assert seen == ["https://example.com/setup.exe"]


def test_download_update_rejects_bad_hash_and_size(tmp_path):
    content = b"conteudo"
    bad_digest = updater.UpdateInfo(
        version="0.2.1",
        tag="v0.2.1",
        notes="",
        asset_name="VNA-Acessivel-Setup-0.2.1.exe",
        download_url="https://example.com/setup.exe",
        size=len(content),
        digest="sha256:" + "0" * 64,
    )
    with pytest.raises(updater.UpdateError, match="soma de verificação"):
        updater.download_update(
            bad_digest,
            dest_dir=tmp_path,
            opener=lambda request, timeout=0: FakeResponse(content),
        )
    assert list(tmp_path.glob("*.exe")) == []

    bad_size = updater.UpdateInfo(
        version="0.2.1",
        tag="v0.2.1",
        notes="",
        asset_name="VNA-Acessivel-Setup-0.2.1.exe",
        download_url="https://example.com/setup.exe",
        size=999,
    )
    with pytest.raises(updater.UpdateError, match="tamanho"):
        updater.download_update(
            bad_size,
            dest_dir=tmp_path,
            opener=lambda request, timeout=0: FakeResponse(content),
        )
    assert list(tmp_path.glob("*.exe")) == []


def test_update_script_and_launch(tmp_path, monkeypatch):
    installer = tmp_path / "VNA-Acessivel-Setup-0.2.1.exe"
    installer.write_bytes(b"x")
    restart = tmp_path / "VNA Acessivel.exe"
    script = updater.create_update_script(installer, restart)
    assert script.exists()
    content = script.read_text(encoding="ascii")
    assert f'"{installer}" /S' in content
    assert f'if exist "{restart.resolve()}" start "" "{restart.resolve()}"' in content
    assert "ping -n 3 127.0.0.1 >nul" in content
    assert "ping -n 4 127.0.0.1 >nul" in content
    assert content.rstrip().endswith('(goto) 2>nul & del "%~f0"')
    assert '\r\ndel "%~f0"' not in content

    calls = {}

    def fake_popen(args, **kwargs):
        calls["args"] = args
        calls["kwargs"] = kwargs
        return object()

    monkeypatch.setattr(updater.subprocess, "Popen", fake_popen)
    returned = updater.launch_update(installer, restart)
    assert returned == script
    assert calls["args"] == ["cmd.exe", "/c", str(script)]
    assert calls["kwargs"]["close_fds"] is True


def test_default_restart_executable_and_updates_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert updater.updates_dir() == Path(tmp_path) / "VNAAcessivel" / "updates"
    monkeypatch.setattr(updater.sys, "frozen", True, raising=False)
    installed = Path(tmp_path) / "Programs" / "VNA Acessivel" / "VNA Acessivel.exe"
    installed.parent.mkdir(parents=True)
    installed.write_bytes(b"x")
    assert updater.default_restart_executable() == installed
