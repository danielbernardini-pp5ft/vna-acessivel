from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import APP_VERSION

GITHUB_OWNER = "danielbernardini-pp5ft"
GITHUB_REPO = "vna-acessivel"
RELEASES_API_URL = (
    f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
)
USER_AGENT = f"VNA-Acessivel/{APP_VERSION}"
UPDATE_TIMEOUT = 10.0


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    tag: str
    notes: str
    asset_name: str
    download_url: str
    size: int = 0
    digest: str = ""
    html_url: str = ""


def parse_version(value: str) -> tuple[int, ...]:
    text = str(value).strip().lower()
    if text.startswith("v"):
        text = text[1:]
    core = text.split("-", 1)[0].split("+", 1)[0]
    parts = core.split(".")
    if not parts or any(not part.isdigit() for part in parts):
        raise UpdateError(f"Versão inválida: {value!r}.")
    return tuple(int(part) for part in parts)


def is_newer(latest: str, current: str) -> bool:
    latest_parts = parse_version(latest)
    current_parts = parse_version(current)
    length = max(len(latest_parts), len(current_parts))
    latest_parts += (0,) * (length - len(latest_parts))
    current_parts += (0,) * (length - len(current_parts))
    return latest_parts > current_parts


def select_installer_asset(release: dict) -> dict:
    assets = release.get("assets") or []
    candidates = []
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "")
        lower = name.lower()
        if lower.endswith(".exe") and "setup" in lower:
            candidates.append(asset)
    if not candidates:
        raise UpdateError(
            "A versão mais recente não tem um instalador .exe publicado."
        )
    asset = candidates[0]
    url = str(asset.get("browser_download_url") or "")
    if not url.startswith("https://"):
        raise UpdateError("Endereço de download da atualização inválido.")
    return asset


def check_for_update(
    current_version: str = APP_VERSION,
    api_url: str = RELEASES_API_URL,
    timeout: float = UPDATE_TIMEOUT,
    opener=None,
) -> UpdateInfo | None:
    request = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    open_func = opener or urllib.request.urlopen
    try:
        with open_func(request, timeout=timeout) as response:
            raw = response.read()
    except Exception as exc:
        raise UpdateError(f"Não foi possível consultar atualizações: {exc}") from exc
    try:
        text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else str(raw)
        data = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
        raise UpdateError("Resposta inválida do servidor de atualizações.") from exc
    if not isinstance(data, dict):
        raise UpdateError("Resposta inválida do servidor de atualizações.")
    tag = str(data.get("tag_name") or "").strip()
    if not tag:
        raise UpdateError("A resposta não informou a versão da atualização.")
    parse_version(tag)
    if data.get("draft") or data.get("prerelease"):
        return None
    if not is_newer(tag, current_version):
        return None
    asset = select_installer_asset(data)
    return UpdateInfo(
        version=tag.lstrip("vV"),
        tag=tag,
        notes=str(data.get("body") or ""),
        asset_name=str(asset.get("name") or ""),
        download_url=str(asset.get("browser_download_url") or ""),
        size=int(asset.get("size") or 0),
        digest=str(asset.get("digest") or ""),
        html_url=str(data.get("html_url") or ""),
    )


def updates_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / "VNAAcessivel" / "updates"


def download_update(
    info: UpdateInfo,
    dest_dir: Path | str | None = None,
    timeout: float = 60.0,
    opener=None,
) -> Path:
    target_dir = Path(dest_dir) if dest_dir else updates_dir()
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise UpdateError(f"Não foi possível criar a pasta de atualizações: {exc}") from exc
    safe_version = "".join(
        character for character in info.version if character.isalnum() or character in ".-_"
    )
    if not safe_version:
        raise UpdateError("Versão de atualização inválida.")
    target = target_dir / f"VNA-Acessivel-Setup-{safe_version}.exe"
    request = urllib.request.Request(
        info.download_url,
        headers={
            "Accept": "application/octet-stream",
            "User-Agent": USER_AGENT,
        },
    )
    open_func = opener or urllib.request.urlopen
    digest = hashlib.sha256()
    written = 0
    try:
        with open_func(request, timeout=timeout) as response, target.open("wb") as output:
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                output.write(chunk)
                digest.update(chunk)
                written += len(chunk)
        if written == 0:
            raise UpdateError("O instalador baixado está vazio.")
        if info.size > 0 and written != info.size:
            raise UpdateError("O tamanho do instalador baixado não confere.")
        expected = str(info.digest or "").strip().lower()
        if expected.startswith("sha256:"):
            expected_hash = expected.split(":", 1)[1]
            if digest.hexdigest().lower() != expected_hash:
                raise UpdateError("A soma de verificação do instalador não confere.")
    except UpdateError:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    except OSError as exc:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        raise UpdateError(f"Não foi possível baixar a atualização: {exc}") from exc
    except Exception as exc:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        raise UpdateError(f"Falha ao baixar a atualização: {exc}") from exc
    return target


def default_restart_executable() -> Path:
    if getattr(sys, "frozen", False):
        base = os.environ.get("LOCALAPPDATA")
        if base:
            installed = Path(base) / "Programs" / "VNA Acessivel" / "VNA Acessivel.exe"
            if installed.exists():
                return installed
        return Path(sys.executable)
    return Path(sys.executable)


def create_update_script(
    installer_path: Path | str,
    restart_executable: Path | str | None = None,
) -> Path:
    installer = Path(installer_path).resolve()
    if not installer.exists():
        raise UpdateError("O instalador da atualização não foi encontrado.")
    script = installer.with_suffix(".cmd")
    lines = [
        "@echo off",
        "ping -n 3 127.0.0.1 >nul",
        f'start "" /wait "{installer}" /S',
        "ping -n 4 127.0.0.1 >nul",
    ]
    if restart_executable is not None:
        restart = Path(restart_executable).resolve()
        lines.append(f'if exist "{restart}" start "" "{restart}"')
    lines.append('(goto) 2>nul & del "%~f0"')
    try:
        script.write_text("\r\n".join(lines) + "\r\n", encoding="ascii", errors="replace")
    except OSError as exc:
        raise UpdateError(f"Não foi possível preparar a instalação: {exc}") from exc
    return script


def launch_update(
    installer_path: Path | str,
    restart_executable: Path | str | None = None,
) -> Path:
    script = create_update_script(installer_path, restart_executable)
    try:
        subprocess.Popen(
            ["cmd.exe", "/c", str(script)],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            close_fds=True,
        )
    except OSError as exc:
        raise UpdateError(f"Não foi possível iniciar o instalador: {exc}") from exc
    return script
