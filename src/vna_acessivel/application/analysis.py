from __future__ import annotations

from dataclasses import dataclass

from ..domain.calculations import (
    SwrRegion,
    min_swr_point,
    nearest_point,
    s21_db,
    sort_points,
    swr_from_gamma,
    swr_regions,
    zero_reactance_frequency_hz,
)
from ..domain.formatting import (
    format_db,
    format_frequency_hz,
    format_impedance,
    format_q,
    format_swr,
)
from ..domain.models import Measurement, SweepPoint


@dataclass(frozen=True)
class AnalysisResult:
    min_swr: float
    min_frequency_hz: int
    min_point: SweepPoint
    min_impedance: complex | None
    z0: float
    swr_limit: float
    regions: tuple[SwrRegion, ...]
    target_frequency_hz: int | None = None
    target_point: SweepPoint | None = None
    target_swr: float | None = None
    target_distance_hz: int | None = None
    bandwidth_hz: int | None = None
    band_start_hz: int | None = None
    band_end_hz: int | None = None
    bandwidth_limited_by_sweep: bool = False
    q_factor: float | None = None
    zero_reactance_frequency_hz: int | None = None
    s21_peak_frequency_hz: int | None = None
    s21_peak_db: float | None = None
    s21_bandwidth_3db_hz: int | None = None
    s21_bandwidth_limited_by_sweep: bool = False
    s21_q_factor: float | None = None


@dataclass(frozen=True)
class ComparisonResult:
    first: AnalysisResult
    second: AnalysisResult
    min_swr_delta: float
    min_frequency_delta_hz: int
    target_swr_delta: float | None
    first_bandwidth_hz: int
    second_bandwidth_hz: int
    bandwidth_delta_hz: int


def analyze(
    measurement: Measurement,
    target_frequency_hz: int | None = None,
    swr_limit: float = 2.0,
) -> AnalysisResult:
    if not measurement.points:
        raise ValueError("A medição não possui pontos para análise.")
    if swr_limit <= 1.0:
        raise ValueError("O limite de ROE deve ser maior que 1:1.")
    best = min_swr_point(measurement.points)
    assert best is not None
    best_point, best_swr = best
    regions = tuple(swr_regions(measurement.points, swr_limit))
    ordered = sort_points(measurement.points)
    target_point = None
    target_swr = None
    target_distance = None
    if target_frequency_hz is not None:
        target_point = nearest_point(measurement.points, target_frequency_hz)
        if target_point is not None:
            target_swr = swr_from_gamma(target_point.s11)
            target_distance = abs(target_point.frequency_hz - target_frequency_hz)

    resonance_frequency = best_point.frequency_hz
    resonance_band = next(
        (
            region
            for region in regions
            if region.start_hz <= resonance_frequency <= region.end_hz
        ),
        None,
    )
    bandwidth_hz = (
        resonance_band.width_hz
        if resonance_band is not None and resonance_band.width_hz > 0
        else None
    )
    band_start_hz = resonance_band.start_hz if resonance_band is not None else None
    band_end_hz = resonance_band.end_hz if resonance_band is not None else None
    bandwidth_limited_by_sweep = resonance_band is not None and (
        resonance_band.start_hz <= ordered[0].frequency_hz
        or resonance_band.end_hz >= ordered[-1].frequency_hz
    )
    q_factor = (
        resonance_frequency / bandwidth_hz
        if bandwidth_hz is not None and bandwidth_hz > 0
        else None
    )
    zero_x = zero_reactance_frequency_hz(
        ordered, measurement.z0, resonance_frequency
    )

    s21_peak_frequency_hz: int | None = None
    s21_peak_db: float | None = None
    s21_bandwidth_3db_hz: int | None = None
    s21_bandwidth_limited_by_sweep = False
    s21_q_factor: float | None = None
    s21_points = [point for point in ordered if point.s21 is not None]
    if s21_points:
        peak = max(s21_points, key=lambda point: s21_db(point.s21))
        assert peak.s21 is not None
        peak_db = s21_db(peak.s21)
        s21_peak_frequency_hz = peak.frequency_hz
        s21_peak_db = peak_db
        threshold = peak_db - 3.0
        peak_index = s21_points.index(peak)
        left = peak_index
        while left > 0 and s21_db(s21_points[left - 1].s21) >= threshold:
            left -= 1
        right = peak_index
        while (
            right < len(s21_points) - 1
            and s21_db(s21_points[right + 1].s21) >= threshold
        ):
            right += 1
        start = s21_points[left].frequency_hz
        end = s21_points[right].frequency_hz
        width = end - start
        if width > 0:
            s21_bandwidth_3db_hz = width
            s21_q_factor = peak.frequency_hz / width
        s21_bandwidth_limited_by_sweep = (
            start <= s21_points[0].frequency_hz
            or end >= s21_points[-1].frequency_hz
        )

    return AnalysisResult(
        min_swr=best_swr,
        min_frequency_hz=best_point.frequency_hz,
        min_point=best_point,
        min_impedance=_impedance(best_point, measurement.z0),
        z0=measurement.z0,
        swr_limit=swr_limit,
        regions=regions,
        target_frequency_hz=target_frequency_hz,
        target_point=target_point,
        target_swr=target_swr,
        target_distance_hz=target_distance,
        bandwidth_hz=bandwidth_hz,
        band_start_hz=band_start_hz,
        band_end_hz=band_end_hz,
        bandwidth_limited_by_sweep=bandwidth_limited_by_sweep,
        q_factor=q_factor,
        zero_reactance_frequency_hz=zero_x,
        s21_peak_frequency_hz=s21_peak_frequency_hz,
        s21_peak_db=s21_peak_db,
        s21_bandwidth_3db_hz=s21_bandwidth_3db_hz,
        s21_bandwidth_limited_by_sweep=s21_bandwidth_limited_by_sweep,
        s21_q_factor=s21_q_factor,
    )


