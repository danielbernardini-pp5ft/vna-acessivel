from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

from ..domain.models import (
    FONT_COLOR_KEYS,
    SCHEMA_VERSION,
    AppSettings,
    CalibrationSlotRecord,
    DeviceInfo,
    Marker,
    Measurement,
    SweepConfig,
    SweepPoint,
)
from ..domain.result_fields import (
    DEFAULT_RESULT_FIELDS,
    normalize_result_fields,
)

SETTINGS_FILENAME = "settings.json"
CALIBRATION_SLOTS_FILENAME = "calibration_slots.json"


class StorageError(Exception):
    pass


def measurement_to_dict(measurement: Measurement) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "timestamp": measurement.timestamp,
        "device": {
            "model": measurement.device.model,
            "firmware": measurement.device.firmware,
            "serial": measurement.device.serial,
            "info_text": measurement.device.info_text,
            "identified": measurement.device.identified,
        },
        "z0": measurement.z0,
        "notes": measurement.notes,
        "config": {
            "start_hz": measurement.config.start_hz,
            "stop_hz": measurement.config.stop_hz,
            "points": measurement.config.points,
        },
        "points": [
            {
                "frequency_hz": point.frequency_hz,
                "s11": [point.s11.real, point.s11.imag],
                "s21": (
                    [point.s21.real, point.s21.imag]
                    if point.s21 is not None
                    else None
                ),
            }
            for point in measurement.points
        ],
        "markers": [
            {
                "id": marker.id,
                "name": marker.name,
                "frequency_hz": marker.frequency_hz,
                "estimated": marker.estimated,
                "note": marker.note,
            }
            for marker in measurement.markers
        ],
    }


def measurement_from_dict(data: dict) -> Measurement:
    if not isinstance(data, dict):
        raise StorageError("Arquivo de medição inválido.")
    version = data.get("schema_version", 0)
    if not isinstance(version, int) or version > SCHEMA_VERSION:
        raise StorageError(
            "O arquivo foi criado por uma versão mais nova do aplicativo."
        )
    try:
        config_data = data["config"]
        config = SweepConfig(
            start_hz=int(config_data["start_hz"]),
            stop_hz=int(config_data["stop_hz"]),
            points=int(config_data["points"]),
        )
        points = []
        for item in data["points"]:
            s21_data = item.get("s21")
            s21 = (
                complex(float(s21_data[0]), float(s21_data[1]))
                if s21_data
                else None
            )
            points.append(
                SweepPoint(
                    frequency_hz=int(item["frequency_hz"]),
                    s11=complex(float(item["s11"][0]), float(item["s11"][1])),
                    s21=s21,
                )
            )
        device_data = data.get("device", {})
        device = DeviceInfo(
            model=str(device_data.get("model", "desconhecido")),
            firmware=str(device_data.get("firmware", "desconhecido")),
            serial=str(device_data.get("serial", "")),
            info_text=str(device_data.get("info_text", "")),
            identified=bool(device_data.get("identified", False)),
        )
        markers = [
            Marker(
                id=int(item["id"]),
                name=str(item["name"]),
                frequency_hz=int(item["frequency_hz"]),
                estimated=bool(item.get("estimated", False)),
                note=str(item.get("note", "")),
            )
            for item in data.get("markers", [])
        ]
        measurement = Measurement(
            config=config,
            points=points,
            timestamp=str(
                data.get("timestamp", datetime.now(timezone.utc).isoformat())
            ),
            device=device,
            z0=float(data.get("z0", 50.0)),
            notes=str(data.get("notes", "")),
            markers=markers,
            schema_version=version or SCHEMA_VERSION,
        )
        if not math.isfinite(measurement.z0) or measurement.z0 <= 0:
            raise ValueError("Z0 deve ser um número positivo.")
    except (
        AttributeError,
        IndexError,
        KeyError,
        OverflowError,
        TypeError,
        ValueError,
    ) as exc:
        raise StorageError(f"Arquivo de medição inválido: {exc}") from exc
    if not measurement.points:
        raise StorageError("A medição não contém pontos.")
    if len(measurement.points) != measurement.config.points:
        raise StorageError(
            "A quantidade de pontos do arquivo não corresponde à configuração."
        )
    return measurement


