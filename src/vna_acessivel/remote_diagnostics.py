from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import deque
from pathlib import Path

from . import APP_VERSION

DIAGNOSTICS_SCHEMA = "vna_acessivel.diagnostic_report"
DIAGNOSTICS_SCHEMA_VERSION = 1
DIAGNOSTICS_ENDPOINT = "https://vna-acessivel-diagnostics.antennalab.workers.dev/v1/reports"
MAX_PAYLOAD_BYTES = 64 * 1024
MAX_REPORTS = 60

CATEGORIES = (
    "crash",
    "usb_connect",
    "usb_permission",
    "usb_open",
    "serial_open",
    "serial_error",
    "device_not_recognized",
    "protocol_timeout",
    "protocol_response",
    "scan_error",
    "calibration_error",
    "calculation_error",
    "update_error",
    "export_error",
    "diagnostics_upload",
    "history_error",
    "manual_report",
    "app_error",
)


def diagnostics_endpoint() -> str:
    override = os.environ.get("VNA_ACESSIVEL_DIAGNOSTICS_URL", "").strip()
    return override or DIAGNOSTICS_ENDPOINT


def diagnostics_dir() -> Path:
    override = os.environ.get("VNA_ACESSIVEL_DIAGNOSTICS_DIR", "").strip()
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or os.path.expanduser("~")
    return Path(base) / "VNAAcessivel" / "diagnostics"


_SHARED: RemoteDiagnostics | None = None
_SHARED_LOCK = threading.Lock()


def get_shared_diagnostics() -> "RemoteDiagnostics":
    global _SHARED
    with _SHARED_LOCK:
        if _SHARED is None:
            _SHARED = RemoteDiagnostics()
        return _SHARED


def reset_shared_diagnostics() -> None:
    global _SHARED
    with _SHARED_LOCK:
        old = _SHARED
        _SHARED = None
    if old is not None:
        old.stop()