def compare(
    first: Measurement,
    second: Measurement,
    target_frequency_hz: int | None = None,
    swr_limit: float = 2.0,
) -> ComparisonResult:
    first_result = analyze(first, target_frequency_hz, swr_limit)
    second_result = analyze(second, target_frequency_hz, swr_limit)
    target_delta = None
    if first_result.target_swr is not None and second_result.target_swr is not None:
        target_delta = second_result.target_swr - first_result.target_swr
    first_bandwidth = _bandwidth_near_min(first_result)
    second_bandwidth = _bandwidth_near_min(second_result)
    return ComparisonResult(
        first=first_result,
        second=second_result,
        min_swr_delta=second_result.min_swr - first_result.min_swr,
        min_frequency_delta_hz=(
            second_result.min_frequency_hz - first_result.min_frequency_hz
        ),
        target_swr_delta=target_delta,
        first_bandwidth_hz=first_bandwidth,
        second_bandwidth_hz=second_bandwidth,
        bandwidth_delta_hz=second_bandwidth - first_bandwidth,
    )


def _bandwidth_near_min(result: AnalysisResult) -> int:
    for region in result.regions:
        if region.start_hz <= result.min_frequency_hz <= region.end_hz:
            return region.width_hz
    return 0


def format_analysis(
    result: AnalysisResult,
    decimals: int = 3,
    include_advanced: bool = True,
) -> str:
    lines = [
        "Análise de antena",
        f"Limite de ROE adotado: {format_swr(result.swr_limit)}",
        f"Menor ROE na varredura: {format_swr(result.min_swr)} em "
        f"{format_frequency_hz(result.min_frequency_hz)}",
        f"Impedância no menor ROE: {format_impedance(result.min_impedance, decimals)}",
    ]
    if result.target_frequency_hz is not None and result.target_point is not None:
        lines.append(
            f"Frequência-alvo: {format_frequency_hz(result.target_frequency_hz)}"
        )
        lines.append(
            f"Ponto medido mais próximo: {format_frequency_hz(result.target_point.frequency_hz)}"
            f" (distância {format_frequency_hz(result.target_distance_hz or 0)})"
        )
        lines.append(
            f"ROE no ponto mais próximo: {format_swr(result.target_swr)}"
            if result.target_swr is not None
            else "ROE no ponto mais próximo: não disponível"
        )
        lines.append(
            "Impedância no ponto mais próximo: "
            f"{format_impedance(_impedance(result.target_point, result.z0), decimals)}"
        )
    if result.regions:
        lines.append(
            f"Regiões contínuas com ROE menor ou igual a "
            f"{format_swr(result.swr_limit)}: {len(result.regions)}"
        )
        for index, region in enumerate(result.regions, start=1):
            lines.append(
                f"Região {index}: de {format_frequency_hz(region.start_hz)} a "
                f"{format_frequency_hz(region.end_hz)}; largura "
                f"{format_frequency_hz(region.width_hz)}; menor ROE "
                f"{format_swr(region.min_swr)} em {format_frequency_hz(region.min_frequency_hz)}."
            )
    else:
        lines.append(
            "Nenhuma região contínua atendeu ao limite de ROE adotado na varredura."
        )
    lines.append(
        "Observação: o menor ROE é um mínimo dentro da varredura realizada, não "
        "necessariamente a ressonância física global da antena."
    )
    if include_advanced:
        lines.append("")
        lines.append("Métricas automáticas")
        lines.append(
            "Frequência de ressonância (menor ROE): "
            f"{format_frequency_hz(result.min_frequency_hz)}"
        )
        if (
            result.bandwidth_hz is not None
            and result.band_start_hz is not None
            and result.band_end_hz is not None
        ):
            lines.append(
                "Largura de banda automática (ROE <= "
                f"{format_swr(result.swr_limit)}): de "
                f"{format_frequency_hz(result.band_start_hz)} a "
                f"{format_frequency_hz(result.band_end_hz)}; largura "
                f"{format_frequency_hz(result.bandwidth_hz)}"
            )
            if result.bandwidth_limited_by_sweep:
                lines.append(
                    "Observação: a faixa com ROE abaixo do limite atingiu o limite da "
                    "varredura; a largura real pode ser maior."
                )
        else:
            lines.append(
                "Largura de banda automática: não disponível; a ROE mínima não "
                f"atinge o limite {format_swr(result.swr_limit)}."
            )
        lines.append(
            "Fator Q estimado da ressonância (frequência / largura de banda): "
            f"{format_q(result.q_factor)}"
        )
        if result.zero_reactance_frequency_hz is not None:
            lines.append(
                "Frequência com X = 0 (interpolada): "
                f"{format_frequency_hz(result.zero_reactance_frequency_hz)}"
            )
        else:
            lines.append("Frequência com X = 0: não disponível.")
        if result.s21_peak_frequency_hz is not None:
            lines.append(
                f"S21: pico de ganho {format_db(result.s21_peak_db or 0.0)} em "
                f"{format_frequency_hz(result.s21_peak_frequency_hz)}"
            )
            if result.s21_bandwidth_3db_hz is not None:
                lines.append(
                    "Largura de banda de -3 dB do S21: "
                    f"{format_frequency_hz(result.s21_bandwidth_3db_hz)}"
                    f"; fator Q estimado do S21: {format_q(result.s21_q_factor)}"
                )
            else:
                lines.append(
                    "Largura de banda de -3 dB do S21: não disponível com os pontos medidos."
                )
            if result.s21_bandwidth_limited_by_sweep:
                lines.append(
                    "Observação: a largura de banda de -3 dB do S21 atingiu o limite da "
                    "varredura; o valor real pode ser maior."
                )
            lines.append(
                "Observação: S21, atraso de grupo e largura de banda de -3 dB do S21 "
                "só são válidos com calibração de 2 portas (THRU + ISOLN) na faixa medida."
            )
        else:
            lines.append(
                "S21: não disponível nesta medição. Atraso de grupo, ganho e largura "
                "de banda de -3 dB exigem S21."
            )
            lines.append(
                "Observação: S21, atraso de grupo e largura de banda de -3 dB do S21 "
                "só são válidos com calibração de 2 portas (THRU + ISOLN) na faixa medida."
            )
    return "\n".join(lines)


