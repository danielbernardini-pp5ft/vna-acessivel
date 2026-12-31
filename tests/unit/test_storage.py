import json

import pytest

from vna_acessivel.domain.models import (
    DeviceInfo,
    Marker,
    Measurement,
    SweepConfig,
    SweepPoint,
)
from vna_acessivel.persistence.storage import (
    StorageError,
    load_measurement,
    load_settings,
    measurement_from_dict,
    measurement_to_dict,
    save_measurement,
    save_settings,
)
from vna_acessivel.domain.models import AppSettings


def build_measurement():
    return Measurement(
        config=SweepConfig(76_000_000, 108_000_000, 3),
        points=[
            SweepPoint(76_000_000, complex(0.1, -0.2)),
            SweepPoint(92_000_000, complex(0.01, 0.02)),
            SweepPoint(108_000_000, complex(0.3, 0.1)),
        ],
        device=DeviceInfo(model="NanoVNA-H4", firmware="1.2.44"),
        z0=50.0,
        notes="teste",
    )


def test_measurement_round_trip_file(tmp_path):
    measurement = build_measurement()
    measurement.markers.append(Marker(1, "Ressonância", 92_000_000))
    path = tmp_path / "medicao.json"
    save_measurement(path, measurement)
    loaded = load_measurement(path)
    assert loaded.config == measurement.config
    assert loaded.points[1].s11 == measurement.points[1].s11
    assert loaded.device.model == "NanoVNA-H4"
    assert loaded.z0 == 50.0
    assert loaded.notes == "teste"
    assert loaded.markers[0].name == "Ressonância"


def test_measurement_dict_contains_schema_version():
    data = measurement_to_dict(build_measurement())
    assert data["schema_version"] == 1
    assert data["points"][0]["s11"] == [0.1, -0.2]
    assert data["schema_version"] == 1


def test_measurement_from_newer_schema_is_rejected():
    data = measurement_to_dict(build_measurement())
    data["schema_version"] = 99
    with pytest.raises(StorageError):
        measurement_from_dict(data)


def test_invalid_measurement_file(tmp_path):
    path = tmp_path / "invalido.json"
    path.write_text('{"foo": 1}', encoding="utf-8")
    with pytest.raises(StorageError):
        load_measurement(path)


def test_invalid_json_file(tmp_path):
    path = tmp_path / "invalido.json"
    path.write_text("not json", encoding="utf-8")
    with pytest.raises(StorageError):
        load_measurement(path)


def test_measurement_without_points_is_rejected():
    data = measurement_to_dict(build_measurement())
    data["points"] = []
    with pytest.raises(StorageError):
        measurement_from_dict(data)


def test_measurement_with_wrong_point_count_is_rejected():
    data = measurement_to_dict(build_measurement())
    data["points"] = data["points"][:2]
    with pytest.raises(StorageError):
        measurement_from_dict(data)


def test_measurement_with_invalid_z0_is_rejected():
    data = measurement_to_dict(build_measurement())
    data["z0"] = 0
    with pytest.raises(StorageError):
        measurement_from_dict(data)
    data["z0"] = float("nan")
    with pytest.raises(StorageError):
        measurement_from_dict(data)


def test_measurement_with_malformed_points_is_rejected():
    data = measurement_to_dict(build_measurement())
    data["points"] = {"nao": "e uma lista"}
    with pytest.raises(StorageError):
        measurement_from_dict(data)


def test_measurement_file_with_invalid_utf8_is_rejected(tmp_path):
    path = tmp_path / "medicao.json"
    path.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(StorageError):
        load_measurement(path)


def test_settings_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    settings = AppSettings(
        decimal_places=4,
        z0=75.0,
        font_size=14,
        announce_level="curto",
        last_directory=str(tmp_path),
        font_color="yellow",
        auto_contrast=False,
        show_analysis_graph=True,
    )
    save_settings(settings, path)
    loaded = load_settings(path)
    assert loaded == settings


def test_settings_sanitize_display_fields(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "font_color": "invalid",
                "auto_contrast": "sim",
                "show_analysis_graph": 1,
                "font_size": 99,
            }
        ),
        encoding="utf-8",
    )
    loaded = load_settings(path)
    assert loaded.font_color == "auto"
    assert loaded.auto_contrast is True
    assert loaded.show_analysis_graph is False
    assert loaded.font_size == 36


