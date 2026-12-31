from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from .result_fields import DEFAULT_RESULT_FIELDS

SCHEMA_VERSION = 1
FONT_COLOR_KEYS = ("auto", "black", "white", "yellow", "cyan")


@dataclass(frozen=True)
class SweepPoint:
    frequency_hz: int
    s11: complex
    s21: complex | None = None

    @property
    def s11_magnitude(self) -> float:
        return abs(self.s11)


@dataclass(frozen=True)
class SweepConfig:
    start_hz: int
    stop_hz: int
    points: int

    def __post_init__(self) -> None:
        if self.points < 2:
            raise ValueError("A quantidade de pontos deve ser pelo menos 2.")
        if self.start_hz <= 0 or self.stop_hz <= 0:
            raise ValueError("As frequências devem ser positivas.")
        if self.start_hz >= self.stop_hz:
            raise ValueError("A frequência inicial deve ser menor que a final.")

    @property
    def center_hz(self) -> int:
        return (self.start_hz + self.stop_hz) // 2

    @property
    def span_hz(self) -> int:
        return self.stop_hz - self.start_hz

    @property
    def step_hz(self) -> float:
        return self.span_hz / (self.points - 1)

    @classmethod
    def from_center_span(cls, center_hz: int, span_hz: int, points: int) -> "SweepConfig":
        if span_hz <= 0:
            raise ValueError("O span deve ser maior que zero.")
        if center_hz - span_hz // 2 <= 0:
            raise ValueError("O centro e o span resultam em frequência inválida.")
        return cls(
            start_hz=center_hz - span_hz // 2,
            stop_hz=center_hz + span_hz // 2,
            points=points,
        )


@dataclass(frozen=True)
class DeviceInfo:
    model: str = "desconhecido"
    firmware: str = "desconhecido"
    serial: str = ""
    info_text: str = ""
    help_text: str = ""
    identified: bool = False


@dataclass(frozen=True)
class BatteryStatus:
    voltage_mv: int | None = None
    raw: str = ""
    supported: bool = False


@dataclass(frozen=True)
class SdFile:
    name: str
    size_bytes: int


@dataclass(frozen=True)
class CalibrationSlotRecord:
    slot: int
    name: str
    start_hz: int
    stop_hz: int
    points: int
    saved_at: str


@dataclass(frozen=True)
class DeviceCapabilities:
    min_frequency_hz: int | None = None
    max_frequency_hz: int | None = None
    min_points: int = 2
    max_points: int | None = None
    supports_scan: bool = False
    supports_sweep_points: bool = True
    supports_s21: bool = False
    supports_cal_status: bool = False
    supports_sd_card: bool = False
    validated: bool = False
    notes: tuple[str, ...] = ()


@dataclass
class Measurement:
    config: SweepConfig
    points: list[SweepPoint]
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    device: DeviceInfo = field(default_factory=DeviceInfo)
    z0: float = 50.0
    notes: str = ""
    markers: list["Marker"] = field(default_factory=list)
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self.points = sorted(self.points, key=lambda p: p.frequency_hz)

    @property
    def frequencies(self) -> list[int]:
        return [p.frequency_hz for p in self.points]


@dataclass
class Marker:
    id: int
    name: str
    frequency_hz: int
    estimated: bool = False
    note: str = ""


@dataclass
class AppSettings:
    decimal_places: int = 3
    z0: float = 50.0
    font_size: int = 10
    announce_level: str = "normal"
    last_directory: str = ""
    font_color: str = "auto"
    auto_contrast: bool = True
    show_analysis_graph: bool = False
    send_diagnostics: bool = True
    displayed_result_fields: tuple[str, ...] = DEFAULT_RESULT_FIELDS