def sanitize_text(value: object, max_length: int = 1000) -> str:
    if value is None:
        return ""
    text = str(value).replace("\x00", "")
    text = re.sub(r"[\x01-\x08\x0B\x0C\x0E-\x1F\x7F]", "", text)
    text = re.sub(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b", "[token removido]", text)
    text = re.sub(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b", "[token removido]", text)
    text = re.sub(r"\bBearer\s+[A-Za-z0-9._~+/=-]{8,}", "Bearer [removido]", text, flags=re.IGNORECASE)
    text = re.sub(
        r"\b((?:password|passwd|senha|secret|token|api[_-]?key|authorization)\s*[:=]\s*)\S+",
        r"\1[removido]",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[email removido]", text)
    text = re.sub(r"\b[A-Za-z]:\\Users\\[^\\\s\"'`]+", "[caminho removido]", text, flags=re.IGNORECASE)
    text = re.sub(r"/(?:home|Users)/[^/\s\"'`]+", "[caminho removido]", text)
    if len(text) > max_length:
        text = text[:max_length] + "…"
    return text


def sanitize_map(values: dict[str, object] | None, max_entries: int = 16) -> dict[str, str]:
    result: dict[str, str] = {}
    if not values:
        return result
    for key, value in list(values.items())[:max_entries]:
        clean_key = re.sub(r"[^A-Za-z0-9_.-]", "", str(key))[:40]
        if not clean_key:
            continue
        raw = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        result[clean_key] = sanitize_text(raw, 240).replace("\r", " ").replace("\n", " ").strip()
    return result


def compute_fingerprint(category: str, module: str, description: str, stack_trace: str) -> str:
    material = f"{category}\n{module}\n{description}\n{stack_trace}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def append_text(path: Path, text: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(text)
    except OSError:
        pass


def _platform_details() -> dict[str, str]:
    system = platform.system() or "desconhecido"
    release = platform.release()
    version = platform.version()
    os_text = f"{system} {release}".strip() if release else system
    return {
        "manufacturer": "PC",
        "model": platform.machine() or "PC",
        "os": "Windows" if system.lower().startswith("win") else os_text,
        "os_version": version or release,
        "architecture": platform.machine() or "",
    }


def _version_code(version: str) -> int:
    digits = "".join(character for character in version if character.isdigit())
    return int(digits[:8]) if digits else 0


class UploadOutcome:
    def __init__(self, status: str, message: str = "", issue_number: int | None = None, issue_url: str = "") -> None:
        self.status = status  # success | retryable | permanent
        self.message = message
        self.issue_number = issue_number
        self.issue_url = issue_url


class DiagnosticsUploader:
    def __init__(self, endpoint: str | None = None, timeout: float = 10.0, opener=None) -> None:
        self.endpoint = (endpoint or diagnostics_endpoint()).strip()
        self.timeout = timeout
        self._opener = opener or urllib.request.urlopen

    def send(self, payload: dict) -> UploadOutcome:
        if not self.endpoint:
            return UploadOutcome("retryable", "Serviço de diagnóstico não configurado neste build.")
        data_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if len(data_bytes) > MAX_PAYLOAD_BYTES:
            trimmed = dict(payload)
            trimmed["steps"] = list(payload.get("steps") or [])[-20:]
            trimmed["protocol"] = list(payload.get("protocol") or [])[-10:]
            trimmed["stack_trace"] = str(payload.get("stack_trace") or "")[:8000]
            trimmed["description"] = str(payload.get("description") or "")[:1500]
            data_bytes = json.dumps(trimmed, ensure_ascii=False).encode("utf-8")
        if len(data_bytes) > MAX_PAYLOAD_BYTES:
            return UploadOutcome("permanent", f"Relatório excede o limite de {MAX_PAYLOAD_BYTES // 1024} KB.")
        request = urllib.request.Request(
            self.endpoint,
            data=data_bytes,
            method="POST",
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "Accept": "application/json",
                "User-Agent": f"VNA-Acessivel-Diagnostics/{APP_VERSION}",
            },
        )
        try:
            with self._opener(request, timeout=self.timeout) as response:
                code = getattr(response, "status", None) or response.getcode()
                body = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            code = exc.code
            body = ""
            try:
                body = exc.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            if code in (408, 429) or 500 <= code <= 599:
                return UploadOutcome("retryable", f"Servidor respondeu HTTP {code}.")
            return UploadOutcome("permanent", f"Relatório recusado pelo servidor (HTTP {code}): {body[:200]}")
        except Exception as exc:
            return UploadOutcome("retryable", f"Sem conexão com o serviço de diagnóstico: {exc}")
        try:
            parsed = json.loads(body) if body else {}
        except json.JSONDecodeError:
            parsed = {}
        if not (200 <= int(code) <= 299):
            if code in (408, 429) or 500 <= code <= 599:
                return UploadOutcome("retryable", f"Servidor respondeu HTTP {code}.")
            return UploadOutcome("permanent", f"Resposta inesperada do servidor: HTTP {code}.")
        issue_number = parsed.get("issue_number") if isinstance(parsed, dict) else None
        issue_url = str(parsed.get("issue_url", "")) if isinstance(parsed, dict) else ""
        return UploadOutcome("success", "", int(issue_number) if issue_number else None, issue_url)


class RemoteDiagnostics:
    def __init__(
        self,
        root_dir: Path | str | None = None,
        uploader: DiagnosticsUploader | None = None,
        simulated: bool = False,
    ) -> None:
        self.root_dir = Path(root_dir) if root_dir else diagnostics_dir()
        self.reports_dir = self.root_dir / "reports"
        self.events_dir = self.root_dir / "events"
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self.events_dir.mkdir(parents=True, exist_ok=True)
        self.uploader = uploader or DiagnosticsUploader()
        self.simulated = simulated
        self.usb_snapshot: dict[str, str] = {}
        self._events: deque[dict] = deque(maxlen=120)
        self._protocol: deque[dict] = deque(maxlen=60)
        self._lock = threading.RLock()
        self._upload_lock = threading.Lock()
        self._stop = threading.Event()
        self._upload_thread: threading.Thread | None = None
        self._recent_auto: deque[tuple[float, str]] = deque(maxlen=50)
        self.install_id = self._load_install_id()
        self._session_file = self.events_dir / f"session-{int(time.time() * 1000)}.jsonl"
        self.event("app_start", "app", "Aplicativo iniciado.")

    def _load_install_id(self) -> str:
        path = self.root_dir / "install_id.txt"
        try:
            if path.exists():
                existing = path.read_text(encoding="utf-8").strip()
                if re.fullmatch(r"[A-Za-z0-9_-]{6,100}", existing):
                    return existing
        except OSError:
            pass
        value = "install-" + uuid.uuid4().hex[:20]
        try:
            path.write_text(value, encoding="utf-8")
        except OSError:
            pass
        return value

    def event(self, event_type: str, module: str, message: str, detail: dict | None = None) -> None:
        entry = {
            "ts": int(time.time() * 1000),
            "type": sanitize_text(event_type, 60)[:60],
            "module": sanitize_text(module, 80)[:80],
            "message": sanitize_text(message, 800),
            "detail": sanitize_map(detail),
        }
        with self._lock:
            self._events.append(entry)
            append_text(self._session_file, json.dumps(entry, ensure_ascii=False) + "\n")

    def protocol(self, command: str, response: str, duration_ms: int, note: str = "") -> None:
        entry = {
            "command": sanitize_text(command, 300).replace("\r", " ").replace("\n", " ").strip(),
            "response": sanitize_text(response, 2000),
            "duration_ms": max(0, int(duration_ms)),
            "note": sanitize_text(note, 120).replace("\r", " ").replace("\n", " ").strip(),
        }
        with self._lock:
            self._protocol.append(entry)
            self.event(
                "protocol",
                "device.protocol",
                f"Comando: {entry['command']}; resposta: {entry['response'][:200]}",
                {"duration_ms": str(entry["duration_ms"])},
            )

    def recent_events(self, count: int = 20) -> list[dict]:
        with self._lock:
            return list(self._events)[-count:]

    def recent_protocol(self, count: int = 10) -> list[dict]:
        with self._lock:
            return list(self._protocol)[-count:]

    def create_report(
        self,
        category: str,
        module: str,
        description: str,
        stack_trace: str = "",
        simulated: bool | None = None,
    ) -> dict:
        category = category if category in CATEGORIES else "app_error"
        clean_description = sanitize_text(description, 2000).strip()
        clean_trace = sanitize_text(stack_trace, 12000)
        report_id = str(uuid.uuid4())
        now_ms = int(time.time() * 1000)
        report = {
            "schema": DIAGNOSTICS_SCHEMA,
            "schema_version": DIAGNOSTICS_SCHEMA_VERSION,
            "report_id": report_id,
            "created_at_ms": now_ms,
            "category": category,
            "platform": "windows",
            "module": sanitize_text(module, 100).replace("\n", " ").strip() or "desconhecido",
            "description": clean_description,
            "simulated": self.simulated if simulated is None else bool(simulated),
            "fingerprint": compute_fingerprint(category, module, clean_description, clean_trace),
            "app": {
                "version_name": APP_VERSION,
                "version_code": _version_code(APP_VERSION),
                "build_date": "",
            },
            "device": _platform_details(),
            "usb": sanitize_map(self.usb_snapshot),
            "protocol": self.recent_protocol(10),
            "steps": self.recent_events(20),
            "stack_trace": clean_trace,
            "install_id": self.install_id,
        }
        with self._lock:
            self._write_report(report, {
                "status": "PENDING",
                "attempts": 0,
                "last_attempt_ms": 0,
                "next_attempt_ms": 0,
                "issue_number": None,
                "issue_url": "",
                "last_error": "",
            })
            self._prune_reports()
        return report

    def submit_error(
        self,
        category: str,
        module: str,
        description: str,
        stack_trace: str = "",
        simulated: bool | None = None,
        auto_upload: bool = True,
    ) -> dict:
        normalized = " ".join(str(description or "").lower().split())
        if normalized:
            now = time.time()
            with self._lock:
                while self._recent_auto and now - self._recent_auto[0][0] > 30.0:
                    self._recent_auto.popleft()
                for _, previous in self._recent_auto:
                    if len(normalized) >= 8 and len(previous) >= 8 and (
                        normalized in previous or previous in normalized
                    ):
                        if auto_upload:
                            self.request_upload()
                        return {}
                self._recent_auto.append((now, normalized))
        report = self.create_report(category, module, description, stack_trace, simulated)
        if auto_upload:
            self.request_upload()
        return report

    def _report_path(self, report_id: str) -> Path:
        return self.reports_dir / f"{report_id}.json"

    def _write_report(self, report: dict, state: dict) -> None:
        path = self._report_path(str(report["report_id"]))
        path.write_text(
            json.dumps({"report": report, "state": state}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def list_reports(self) -> list[dict]:
        items: list[dict] = []
        with self._lock:
            for path in self.reports_dir.glob("*.json"):
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if isinstance(data, dict) and isinstance(data.get("report"), dict):
                    state = data.get("state") if isinstance(data.get("state"), dict) else {}
                    items.append({"report": data["report"], "state": state, "path": path})
        items.sort(key=lambda item: int(item["report"].get("created_at_ms", 0)), reverse=True)
        return items

    def _prune_reports(self) -> None:
        reports = self.list_reports()
        if len(reports) <= MAX_REPORTS:
            return
        for item in reversed(reports):
            if item["state"].get("status") == "SENT":
                try:
                    item["path"].unlink()
                except OSError:
                    pass
        remaining = self.list_reports()
        for item in reversed(remaining[MAX_REPORTS:]):
            try:
                item["path"].unlink()
            except OSError:
                pass

    def _update_state(self, report_id: str, state: dict) -> None:
        path = self._report_path(report_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            data["state"] = state
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except (OSError, json.JSONDecodeError):
            pass

    def upload_pending(self, force_all: bool = False) -> tuple[int, int, str]:
        sent = 0
        failed = 0
        message = ""
        with self._upload_lock:
            now_ms = int(time.time() * 1000)
            for item in list(reports_reverse(self.list_reports())):
                report = item["report"]
                state = item["state"]
                if state.get("status") == "SENT":
                    continue
                if state.get("status") == "FAILED":
                    continue
                if not force_all and int(state.get("next_attempt_ms", 0) or 0) > now_ms:
                    continue
                outcome = self.uploader.send(report)
                attempts = int(state.get("attempts", 0) or 0) + 1
                state["attempts"] = attempts
                state["last_attempt_ms"] = int(time.time() * 1000)
                if outcome.status == "success":
                    state["status"] = "SENT"
                    state["issue_number"] = outcome.issue_number
                    state["issue_url"] = outcome.issue_url
                    state["last_error"] = ""
                    sent += 1
                    self.event(
                        "diagnostics_upload",
                        "diagnostics",
                        f"Relatório enviado (issue {outcome.issue_number}).",
                        {"report_id": report["report_id"]},
                    )
                elif outcome.status == "permanent":
                    state["status"] = "FAILED"
                    state["last_error"] = outcome.message
                    failed += 1
                else:
                    backoff_ms = min(3600_000, 60_000 * (2 ** min(attempts - 1, 6)))
                    state["next_attempt_ms"] = int(time.time() * 1000) + backoff_ms
                    state["last_error"] = outcome.message
                self._update_state(str(report["report_id"]), state)
            if not sent and not failed:
                pending = [i for i in self.list_reports() if i["state"].get("status") == "PENDING"]
                if pending:
                    message = f"{len(pending)} relatório(s) aguardando próxima tentativa."
            elif sent:
                message = f"{sent} relatório(s) enviado(s)."
            elif failed:
                message = f"{failed} relatório(s) recusado(s) pelo servidor."
        return sent, failed, message

    def request_upload(self, force_all: bool = False) -> None:
        with self._lock:
            if self._upload_thread is not None and self._upload_thread.is_alive():
                return
            self._upload_thread = threading.Thread(
                target=self._upload_loop,
                args=(force_all,),
                daemon=True,
                name="vna-diagnostics-upload",
            )
            self._upload_thread.start()

    def _upload_loop(self, force_all: bool) -> None:
        try:
            self.upload_pending(force_all=force_all)
            if force_all:
                return
            while not self._stop.is_set():
                pending = [
                    item for item in self.list_reports()
                    if item["state"].get("status") == "PENDING"
                ]
                if not pending:
                    return
                now_ms = int(time.time() * 1000)
                next_ms = min(int(item["state"].get("next_attempt_ms", 0) or 0) for item in pending)
                wait_ms = max(5_000, min(300_000, next_ms - now_ms if next_ms > now_ms else 5_000))
                if self._stop.wait(wait_ms / 1000.0):
                    return
                self.upload_pending(force_all=False)
        except Exception:
            pass

    def stop(self) -> None:
        self._stop.set()

    def delete_report(self, report_id: str) -> None:
        with self._lock:
            try:
                self._report_path(report_id).unlink(missing_ok=True)
            except OSError:
                pass

    def clear_sent_reports(self) -> int:
        count = 0
        with self._lock:
            for item in self.list_reports():
                if item["state"].get("status") == "SENT":
                    try:
                        item["path"].unlink(missing_ok=True)
                        count += 1
                    except OSError:
                        pass
        return count

    def clear_all_reports(self) -> int:
        count = 0
        with self._lock:
            for item in self.list_reports():
                try:
                    item["path"].unlink(missing_ok=True)
                    count += 1
                except OSError:
                    pass
        return count

    def report_text(self, report: dict) -> str:
        lines = [
            "Relatório de diagnóstico do VNA Acessível",
            f"ID: {report.get('report_id', '')}",
            f"Plataforma: Windows",
            f"Categoria: {report.get('category', '')}",
            f"Módulo: {report.get('module', '')}",
            f"Data: {time.strftime('%d/%m/%Y %H:%M:%S', time.localtime(int(report.get('created_at_ms', 0)) / 1000))}",
            f"App: {report.get('app', {}).get('version_name', '')}",
            f"Execução: {'simulação' if report.get('simulated') else 'equipamento físico'}",
        ]
        device = report.get("device") or {}
        lines.append(f"Sistema: {device.get('os', '')} {device.get('os_version', '')}".strip())
        lines.append(f"Aparelho: {device.get('manufacturer', '')} {device.get('model', '')}".strip())
        lines.append(f"Instalação: {report.get('install_id', '')}")
        usb = report.get("usb") or {}
        if usb:
            lines.append("USB: " + "; ".join(f"{k}: {v}" for k, v in usb.items()))
        lines.extend(["", "Descrição:", str(report.get("description", ""))])
        steps = report.get("steps") or []
        if steps:
            lines.extend(["", "Eventos recentes:"])
            for step in steps[-20:]:
                lines.append(f"- [{step.get('type', '')}] {step.get('module', '')}: {step.get('message', '')}")
        protocol = report.get("protocol") or []
        if protocol:
            lines.extend(["", "Últimas trocas de protocolo:"])
            for item in protocol[-10:]:
                response = str(item.get("response", "")).replace("\n", "\\n")
                lines.append(f"> {item.get('command', '')} ({item.get('duration_ms', 0)} ms)")
                lines.append(f"< {response[:600]}")
        stack = str(report.get("stack_trace", ""))
        if stack:
            lines.extend(["", "Pilha de erro:", stack[:4000]])
        return "\n".join(lines)


def reports_reverse(items: list[dict]) -> list[dict]:
    return sorted(items, key=lambda item: int(item["report"].get("created_at_ms", 0)))