def save_measurement(path: str | Path, measurement: Measurement) -> None:
    try:
        Path(path).write_text(
            json.dumps(measurement_to_dict(measurement), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError as exc:
        raise StorageError(f"Não foi possível salvar a medição: {exc}") from exc


def load_measurement(path: str | Path) -> Measurement:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise StorageError(f"Não foi possível abrir a medição: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise StorageError(
            "O arquivo de medição não está codificado em UTF-8 válido."
        ) from exc
    except json.JSONDecodeError as exc:
        raise StorageError(f"Arquivo JSON inválido: {exc}") from exc
    return measurement_from_dict(data)


def settings_path() -> Path:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return Path(base) / "VNAAcessivel" / SETTINGS_FILENAME


def load_settings(path: str | Path | None = None) -> AppSettings:
    target = Path(path) if path else settings_path()
    if not target.exists():
        return AppSettings()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        decimal_places = max(0, min(9, int(data.get("decimal_places", 3))))
        z0 = float(data.get("z0", 50.0))
        if not math.isfinite(z0) or z0 <= 0:
            z0 = 50.0
        font_size = max(8, min(36, int(data.get("font_size", 10))))
        announce_level = str(data.get("announce_level", "normal"))
        if announce_level not in ("normal", "curto", "nenhum"):
            announce_level = "normal"
        font_color = str(data.get("font_color", "auto"))
        if font_color not in FONT_COLOR_KEYS:
            font_color = "auto"
        auto_contrast = data.get("auto_contrast", True)
        if not isinstance(auto_contrast, bool):
            auto_contrast = True
        show_graph = data.get("show_analysis_graph", False)
        if not isinstance(show_graph, bool):
            show_graph = False
        send_diagnostics = data.get("send_diagnostics", True)
        if not isinstance(send_diagnostics, bool):
            send_diagnostics = True
        raw_result_fields = data.get("displayed_result_fields")
        if isinstance(raw_result_fields, list):
            displayed_result_fields = normalize_result_fields(raw_result_fields)
        else:
            displayed_result_fields = DEFAULT_RESULT_FIELDS
        if not displayed_result_fields:
            displayed_result_fields = DEFAULT_RESULT_FIELDS
        return AppSettings(
            decimal_places=decimal_places,
            z0=z0,
            font_size=font_size,
            announce_level=announce_level,
            last_directory=str(data.get("last_directory", "")),
            font_color=font_color,
            auto_contrast=auto_contrast,
            show_analysis_graph=show_graph,
            send_diagnostics=send_diagnostics,
            displayed_result_fields=displayed_result_fields,
        )
    except (OSError, ValueError, TypeError, AttributeError):
        return AppSettings()


def calibration_slots_path() -> Path:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return Path(base) / "VNAAcessivel" / CALIBRATION_SLOTS_FILENAME


def _validate_calibration_slot_record(record: CalibrationSlotRecord) -> None:
    if not 0 <= record.slot <= 4:
        raise StorageError("O slot de calibração deve estar entre 0 e 4.")
    if not record.name.strip():
        raise StorageError("O nome da calibração não pode ficar vazio.")
    if not record.saved_at.strip():
        raise StorageError("A data da calibração está vazia.")
    if record.start_hz <= 0 or record.stop_hz <= record.start_hz:
        raise StorageError("Faixa de frequência da calibração inválida.")
    if record.points < 2:
        raise StorageError("Quantidade de pontos da calibração inválida.")


def load_calibration_slots(
    path: str | Path | None = None,
) -> list[CalibrationSlotRecord]:
    target = Path(path) if path else calibration_slots_path()
    if not target.exists():
        return []
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return []
    if isinstance(data, dict):
        items = data.get("slots", [])
    elif isinstance(data, list):
        items = data
    else:
        return []
    records: dict[int, CalibrationSlotRecord] = {}
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            record = CalibrationSlotRecord(
                slot=int(item["slot"]),
                name=str(item["name"]).strip(),
                start_hz=int(item["start_hz"]),
                stop_hz=int(item["stop_hz"]),
                points=int(item["points"]),
                saved_at=str(item["saved_at"]),
            )
            _validate_calibration_slot_record(record)
        except (KeyError, TypeError, ValueError, StorageError):
            continue
        records[record.slot] = record
    return [records[slot] for slot in sorted(records)]


def save_calibration_slot_record(
    record: CalibrationSlotRecord, path: str | Path | None = None
) -> list[CalibrationSlotRecord]:
    """Grava o registro local, substituindo somente o slot informado."""
    _validate_calibration_slot_record(record)
    target = Path(path) if path else calibration_slots_path()
    records = load_calibration_slots(target)
    records = [item for item in records if item.slot != record.slot]
    records.append(record)
    records.sort(key=lambda item: item.slot)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "slots": [
            {
                "slot": item.slot,
                "name": item.name,
                "start_hz": item.start_hz,
                "stop_hz": item.stop_hz,
                "points": item.points,
                "saved_at": item.saved_at,
            }
            for item in records
        ]
    }
    try:
        target.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    except OSError as exc:
        raise StorageError(
            f"Não foi possível salvar o registro de calibração: {exc}"
        ) from exc
    return records


def save_settings(settings: AppSettings, path: str | Path | None = None) -> None:
    target = Path(path) if path else settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(
            {
                "decimal_places": settings.decimal_places,
                "z0": settings.z0,
                "font_size": settings.font_size,
                "announce_level": settings.announce_level,
                "last_directory": settings.last_directory,
                "font_color": settings.font_color,
                "auto_contrast": settings.auto_contrast,
                "show_analysis_graph": settings.show_analysis_graph,
                "send_diagnostics": settings.send_diagnostics,
                "displayed_result_fields": list(
                    normalize_result_fields(settings.displayed_result_fields)
                ),
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
