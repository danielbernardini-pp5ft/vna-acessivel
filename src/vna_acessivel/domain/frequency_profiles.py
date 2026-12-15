from __future__ import annotations

from dataclasses import dataclass

CHANNEL_FIRST = 141
CHANNEL_LAST = 300
CHANNEL_STEP_HZ = 200_000
CHANNEL_BASE_HZ = 76_100_000


@dataclass(frozen=True)
class FrequencyBand:
    name: str
    start_hz: int
    stop_hz: int
    description: str


@dataclass(frozen=True)
class SweepProfile:
    name: str
    start_hz: int
    stop_hz: int
    description: str


@dataclass(frozen=True)
class FMChannel:
    number: int
    frequency_hz: int
    category: str


@dataclass(frozen=True)
class ReferenceFrequency:
    band: str
    frequency_hz: int
    description: str


FM_EXTENDED = FrequencyBand(
    "FM estendida", 76_000_000, 87_400_000, "Subfaixa estendida de radiodifusão FM."
)
FM_RADCOM = FrequencyBand(
    "Radiodifusão Comunitária",
    87_400_000,
    88_000_000,
    "Subfaixa destinada à Radiodifusão Comunitária.",
)
FM_CONVENTIONAL = FrequencyBand(
    "FM convencional", 88_000_000, 108_000_000, "Faixa convencional de FM."
)
FM_FULL = FrequencyBand(
    "FM completa", 76_000_000, 108_000_000, "Faixa completa de 76 a 108 MHz."
)
FM_BANDS = (FM_EXTENDED, FM_RADCOM, FM_CONVENTIONAL, FM_FULL)

CATEGORY_EXTENDED = "FM estendida"
CATEGORY_RADCOM = "RadCom"
CATEGORY_CONVENTIONAL = "FM convencional"

RESERVED_RADCOM_CHANNELS = frozenset({198, 199, 200})


def fm_channel_frequency_hz(number: int) -> int:
    if number < CHANNEL_FIRST or number > CHANNEL_LAST:
        raise ValueError(
            f"O canal deve estar entre {CHANNEL_FIRST} e {CHANNEL_LAST}."
        )
    return CHANNEL_BASE_HZ + CHANNEL_STEP_HZ * (number - CHANNEL_FIRST)


def fm_channel_category(number: int) -> str:
    if number in RESERVED_RADCOM_CHANNELS:
        return CATEGORY_RADCOM
    if number < CHANNEL_FIRST or number > CHANNEL_LAST:
        raise ValueError("Número de canal FM fora da faixa de 141 a 300.")
    if fm_channel_frequency_hz(number) < FM_RADCOM.start_hz:
        return CATEGORY_EXTENDED
    return CATEGORY_CONVENTIONAL


def fm_channels() -> list[FMChannel]:
    return [
        FMChannel(number, fm_channel_frequency_hz(number), fm_channel_category(number))
        for number in range(CHANNEL_FIRST, CHANNEL_LAST + 1)
    ]


def channel_for_frequency(frequency_hz: int) -> int | None:
    offset = frequency_hz - CHANNEL_BASE_HZ
    if offset < 0 or offset % CHANNEL_STEP_HZ != 0:
        return None
    number = CHANNEL_FIRST + offset // CHANNEL_STEP_HZ
    if CHANNEL_FIRST <= number <= CHANNEL_LAST:
        return number
    return None


HAM_REFERENCES = (
    ReferenceFrequency("160 metros", 1_900_000, "Referência de conveniência."),
    ReferenceFrequency("80 metros", 3_750_000, "Referência de conveniência."),
    ReferenceFrequency("40 metros", 7_100_000, "Referência de conveniência."),
    ReferenceFrequency("30 metros", 10_125_000, "Referência de conveniência."),
    ReferenceFrequency("20 metros", 14_200_000, "Referência de conveniência."),
    ReferenceFrequency("17 metros", 18_100_000, "Referência de conveniência."),
    ReferenceFrequency("15 metros", 21_200_000, "Referência de conveniência."),
    ReferenceFrequency("12 metros", 24_950_000, "Referência de conveniência."),
    ReferenceFrequency("10 metros", 28_500_000, "Referência de conveniência."),
    ReferenceFrequency("6 metros", 50_000_000, "Referência de conveniência."),
    ReferenceFrequency("2 metros", 146_000_000, "Referência de conveniência."),
    ReferenceFrequency("70 centímetros", 435_000_000, "Referência de conveniência."),
)


def fm_profiles() -> list[SweepProfile]:
    return [
        SweepProfile(band.name, band.start_hz, band.stop_hz, band.description)
        for band in FM_BANDS
    ]


def ham_profiles() -> list[SweepProfile]:
    return [
        SweepProfile(
            f"{reference.band} (referência)",
            reference.frequency_hz - 500_000,
            reference.frequency_hz + 500_000,
            "Faixa de conveniência de 1 MHz ao redor da referência.",
        )
        for reference in HAM_REFERENCES
    ]


def all_profiles() -> list[SweepProfile]:
    return fm_profiles() + ham_profiles()
