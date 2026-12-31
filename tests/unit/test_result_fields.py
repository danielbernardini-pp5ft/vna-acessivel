import json

from vna_acessivel.domain.models import AppSettings, SweepPoint
from vna_acessivel.domain.result_fields import (
    CATEGORY_TITLES,
    FIELD_LABELS,
    FIELD_ORDER,
    RESULT_FIELD_OPTIONS,
    normalize_result_fields,
    selected_fields_summary,
)
from vna_acessivel.domain.results_accessibility import build_results_view
from vna_acessivel.persistence.storage import load_settings, save_settings


def test_result_field_catalog_has_four_categories_and_thirteen_fields():
    assert tuple(CATEGORY_TITLES) == (
        "frequency",
        "impedance_swr",
        "s11",
        "s21",
    )
    assert len(RESULT_FIELD_OPTIONS) == 13
    assert len(FIELD_ORDER) == 13
    assert FIELD_LABELS["frequency"] == "Frequência medida"
    assert FIELD_LABELS["swr"] == "ROE"
    assert FIELD_LABELS["resistance"] == "Resistência (R)"
    assert FIELD_LABELS["reactance"] == "Reatância (X)"
    assert FIELD_LABELS["z_magnitude"] == "Módulo da impedância (|Z|)"
    assert FIELD_LABELS["z_angle"] == "Ângulo da impedância"
    assert FIELD_LABELS["s11_db"] == "S11 em decibéis"
    assert FIELD_LABELS["s11_phase"] == "Fase de S11"
    assert FIELD_LABELS["return_loss"] == "Perda de retorno"
    assert FIELD_LABELS["s21_db"] == "S21 em decibéis"
    assert FIELD_LABELS["s21_magnitude"] == "Módulo de S21"
    assert FIELD_LABELS["s21_phase"] == "Fase de S21"
    assert FIELD_LABELS["group_delay"] == "Atraso de grupo"
    categories = {category for category, _key, _label in RESULT_FIELD_OPTIONS}
    assert categories == set(CATEGORY_TITLES)


def test_normalize_result_fields_preserves_catalog_order_and_drops_unknown():
    assert normalize_result_fields(None) == FIELD_ORDER
    assert normalize_result_fields(("swr", "frequency", "swr", "invalido")) == (
        "frequency",
        "swr",
    )
    assert normalize_result_fields([]) == ()
    assert normalize_result_fields(("não existe",)) == ()
    assert selected_fields_summary(None) == "Todos os 13 campos selecionados."
    assert selected_fields_summary(()) == "Nenhum campo selecionado."
    assert selected_fields_summary(("frequency", "swr")) == (
        "2 de 13 campos selecionados."
    )


def test_settings_persistence_uses_all_fields_when_key_is_missing(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"font_size": 12}), encoding="utf-8")
    loaded = load_settings(path)
    assert loaded.displayed_result_fields == FIELD_ORDER


def test_settings_persistence_round_trips_selected_fields(tmp_path):
    path = tmp_path / "settings.json"
    settings = AppSettings(
        displayed_result_fields=("frequency", "swr", "z_magnitude"),
    )
    save_settings(settings, path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["displayed_result_fields"] == [
        "frequency",
        "swr",
        "z_magnitude",
    ]
    loaded = load_settings(path)
    assert loaded.displayed_result_fields == (
        "frequency",
        "swr",
        "z_magnitude",
    )


def test_settings_sanitize_invalid_or_empty_result_fields(tmp_path):
    for value in (
        ["desconhecido"],
        [],
        "frequency",
        {"frequency": True},
        ["frequency", "frequency", 123],
    ):
        path = tmp_path / "settings.json"
        path.write_text(
            json.dumps({"displayed_result_fields": value}), encoding="utf-8"
        )
        loaded = load_settings(path)
        if value == ["frequency", "frequency", 123]:
            assert loaded.displayed_result_fields == ("frequency",)
        else:
            assert loaded.displayed_result_fields == FIELD_ORDER


def build_point():
    return SweepPoint(
        frequency_hz=100_000_000,
        s11=complex(0.2, -0.1),
        s21=complex(0.5, 0.2),
    )


def test_build_results_view_filters_fields_without_changing_values():
    point = build_point()
    full = build_results_view(point, 50.0, 2, 1e-9)
    filtered = build_results_view(
        point,
        50.0,
        2,
        1e-9,
        displayed_fields=("frequency", "swr"),
    )
    assert [item.key for item in filtered.summary] == ["frequency", "swr"]
    assert [category.key for category in filtered.categories] == [
        "frequency",
        "impedance_swr",
    ]
    assert [item.key for item in filtered.categories[0].items] == [
        "frequency"
    ]
    assert [item.key for item in filtered.categories[1].items] == ["swr"]
    full_swr = next(
        item
        for category in full.categories
        for item in category.items
        if item.key == "swr"
    )
    filtered_swr = filtered.categories[1].items[0]
    assert filtered_swr.raw_value == full_swr.raw_value
    assert filtered_swr.value == full_swr.value
    assert filtered.summary_copy_text


def test_build_results_view_allows_only_s11_fields_with_empty_summary():
    view = build_results_view(
        build_point(),
        50.0,
        2,
        1e-9,
        displayed_fields=("s11_db", "s11_phase", "return_loss"),
    )
    assert view.summary == ()
    assert [category.key for category in view.categories] == ["s11"]
    assert [item.key for item in view.categories[0].items] == [
        "s11_db",
        "s11_phase",
        "return_loss",
    ]


def test_build_results_view_defaults_to_all_fields():
    view = build_results_view(build_point(), 50.0, 2, 1e-9)
    assert [item.key for item in view.summary] == [
        "frequency",
        "swr",
        "resistance",
        "reactance",
    ]
    assert [category.key for category in view.categories] == [
        "frequency",
        "impedance_swr",
        "s11",
        "s21",
    ]
