"""Modelo e formatação acessível dos resultados de medição.

Este módulo só prepara texto para apresentação. Os cálculos continuam em
``calculations.py`` e os valores numéricos originais não são alterados.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .calculations import (
    metrics_for_point,
    s21_db,
    s21_phase_deg,
)
from .models import SweepPoint
from .result_fields import (
    CATEGORY_DESCRIPTIONS,
    CATEGORY_FREQUENCY,
    CATEGORY_IMPEDANCE_SWR,
    CATEGORY_S11,
    CATEGORY_S21,
    CATEGORY_TITLES,
    normalize_result_fields,
)

SUMMARY_TITLE = "Resumo da medição"
DETAILS_TITLE = "Detalhes técnicos"


def _format_decimal_br(value: float, decimals: int, *, strip: bool = True) -> str:
    if math.isnan(value):
        return "não disponível"
    if math.isinf(value):
        return "infinita" if value > 0 else "indefinida"
    rounded = round(float(value), decimals)
    if abs(rounded) < 10 ** (-(decimals + 1)):
        rounded = 0.0
    text = f"{rounded:.{decimals}f}"
    if strip and "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in ("-0", "-0,0"):
        text = text.lstrip("-")
    return text.replace(".", ",")


def _signed_decimal_br(value: float, decimals: int, *, strip: bool = True) -> str:
    if not math.isfinite(value):
        return _format_decimal_br(value, decimals, strip=strip)
    text = _format_decimal_br(abs(value), decimals, strip=strip)
    if value < 0 and text != "0":
        return f"menos {text}"
    return text


def format_frequency_value(frequency_hz: int) -> tuple[str, str]:
    if frequency_hz >= 1_000_000:
        return _format_decimal_br(frequency_hz / 1_000_000, 6), "megahertz"
    if frequency_hz >= 1_000:
        return _format_decimal_br(frequency_hz / 1_000, 3), "quilohertz"
    return str(int(frequency_hz)), "hertz"


def format_frequency_compact(frequency_hz: int) -> str:
    value, unit = format_frequency_value(frequency_hz)
    suffix = {"megahertz": "MHz", "quilohertz": "kHz", "hertz": "Hz"}[unit]
    return f"{value} {suffix}"


def format_ohms_value(value: float | None, decimals: int = 3) -> tuple[str, str, bool]:
    if value is None or not math.isfinite(value):
        return "não disponível", "ohms", False
    return _signed_decimal_br(value, decimals), "ohms", True


def format_swr_value(value: float) -> tuple[str, str, bool]:
    if math.isnan(value):
        return "não disponível", "para 1", False
    if math.isinf(value):
        return "infinita", "para 1", True
    return _format_decimal_br(value, 2), "para 1", True


def format_db_value(value: float, decimals: int = 3) -> tuple[str, str, bool]:
    if not math.isfinite(value):
        if math.isnan(value):
            return "não disponível", "decibéis", False
        return ("menos infinito" if value < 0 else "infinito"), "decibéis", True
    return _signed_decimal_br(value, decimals), "decibéis", True


def format_angle_value(value: float | None, decimals: int = 3) -> tuple[str, str, bool]:
    if value is None or not math.isfinite(value):
        return "não disponível", "graus", False
    return _signed_decimal_br(value, decimals), "graus", True


def format_magnitude_value(value: float, decimals: int = 3) -> tuple[str, str, bool]:
    if not math.isfinite(value):
        return "não disponível", "adimensional", False
    return _format_decimal_br(value, decimals, strip=False), "adimensional", True


def format_group_delay_value(
    seconds: float | None, decimals: int = 3
) -> tuple[str, str, bool]:
    if seconds is None or not math.isfinite(seconds):
        return "não disponível", "segundos", False
    absolute = abs(seconds)
    if absolute < 1e-6:
        return _signed_decimal_br(seconds * 1e9, decimals), "nanossegundos", True
    if absolute < 1e-3:
        return _signed_decimal_br(seconds * 1e6, decimals), "microssegundos", True
    if absolute < 1.0:
        return _signed_decimal_br(seconds * 1e3, decimals), "milissegundos", True
    return _signed_decimal_br(seconds, decimals), "segundos", True


@dataclass(frozen=True)
class AccessibleMeasure:
    key: str
    label: str
    value: str
    unit: str
    description: str
    raw_value: float | int | None
    available: bool = True

    @property
    def value_with_unit(self) -> str:
        if not self.available or not self.unit:
            return self.value
        return f"{self.value} {self.unit}"

    @property
    def accessible_text(self) -> str:
        return f"{self.label}: {self.value_with_unit}. {self.description}"

    @property
    def copy_text(self) -> str:
        return self.value_with_unit


@dataclass(frozen=True)
class ResultsCategory:
    key: str
    title: str
    description: str
    items: tuple[AccessibleMeasure, ...]

    @property
    def accessible_title(self) -> str:
        return f"Categoria {self.title}"


@dataclass(frozen=True)
class ResultsView:
    summary_title: str
    details_title: str
    summary: tuple[AccessibleMeasure, ...]
    categories: tuple[ResultsCategory, ...]

    @property
    def summary_copy_text(self) -> str:
        return "\n".join(
            f"{item.label}: {item.value_with_unit}" for item in self.summary
        )

    def category(self, key: str) -> ResultsCategory:
        for category in self.categories:
            if category.key == key:
                return category
        raise KeyError(key)


def _measure(
    key: str,
    label: str,
    formatted: tuple[str, str, bool],
    description: str,
    raw_value: float | int | None,
    *,
    force_available: bool = False,
) -> AccessibleMeasure:
    value, unit, available = formatted
    return AccessibleMeasure(
        key=key,
        label=label,
        value=value,
        unit=unit,
        description=description,
        raw_value=raw_value,
        available=available or force_available,
    )


def build_results_view(
    point: SweepPoint,
    z0: float = 50.0,
    decimals: int = 3,
    group_delay_seconds: float | None = None,
    displayed_fields=None,
) -> ResultsView:
    """Monta a visão acessível sem modificar o ponto nem os cálculos."""
    selected = set(normalize_result_fields(displayed_fields))
    metrics = metrics_for_point(point, z0)
    impedance = metrics.impedance

    frequency_item = _measure(
        "frequency",
        "Frequência",
        (*format_frequency_value(point.frequency_hz), True),
        "Frequência do ponto selecionado na varredura.",
        point.frequency_hz,
    )
    swr_item = _measure(
        "swr",
        "ROE",
        format_swr_value(metrics.swr),
        "Relação de onda estacionária. Quanto mais perto de 1 para 1, melhor o casamento.",
        metrics.swr,
    )
    if impedance is None:
        resistance_item = _measure(
            "resistance",
            "Resistência",
            ("não disponível", "ohms", False),
            "Parte real da impedância medida. Não calculável para este valor de S11.",
            None,
        )
        reactance_item = _measure(
            "reactance",
            "Reatância",
            ("não disponível", "ohms", False),
            "Parte imaginária da impedância medida. Não calculável para este valor de S11.",
            None,
        )
    else:
        resistance_item = _measure(
            "resistance",
            "Resistência",
            format_ohms_value(impedance.real, decimals),
            "Parte real da impedância medida.",
            impedance.real,
        )
        reactance_item = _measure(
            "reactance",
            "Reatância",
            format_ohms_value(impedance.imag, decimals),
            "Parte imaginária da impedância medida. Positiva é indutiva; negativa é capacitiva.",
            impedance.imag,
        )
    z_magnitude_item = _measure(
        "z_magnitude",
        "Módulo da impedância",
        format_ohms_value(metrics.z_magnitude, decimals),
        "Tamanho total da impedância medida.",
        metrics.z_magnitude,
    )
    z_angle_item = _measure(
        "z_angle",
        "Ângulo da impedância",
        format_angle_value(metrics.z_angle_deg, decimals),
        "Ângulo da impedância em relação à resistência.",
        metrics.z_angle_deg,
    )
    s11_db_item = _measure(
        "s11_db",
        "S11",
        format_db_value(metrics.s11_db, decimals),
        "Coeficiente de reflexão da Porta 1 em decibéis.",
        metrics.s11_db,
    )
    s11_phase_item = _measure(
        "s11_phase",
        "Fase de S11",
        format_angle_value(metrics.s11_phase_deg, decimals),
        "Ângulo do coeficiente de reflexão da Porta 1.",
        metrics.s11_phase_deg,
    )
    return_loss_item = _measure(
        "return_loss",
        "Perda de retorno",
        format_db_value(metrics.return_loss_db, decimals),
        "Perda de retorno da Porta 1 em decibéis.",
        metrics.return_loss_db,
    )

    s21_items: tuple[AccessibleMeasure, ...]
    if point.s21 is not None:
        s21_value = s21_db(point.s21)
        s21_phase = s21_phase_deg(point.s21)
        s21_mag = abs(point.s21)
        group_delay_item = _measure(
            "group_delay",
            "Atraso de grupo",
            format_group_delay_value(group_delay_seconds, decimals),
            "Tempo de atraso do sinal obtido pela variação da fase de S21.",
            group_delay_seconds,
        )
        if not group_delay_item.available:
            group_delay_item = AccessibleMeasure(
                key="group_delay",
                label="Atraso de grupo",
                value="não disponível",
                unit="segundos",
                description="Não disponível para este ponto da medição.",
                raw_value=group_delay_seconds,
                available=False,
            )
        s21_items = (
            _measure(
                "s21_db",
                "S21",
                format_db_value(s21_value, decimals),
                "Ganho ou atenuação da Porta 1 para a Porta 2 em decibéis.",
                s21_value,
            ),
            _measure(
                "s21_magnitude",
                "Módulo de S21",
                format_magnitude_value(s21_mag, decimals),
                "Relação de amplitude entre a Porta 2 e a Porta 1.",
                s21_mag,
            ),
            _measure(
                "s21_phase",
                "Fase de S21",
                format_angle_value(s21_phase, decimals),
                "Defasagem entre a Porta 1 e a Porta 2.",
                s21_phase,
            ),
            group_delay_item,
        )
    else:
        unavailable = "Não disponível porque esta medição não tem dados de S21."
        s21_items = (
            AccessibleMeasure(
                "s21_db", "S21", "não disponível", "decibéis", unavailable, None, False
            ),
            AccessibleMeasure(
                "s21_magnitude",
                "Módulo de S21",
                "não disponível",
                "adimensional",
                unavailable,
                None,
                False,
            ),
            AccessibleMeasure(
                "s21_phase",
                "Fase de S21",
                "não disponível",
                "graus",
                unavailable,
                None,
                False,
            ),
            AccessibleMeasure(
                "group_delay",
                "Atraso de grupo",
                "não disponível",
                "segundos",
                unavailable,
                None,
                False,
            ),
        )

    categories = (
        ResultsCategory(
            key=CATEGORY_FREQUENCY,
            title=CATEGORY_TITLES[CATEGORY_FREQUENCY],
            description=CATEGORY_DESCRIPTIONS[CATEGORY_FREQUENCY],
            items=(frequency_item,),
        ),
        ResultsCategory(
            key=CATEGORY_IMPEDANCE_SWR,
            title=CATEGORY_TITLES[CATEGORY_IMPEDANCE_SWR],
            description=CATEGORY_DESCRIPTIONS[CATEGORY_IMPEDANCE_SWR],
            items=(
                swr_item,
                resistance_item,
                reactance_item,
                z_magnitude_item,
                z_angle_item,
            ),
        ),
        ResultsCategory(
            key=CATEGORY_S11,
            title=CATEGORY_TITLES[CATEGORY_S11],
            description=CATEGORY_DESCRIPTIONS[CATEGORY_S11],
            items=(s11_db_item, s11_phase_item, return_loss_item),
        ),
        ResultsCategory(
            key=CATEGORY_S21,
            title=CATEGORY_TITLES[CATEGORY_S21],
            description=CATEGORY_DESCRIPTIONS[CATEGORY_S21],
            items=s21_items,
        ),
    )
    summary = tuple(
        item
        for item in (
            frequency_item,
            swr_item,
            resistance_item,
            reactance_item,
        )
        if item.key in selected
    )
    filtered_categories = tuple(
        ResultsCategory(
            key=category.key,
            title=category.title,
            description=category.description,
            items=tuple(
                item for item in category.items if item.key in selected
            ),
        )
        for category in categories
        if any(item.key in selected for item in category.items)
    )
    return ResultsView(
        summary_title=SUMMARY_TITLE,
        details_title=DETAILS_TITLE,
        summary=summary,
        categories=filtered_categories,
    )


def compact_table_values(
    point: SweepPoint,
    z0: float = 50.0,
    decimals: int = 3,
    group_delay_seconds: float | None = None,
) -> dict[str, str]:
    """Valores compactos para a tabela de pontos, com vírgula decimal."""
    metrics = metrics_for_point(point, z0)
    impedance = metrics.impedance

    def compact_ohms(value: float | None) -> str:
        if value is None or not math.isfinite(value):
            return "não disponível"
        return f"{_signed_decimal_br(value, decimals)} Ω"

    def compact_db(value: float) -> str:
        if not math.isfinite(value):
            return "não disponível"
        return f"{_signed_decimal_br(value, decimals)} dB"

    def compact_angle(value: float | None) -> str:
        if value is None or not math.isfinite(value):
            return "não disponível"
        return f"{_signed_decimal_br(value, decimals)}°"

    return {
        "frequency": format_frequency_compact(point.frequency_hz),
        "swr": f"{format_swr_value(metrics.swr)[0]}:1",
        "resistance": compact_ohms(impedance.real if impedance else None),
        "reactance": compact_ohms(impedance.imag if impedance else None),
        "z_magnitude": compact_ohms(metrics.z_magnitude),
        "z_angle": compact_angle(metrics.z_angle_deg),
        "return_loss": compact_db(metrics.return_loss_db),
        "s11_db": compact_db(metrics.s11_db),
        "s11_phase": compact_angle(metrics.s11_phase_deg),
        "group_delay": (
            format_group_delay_value(group_delay_seconds, decimals)[0]
            + (
                f" {format_group_delay_value(group_delay_seconds, decimals)[1]}"
                if format_group_delay_value(group_delay_seconds, decimals)[2]
                else ""
            )
        ),
    }
