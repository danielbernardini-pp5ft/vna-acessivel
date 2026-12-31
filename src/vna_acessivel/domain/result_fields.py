"""Catálogo dos campos de resultado que podem ser exibidos."""

from __future__ import annotations

from collections.abc import Iterable

CATEGORY_FREQUENCY = "frequency"
CATEGORY_IMPEDANCE_SWR = "impedance_swr"
CATEGORY_S11 = "s11"
CATEGORY_S21 = "s21"

CATEGORY_TITLES = {
    CATEGORY_FREQUENCY: "Frequência",
    CATEGORY_IMPEDANCE_SWR: "Impedância e ROE",
    CATEGORY_S11: "Parâmetros S11",
    CATEGORY_S21: "Parâmetros S21",
}

CATEGORY_DESCRIPTIONS = {
    CATEGORY_FREQUENCY: "Frequência do ponto selecionado na varredura.",
    CATEGORY_IMPEDANCE_SWR: "Casamento e impedância na Porta 1.",
    CATEGORY_S11: "Reflexão na Porta 1.",
    CATEGORY_S21: "Transmissão da Porta 1 para a Porta 2.",
}

# Ordem das categorias e dos campos na tela de configuração e nos resultados.
RESULT_FIELD_OPTIONS: tuple[tuple[str, str, str], ...] = (
    (CATEGORY_FREQUENCY, "frequency", "Frequência medida"),
    (CATEGORY_IMPEDANCE_SWR, "swr", "ROE"),
    (CATEGORY_IMPEDANCE_SWR, "resistance", "Resistência (R)"),
    (CATEGORY_IMPEDANCE_SWR, "reactance", "Reatância (X)"),
    (CATEGORY_IMPEDANCE_SWR, "z_magnitude", "Módulo da impedância (|Z|)"),
    (CATEGORY_IMPEDANCE_SWR, "z_angle", "Ângulo da impedância"),
    (CATEGORY_S11, "s11_db", "S11 em decibéis"),
    (CATEGORY_S11, "s11_phase", "Fase de S11"),
    (CATEGORY_S11, "return_loss", "Perda de retorno"),
    (CATEGORY_S21, "s21_db", "S21 em decibéis"),
    (CATEGORY_S21, "s21_magnitude", "Módulo de S21"),
    (CATEGORY_S21, "s21_phase", "Fase de S21"),
    (CATEGORY_S21, "group_delay", "Atraso de grupo"),
)

FIELD_ORDER: tuple[str, ...] = tuple(
    key for _category, key, _label in RESULT_FIELD_OPTIONS
)
FIELD_LABELS: dict[str, str] = {
    key: label for _category, key, label in RESULT_FIELD_OPTIONS
}
FIELD_CATEGORY: dict[str, str] = {
    key: category for category, key, _label in RESULT_FIELD_OPTIONS
}
FIELDS_BY_CATEGORY: dict[str, tuple[str, ...]] = {
    category: tuple(
        key
        for option_category, key, _label in RESULT_FIELD_OPTIONS
        if option_category == category
    )
    for category in CATEGORY_TITLES
}
DEFAULT_RESULT_FIELDS: tuple[str, ...] = FIELD_ORDER

SUMMARY_FIELD_KEYS: tuple[str, ...] = (
    "frequency",
    "swr",
    "resistance",
    "reactance",
)


def normalize_result_fields(
    fields: Iterable[str] | str | None,
) -> tuple[str, ...]:
    """Mantém só campos conhecidos, sem repetição e na ordem do catálogo."""
    if fields is None:
        return DEFAULT_RESULT_FIELDS
    if isinstance(fields, str):
        values = (fields,)
    else:
        try:
            values = tuple(fields)
        except TypeError:
            return DEFAULT_RESULT_FIELDS
    selected = {str(value) for value in values}
    return tuple(key for key in FIELD_ORDER if key in selected)


def selected_field_count(fields: Iterable[str] | None) -> int:
    return len(normalize_result_fields(fields))


def selected_fields_summary(fields: Iterable[str] | None) -> str:
    selected = normalize_result_fields(fields)
    total = len(FIELD_ORDER)
    if len(selected) == total:
        return f"Todos os {total} campos selecionados."
    if not selected:
        return "Nenhum campo selecionado."
    return f"{len(selected)} de {total} campos selecionados."
