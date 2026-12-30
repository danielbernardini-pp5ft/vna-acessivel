import math

import pytest

from vna_acessivel.domain.calculations import metrics_for_point
from vna_acessivel.domain.models import SweepPoint
from vna_acessivel.domain.results_accessibility import (
    CATEGORY_TITLES,
    build_results_view,
    compact_table_values,
    format_angle_value,
    format_db_value,
    format_frequency_value,
    format_group_delay_value,
    format_magnitude_value,
    format_ohms_value,
    format_swr_value,
)


def sample_point() -> SweepPoint:
    return SweepPoint(
        144_000_000,
        complex(0.1, 0.2),
        complex(0.0, 0.1),
    )


def test_results_are_organized_into_semantic_categories_and_items():
    view = build_results_view(
        sample_point(), 50.0, 3, group_delay_seconds=1.997e-9
    )
    assert view.summary_title == "Resumo da medição"
    assert view.details_title == "Detalhes técnicos"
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
    assert [category.title for category in view.categories] == [
        "Frequência",
        "Impedância e ROE",
        "Parâmetros S11",
        "Parâmetros S21",
    ]
    assert [item.key for item in view.category("impedance_swr").items] == [
        "swr",
        "resistance",
        "reactance",
        "z_magnitude",
        "z_angle",
    ]
    assert [item.key for item in view.category("s11").items] == [
        "s11_db",
        "s11_phase",
        "return_loss",
    ]
    assert [item.key for item in view.category("s21").items] == [
        "s21_db",
        "s21_magnitude",
        "s21_phase",
        "group_delay",
    ]
    for category in view.categories:
        assert category.accessible_title == f"Categoria {category.title}"
        assert category.description
        for item in category.items:
            assert item.label
            assert item.unit
            assert item.description
            assert item.value
            assert item.label in item.accessible_text
            assert item.value_with_unit in item.accessible_text
            assert item.description in item.accessible_text


def test_brazilian_formatting_uses_comma_and_spoken_units():
    assert format_frequency_value(144_000_000) == ("144", "megahertz")
    assert format_frequency_value(145_123_456) == ("145,123456", "megahertz")
    assert format_swr_value(7.47) == ("7,47", "para 1", True)
    assert format_ohms_value(50.0, 3) == ("50", "ohms", True)
    assert format_ohms_value(118.385, 3) == ("118,385", "ohms", True)
    assert format_db_value(-2.339, 3) == ("menos 2,339", "decibéis", True)
    assert format_angle_value(67.103, 3) == ("67,103", "graus", True)
    assert format_angle_value(-103.680, 3) == (
        "menos 103,68",
        "graus",
        True,
    )
    assert format_magnitude_value(0.980, 3) == ("0,980", "adimensional", True)
    assert format_group_delay_value(1.997e-9, 3) == (
        "1,997",
        "nanossegundos",
        True,
    )
    assert format_group_delay_value(2.5e-6, 3) == (
        "2,5",
        "microssegundos",
        True,
    )
    assert format_group_delay_value(None, 3) == (
        "não disponível",
        "segundos",
        False,
    )


def test_view_uses_brazilian_decimal_separator_in_every_measure():
    view = build_results_view(
        sample_point(), 50.0, 3, group_delay_seconds=1.997e-9
    )
    items = [item for category in view.categories for item in category.items]
    for item in items:
        assert "." not in item.value
        if item.unit:
            assert item.unit in item.value_with_unit


def test_formatting_preserves_numeric_precision_and_does_not_change_point():
    point = sample_point()
    original_s11 = complex(point.s11)
    metrics = metrics_for_point(point, 50.0)
    view = build_results_view(point, 50.0, 3, 1.997e-9)
    items = {item.key: item for category in view.categories for item in category.items}
    assert point.s11 == original_s11
    assert point.frequency_hz == 144_000_000
    assert metrics.impedance is not None
    assert items["frequency"].raw_value == 144_000_000
    assert items["swr"].raw_value == pytest.approx(metrics.swr)
    assert items["resistance"].raw_value == pytest.approx(metrics.impedance.real)
    assert items["reactance"].raw_value == pytest.approx(metrics.impedance.imag)
    assert items["s11_db"].raw_value == pytest.approx(metrics.s11_db)
    assert items["return_loss"].raw_value == pytest.approx(metrics.return_loss_db)
    assert items["group_delay"].raw_value == pytest.approx(1.997e-9)
    # Arredondar a apresentação não altera os dados técnicos originais.
    expected_impedance = (1 + point.s11) / (1 - point.s11) * 50.0
    assert metrics.impedance.real == pytest.approx(expected_impedance.real)
    assert metrics.impedance.imag == pytest.approx(expected_impedance.imag)


def test_s21_category_explains_unavailable_values_without_s21():
    point = SweepPoint(100_000_000, complex(0.1, 0.0), None)
    view = build_results_view(point, 50.0, 3)
    s21 = view.category("s21")
    assert all(not item.available for item in s21.items)
    assert all(item.value == "não disponível" for item in s21.items)
    assert all("não tem dados de S21" in item.description for item in s21.items)


def test_summary_contains_only_essential_measures_and_details_have_all():
    view = build_results_view(
        sample_point(), 50.0, 3, group_delay_seconds=1.997e-9
    )
    summary_keys = {item.key for item in view.summary}
    assert summary_keys == {"frequency", "swr", "resistance", "reactance"}
    detail_keys = {
        item.key for category in view.categories for item in category.items
    }
    assert summary_keys.issubset(detail_keys)
    assert detail_keys == {
        "frequency",
        "swr",
        "resistance",
        "reactance",
        "z_magnitude",
        "z_angle",
        "s11_db",
        "s11_phase",
        "return_loss",
        "s21_db",
        "s21_magnitude",
        "s21_phase",
        "group_delay",
    }
    assert "Frequência:" in view.summary_copy_text
    assert "ROE:" in view.summary_copy_text


def test_compact_table_values_use_brazilian_comma_and_units():
    point = SweepPoint(144_000_000, complex(0.1, 0.2), None)
    values = compact_table_values(point, 50.0, 3, 1.997e-9)
    assert values["frequency"] == "144 MHz"
    assert "," in values["swr"]
    assert values["resistance"].endswith(" Ω")
    assert "." not in values["s11_db"]
    assert math.isfinite(metrics_for_point(point, 50.0).swr)
    assert CATEGORY_TITLES["s11"] == "Parâmetros S11"