def test_missing_settings_returns_defaults(tmp_path):
    loaded = load_settings(tmp_path / "nao_existe.json")
    assert loaded.decimal_places == 3
    assert loaded.z0 == 50.0


def test_corrupt_settings_returns_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(["lista"]), encoding="utf-8")
    loaded = load_settings(path)
    assert loaded == AppSettings()


def test_graphs_are_disabled_by_default(tmp_path):
    assert AppSettings().show_analysis_graph is False
    loaded = load_settings(tmp_path / "nao_existe.json")
    assert loaded.show_analysis_graph is False


def test_old_settings_without_graph_key_keep_graphs_disabled(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"font_size": 12}), encoding="utf-8")
    loaded = load_settings(path)
    assert loaded.show_analysis_graph is False
    assert loaded.font_size == 12


def test_existing_enabled_graph_preference_is_preserved(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps({"show_analysis_graph": True}), encoding="utf-8"
    )
    loaded = load_settings(path)
    assert loaded.show_analysis_graph is True
    save_settings(loaded, path)
    assert load_settings(path).show_analysis_graph is True


def test_graph_preference_round_trips_both_states(tmp_path):
    for value in (False, True):
        path = tmp_path / f"settings-{value}.json"
        save_settings(AppSettings(show_analysis_graph=value), path)
        assert load_settings(path).show_analysis_graph is value


def test_calibration_slot_records_round_trip_and_replace_only_same_slot(
    tmp_path,
):
    from vna_acessivel.domain.models import CalibrationSlotRecord
    from vna_acessivel.persistence.storage import (
        load_calibration_slots,
        save_calibration_slot_record,
    )

    path = tmp_path / "calibration_slots.json"
    assert load_calibration_slots(path) == []
    first = CalibrationSlotRecord(
        slot=0,
        name="OSL 76-108 MHz",
        start_hz=76_000_000,
        stop_hz=108_000_000,
        points=401,
        saved_at="2026-12-18T12:00:00+00:00",
    )
    second = CalibrationSlotRecord(
        slot=1,
        name="2 portas",
        start_hz=3_000_000,
        stop_hz=30_000_000,
        points=101,
        saved_at="2026-12-18T12:05:00+00:00",
    )
    replacement = CalibrationSlotRecord(
        slot=0,
        name="OSL nova",
        start_hz=144_000_000,
        stop_hz=148_000_000,
        points=201,
        saved_at="2026-12-18T12:10:00+00:00",
    )
    save_calibration_slot_record(first, path)
    save_calibration_slot_record(second, path)
    save_calibration_slot_record(replacement, path)
    records = load_calibration_slots(path)
    assert [record.slot for record in records] == [0, 1]
    assert records[0] == replacement
    assert records[1] == second


def test_calibration_slot_record_validation_and_corrupt_file(tmp_path):
    from vna_acessivel.domain.models import CalibrationSlotRecord
    from vna_acessivel.persistence.storage import (
        StorageError,
        load_calibration_slots,
        save_calibration_slot_record,
    )

    path = tmp_path / "calibration_slots.json"
    for bad in (
        CalibrationSlotRecord(5, "x", 1, 2, 3, "agora"),
        CalibrationSlotRecord(-1, "x", 1, 2, 3, "agora"),
        CalibrationSlotRecord(0, "  ", 1, 2, 3, "agora"),
        CalibrationSlotRecord(0, "x", 0, 2, 3, "agora"),
        CalibrationSlotRecord(0, "x", 2, 2, 3, "agora"),
        CalibrationSlotRecord(0, "x", 1, 2, 1, "agora"),
        CalibrationSlotRecord(0, "x", 1, 2, 3, " "),
    ):
        with pytest.raises(StorageError):
            save_calibration_slot_record(bad, path)
    path.write_text("not json", encoding="utf-8")
    assert load_calibration_slots(path) == []


def test_invalid_settings_values_are_sanitized(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "decimal_places": 99,
                "z0": float("nan"),
                "font_size": 1,
                "announce_level": "desconhecido",
            }
        ),
        encoding="utf-8",
    )
    loaded = load_settings(path)
    assert loaded.decimal_places == 9
    assert loaded.z0 == 50.0
    assert loaded.font_size == 8
    assert loaded.announce_level == "normal"
