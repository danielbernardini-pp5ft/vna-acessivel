from vna_acessivel.domain.models import AppSettings
from vna_acessivel.persistence.storage import load_settings, save_settings
from vna_acessivel.remote_diagnostics import (
    DIAGNOSTICS_SCHEMA,
    RemoteDiagnostics,
    UploadOutcome,
    sanitize_text,
)


class FakeUploader:
    endpoint = "https://exemplo.invalid/v1/reports"

    def __init__(self, outcomes=None):
        self.outcomes = list(outcomes or [])
        self.payloads = []

    def send(self, payload):
        self.payloads.append(payload)
        if self.outcomes:
            return self.outcomes.pop(0)
        return UploadOutcome("success", "", 12, "https://github.com/exemplo/issues/12")


def test_report_creation_and_upload(tmp_path):
    uploader = FakeUploader()
    diagnostics = RemoteDiagnostics(root_dir=tmp_path, uploader=uploader, simulated=True)
    diagnostics.protocol("info", "Command not recognised.", 15)
    report = diagnostics.create_report(
        "device_not_recognized",
        "device.connect",
        "Teste com segredo ghp_123456789012345678901234567890 e usuario@example.com",
    )
    assert report["schema"] == DIAGNOSTICS_SCHEMA
    assert report["platform"] == "windows"
    assert report["simulated"] is True
    assert len(report["fingerprint"]) == 64
    assert "ghp_" not in report["description"]
    assert "@example.com" not in report["description"]
    assert report["protocol"][0]["command"] == "info"
    assert diagnostics.list_reports()[0]["state"]["status"] == "PENDING"

    sent, failed, message = diagnostics.upload_pending(force_all=True)
    assert (sent, failed) == (1, 0)
    assert "1 relatório" in message
    stored = diagnostics.list_reports()[0]
    assert stored["state"]["status"] == "SENT"
    assert stored["state"]["issue_number"] == 12
    assert uploader.payloads[0]["report_id"] == report["report_id"]


def test_retryable_upload_keeps_pending_and_forces_resend(tmp_path):
    uploader = FakeUploader([
        UploadOutcome("retryable", "Sem conexão."),
        UploadOutcome("success", "", 13, "https://github.com/exemplo/issues/13"),
    ])
    diagnostics = RemoteDiagnostics(root_dir=tmp_path, uploader=uploader)
    diagnostics.create_report("scan_error", "device.scan", "Falha de teste")
    sent, failed, _ = diagnostics.upload_pending(force_all=False)
    assert (sent, failed) == (0, 0)
    state = diagnostics.list_reports()[0]["state"]
    assert state["status"] == "PENDING"
    assert state["attempts"] == 1
    assert state["next_attempt_ms"] > state["last_attempt_ms"]
    sent, failed, _ = diagnostics.upload_pending(force_all=True)
    assert (sent, failed) == (1, 0)
    assert diagnostics.list_reports()[0]["state"]["issue_number"] == 13


def test_sanitize_removes_tokens_password_and_user_path(tmp_path):
    text = "token=abc123 C:\\Users\\Daniel\\pasta usuario@example.com Bearer abcdefgh1234"
    cleaned = sanitize_text(text)
    assert "abc123" not in cleaned
    assert "Daniel" not in cleaned
    assert "@example.com" not in cleaned
    assert "abcdefgh1234" not in cleaned


def test_submit_error_uploads_automatically_without_manual_action(tmp_path):
    import time

    uploader = FakeUploader()
    diagnostics = RemoteDiagnostics(root_dir=tmp_path, uploader=uploader)
    diagnostics.submit_error(
        "scan_error",
        "device.scan",
        "Falha automática de varredura durante o teste.",
        auto_upload=True,
    )
    deadline = time.time() + 5
    while time.time() < deadline:
        items = diagnostics.list_reports()
        if items and items[0]["state"].get("status") == "SENT":
            break
        time.sleep(0.02)
    items = diagnostics.list_reports()
    assert len(items) == 1
    assert len(uploader.payloads) == 1
    assert items[0]["state"]["status"] == "SENT"
    assert items[0]["state"]["issue_number"] == 12


def test_submit_error_deduplicates_same_error_reported_by_controller_and_ui(tmp_path):
    diagnostics = RemoteDiagnostics(root_dir=tmp_path, uploader=FakeUploader())
    first = diagnostics.submit_error(
        "device_not_recognized",
        "device.connect",
        "Falha ao conectar: o equipamento não respondeu aos comandos.",
        auto_upload=False,
    )
    second = diagnostics.submit_error(
        "app_error",
        "ui",
        "o equipamento não respondeu aos comandos.",
        auto_upload=False,
    )
    assert first
    assert second == {}
    assert len(diagnostics.list_reports()) == 1


def test_diagnostics_setting_is_enabled_by_default_and_round_trips(tmp_path):
    path = tmp_path / "settings.json"
    default = load_settings(path)
    assert default.send_diagnostics is True

    path.write_text('{"decimal_places": 2}', encoding="utf-8")
    assert load_settings(path).send_diagnostics is True

    settings = AppSettings(send_diagnostics=False)
    save_settings(settings, path)
    assert load_settings(path).send_diagnostics is False