def format_comparison(result: ComparisonResult, decimals: int = 3) -> str:
    lines = [
        "Comparação de medições",
        f"Menor ROE da primeira medição: {format_swr(result.first.min_swr)} em "
        f"{format_frequency_hz(result.first.min_frequency_hz)}",
        f"Menor ROE da segunda medição: {format_swr(result.second.min_swr)} em "
        f"{format_frequency_hz(result.second.min_frequency_hz)}",
        f"Variação do menor ROE (segunda menos primeira): "
        f"{result.min_swr_delta:+.3f}",
        "Variação da frequência de menor ROE (segunda menos primeira): "
        f"{result.min_frequency_delta_hz / 1e6:+.6f} MHz",
    ]
    if result.target_swr_delta is not None:
        lines.append(
            f"Variação do ROE na frequência-alvo: {result.target_swr_delta:+.3f}"
        )
    bandwidth_delta = result.bandwidth_delta_hz
    bandwidth_delta_text = (
        "+" if bandwidth_delta >= 0 else "-"
    ) + format_frequency_hz(abs(bandwidth_delta))
    lines.append(
        "Largura de banda na região do menor ROE: "
        f"primeira {format_frequency_hz(result.first_bandwidth_hz)}; "
        f"segunda {format_frequency_hz(result.second_bandwidth_hz)}; "
        f"variação {bandwidth_delta_text}."
    )
    lines.append(
        "As diferenças dependem de calibração, cabos, conectores, montagem e ambiente."
    )
    return "\n".join(lines)


def _impedance(point: SweepPoint, z0: float) -> complex | None:
    from ..domain.calculations import impedance_from_gamma

    return impedance_from_gamma(point.s11, z0)
