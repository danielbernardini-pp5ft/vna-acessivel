from __future__ import annotations

import math
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

from ..devices.base import DeviceError
from ..domain.formatting import format_swr
from ..domain.models import CalibrationSlotRecord, SweepConfig


class CalibrationAssistantType(str, Enum):
    OSL = "OSL (1 porta)"
    FULL_2PORT = "OSL + THRU + ISOLN (2 portas)"

    @property
    def label(self) -> str:
        return self.value


class CalibrationStepKind(str, Enum):
    PREPARE = "PREPARE"
    OPEN = "OPEN"
    SHORT = "SHORT"
    LOAD = "LOAD"
    THRU = "THRU"
    ISOLN = "ISOLN"
    DONE = "DONE"
    VERIFY = "VERIFY"
    SAVE = "SAVE"

    @property
    def label(self) -> str:
        return {
            "PREPARE": "Preparar",
            "OPEN": "OPEN",
            "SHORT": "SHORT",
            "LOAD": "LOAD",
            "THRU": "THRU",
            "ISOLN": "ISOLN",
            "DONE": "Finalizar",
            "VERIFY": "Conferir",
            "SAVE": "Salvar",
        }[self.value]


@dataclass(frozen=True)
class CalibrationAssistantStep:
    kind: CalibrationStepKind
    title: str
    instruction: str
    action_label: str


MAX_LOAD_SWR = 1.5

_KNOWN_FLAGS = {
    "load",
    "open",
    "short",
    "thru",
    "isoln",
    "es",
    "er",
    "et",
    "caled",
}

_OSL_STEPS = (
    CalibrationStepKind.PREPARE,
    CalibrationStepKind.OPEN,
    CalibrationStepKind.SHORT,
    CalibrationStepKind.LOAD,
    CalibrationStepKind.DONE,
    CalibrationStepKind.VERIFY,
    CalibrationStepKind.SAVE,
)

_FULL_2PORT_STEPS = (
    CalibrationStepKind.PREPARE,
    CalibrationStepKind.OPEN,
    CalibrationStepKind.SHORT,
    CalibrationStepKind.LOAD,
    CalibrationStepKind.THRU,
    CalibrationStepKind.ISOLN,
    CalibrationStepKind.DONE,
    CalibrationStepKind.VERIFY,
    CalibrationStepKind.SAVE,
)


def steps(cal_type: CalibrationAssistantType) -> tuple[CalibrationStepKind, ...]:
    if cal_type == CalibrationAssistantType.FULL_2PORT:
        return _FULL_2PORT_STEPS
    return _OSL_STEPS


def parse_flags(raw: str) -> set[str]:
    cleaned = raw.lower().replace("'", "").replace("\u2019", "")
    return {
        token
        for token in re.split(r"\s+", cleaned)
        if token in _KNOWN_FLAGS
    }


def required_flags(
    step: CalibrationStepKind, cal_type: CalibrationAssistantType
) -> set[str]:
    if step == CalibrationStepKind.PREPARE:
        return set()
    if step == CalibrationStepKind.OPEN:
        return {"open"}
    if step == CalibrationStepKind.SHORT:
        return {"open", "short"}
    if step == CalibrationStepKind.LOAD:
        return {"open", "short", "load"}
    if step == CalibrationStepKind.THRU:
        return {"open", "short", "load", "thru"}
    if step == CalibrationStepKind.ISOLN:
        return {"open", "short", "load", "thru", "isoln"}
    if step == CalibrationStepKind.DONE:
        if cal_type == CalibrationAssistantType.FULL_2PORT:
            return {"load", "es", "er", "et", "caled"}
        return {"load", "es", "er", "caled"}
    return set()


def flag_name(flag: str) -> str:
    return {
        "load": "LOAD",
        "open": "OPEN",
        "short": "SHORT",
        "thru": "THRU",
        "isoln": "ISOLN",
        "es": "Es",
        "er": "Er",
        "et": "Et",
        "caled": "calibração ativa",
    }.get(flag, flag)


def validate_status(
    step: CalibrationStepKind,
    cal_type: CalibrationAssistantType,
    raw: str,
) -> str | None:
    trimmed = raw.strip()
    lower = trimmed.lower()
    if (
        "not recognised" in lower
        or "not recognized" in lower
        or "unknown command" in lower
        or "error" in lower
        or lower.startswith("usage")
    ):
        return (
            "O equipamento não aceitou a consulta do estado da calibração. "
            f"Resposta: {trimmed}"
        )
    flags = parse_flags(trimmed)
    if step == CalibrationStepKind.PREPARE:
        if not flags:
            return None
        return (
            "A calibração anterior ainda está ativa no equipamento. "
            "Não foi possível iniciar uma calibração nova."
        )
    required = required_flags(step, cal_type)
    if not required:
        return None
    missing = required - flags
    if not missing:
        return None
    names = ", ".join(flag_name(flag) for flag in sorted(missing))
    response = "vazia" if not trimmed else trimmed
    return (
        f"O equipamento não confirmou o passo {step.label}. "
        f"Estado incompleto: falta {names}. "
        f"Resposta do equipamento: {response}"
    )


def format_mhz_value(hz: int) -> str:
    if hz % 1_000_000 == 0:
        return str(hz // 1_000_000)
    return f"{hz / 1_000_000:.6f}".rstrip("0").rstrip(".")


def default_name(cal_type: CalibrationAssistantType, config: SweepConfig) -> str:
    prefix = (
        "OSL"
        if cal_type == CalibrationAssistantType.OSL
        else "OSL+THRU+ISOLN"
    )
    return (
        f"{prefix} {format_mhz_value(config.start_hz)}\u2013"
        f"{format_mhz_value(config.stop_hz)} MHz"
    )


def describe(
    kind: CalibrationStepKind,
    cal_type: CalibrationAssistantType,
    config: SweepConfig,
    slot: int | None,
    name: str,
) -> CalibrationAssistantStep:
    start = format_mhz_value(config.start_hz)
    stop = format_mhz_value(config.stop_hz)
    if kind == CalibrationStepKind.PREPARE:
        return CalibrationAssistantStep(
            kind=kind,
            title="Preparar faixa e redefinir",
            instruction=(
                "Confira a configuração antes de começar.\n"
                f"Tipo: {cal_type.label}.\n"
                f"Faixa: {start} MHz a {stop} MHz, com {config.points} pontos.\n"
                f"Nome da calibração: {name}.\n"
                "Atenção: ao continuar, o app vai aplicar esta faixa e apagar a "
                "calibração atual do NanoVNA. Isso é necessário para começar uma "
                "calibração nova.\n"
                "Deixe o NanoVNA conectado e os padrões de calibração separados. "
                "O slot de memória será escolhido somente na última etapa.\n"
                "Pressione Aplicar faixa e redefinir quando estiver pronto."
            ),
            action_label="Aplicar faixa e redefinir",
        )
    if kind == CalibrationStepKind.OPEN:
        return CalibrationAssistantStep(
            kind=kind,
            title="Coletar OPEN",
            instruction=(
                "Passo OPEN: use a Porta 1 do NanoVNA (a porta de reflexão).\n"
                "Retire qualquer cabo ou carga da Porta 1.\n"
                "Rosqueie o padrão OPEN na Porta 1 até firmar, sem forçar. "
                "O OPEN é o conector sem o pino central.\n"
                "Confira se o padrão está bem rosqueado e pressione Coletar OPEN."
            ),
            action_label="Coletar OPEN",
        )
    if kind == CalibrationStepKind.SHORT:
        return CalibrationAssistantStep(
            kind=kind,
            title="Coletar SHORT",
            instruction=(
                "Passo SHORT: continue na Porta 1 do NanoVNA.\n"
                "Retire o padrão OPEN e rosqueie o padrão SHORT na Porta 1 até "
                "firmar, sem forçar. O SHORT é o conector com o pino central "
                "ligado à malha.\n"
                "Não use cabo extra nem adaptador: conecte o padrão direto na "
                "Porta 1, do mesmo jeito que o OPEN.\n"
                "Confira a conexão e pressione Coletar SHORT."
            ),
            action_label="Coletar SHORT",
        )
    if kind == CalibrationStepKind.LOAD:
        return CalibrationAssistantStep(
            kind=kind,
            title="Coletar LOAD",
            instruction=(
                "Passo LOAD: continue na Porta 1 do NanoVNA.\n"
                "Retire o padrão SHORT e rosqueie a carga LOAD de 50 Ω na Porta 1 "
                "até firmar, sem forçar.\n"
                "Use a carga de 50 Ω que acompanha o kit de calibração. Ela deve "
                "ficar conectada direto na Porta 1, sem cabo extra.\n"
                "Confira a conexão e pressione Coletar LOAD."
            ),
            action_label="Coletar LOAD",
        )
    if kind == CalibrationStepKind.THRU:
        return CalibrationAssistantStep(
            kind=kind,
            title="Coletar THRU",
            instruction=(
                "Passo THRU: use as duas portas do NanoVNA.\n"
                "Retire a carga LOAD da Porta 1.\n"
                "Conecte um cabo coaxial curto entre a Porta 1 e a Porta 2. "
                "Rosqueie as duas pontas até firmar, sem forçar.\n"
                "Use o mesmo cabo que será usado nas medições, se possível.\n"
                "Confira as duas conexões e pressione Coletar THRU."
            ),
            action_label="Coletar THRU",
        )
    if kind == CalibrationStepKind.ISOLN:
        return CalibrationAssistantStep(
            kind=kind,
            title="Coletar ISOLN",
            instruction=(
                "Passo ISOLN (isolamento entre as portas):\n"
                "Na Porta 1: deixe a porta aberta, sem cabo e sem carga.\n"
                "Na Porta 2: conecte a carga LOAD de 50 Ω até firmar, sem "
                "forçar.\n"
                "Mantenha os cabos e as mãos longe dos conectores durante a "
                "coleta.\n"
                "Confira as duas portas e pressione Coletar ISOLN."
            ),
            action_label="Coletar ISOLN",
        )
    if kind == CalibrationStepKind.DONE:
        return CalibrationAssistantStep(
            kind=kind,
            title="Finalizar calibração",
            instruction=(
                "Confira se todos os padrões foram coletados: OPEN, SHORT e LOAD "
                "na Porta 1"
                + (
                    ", além de THRU e ISOLN entre as Portas 1 e 2"
                    if cal_type == CalibrationAssistantType.FULL_2PORT
                    else ""
                )
                + ".\n"
                "Ao pressionar Finalizar calibração, o NanoVNA calcula os fatores "
                "de correção e ativa a calibração."
            ),
            action_label="Finalizar calibração",
        )
    if kind == CalibrationStepKind.VERIFY:
        limit = format_swr(MAX_LOAD_SWR)
        return CalibrationAssistantStep(
            kind=kind,
            title="Conferir com LOAD",
            instruction=(
                "Passo de conferência: use a Porta 1 do NanoVNA.\n"
                "Retire qualquer outro padrão e conecte a carga LOAD de 50 Ω na "
                "Porta 1 até firmar, sem forçar.\n"
                "O app vai fazer uma varredura de conferência na faixa calibrada. "
                f"A ROE máxima deve ficar até {limit}.\n"
                "Pressione Verificar calibração."
            ),
            action_label="Verificar calibração",
        )
    if slot is None:
        return CalibrationAssistantStep(
            kind=kind,
            title="Salvar calibração no NanoVNA",
            instruction=(
                "A etapa de conferência foi concluída.\n"
                f"A calibração será salva na memória do NanoVNA com o nome "
                f"\"{name}\".\n"
                "Escolha abaixo o slot de 0 a 4 onde ela será salva.\n"
                "Ao salvar, ela substitui a calibração que estiver nesse slot.\n"
                "Escolha o slot e pressione Salvar no NanoVNA."
            ),
            action_label="Salvar no NanoVNA",
        )
    return CalibrationAssistantStep(
        kind=kind,
        title=f"Salvar no slot {slot}",
        instruction=(
            "A etapa de conferência foi concluída.\n"
            f"A calibração será salva no slot {slot} com o nome \"{name}\".\n"
            "Ao salvar, ela substitui o que houver nesse slot.\n"
            f"Pressione Salvar no slot {slot}."
        ),
        action_label=f"Salvar no slot {slot}",
    )


class CalibrationWizard:
    """Orquestra o assistente de calibração fora da interface gráfica."""

    def __init__(self, controller) -> None:
        self.controller = controller
        self.cal_type: CalibrationAssistantType | None = None
        self.config: SweepConfig | None = None
        self.slot: int | None = None
        self.name = ""
        self.steps: tuple[CalibrationStepKind, ...] = ()
        self.step_index = 0
        self.finished = False
        self.started = False
        self.status_message = ""

    def start(
        self,
        cal_type: CalibrationAssistantType,
        config: SweepConfig,
        slot: int | None = None,
        name: str = "",
        cancel: threading.Event | None = None,
    ) -> None:
        if slot is not None and not 0 <= slot <= 4:
            raise ValueError("O slot de calibração deve estar entre 0 e 4.")
        self.cal_type = cal_type
        self.config = config
        self.slot = slot
        self.name = name or default_name(cal_type, config)
        self.steps = steps(cal_type)
        self.step_index = 0
        self.finished = False
        self.started = True
        self.status_message = ""

    def set_slot(self, slot: int) -> None:
        if not 0 <= slot <= 4:
            raise ValueError("O slot de calibração deve estar entre 0 e 4.")
        self.slot = slot

    @property
    def current_step(self) -> CalibrationStepKind | None:
        if not self.started or self.finished or not self.steps:
            return None
        return self.steps[self.step_index]

    def describe_current(self) -> CalibrationAssistantStep:
        assert self.cal_type is not None and self.config is not None
        kind = self.current_step or CalibrationStepKind.SAVE
        return describe(kind, self.cal_type, self.config, self.slot, self.name)

    def complete_step(self, message: str) -> None:
        self.status_message = message
        if self.step_index >= len(self.steps) - 1:
            self.finished = True
        else:
            self.step_index += 1

    def prepare(self) -> str:
        assert self.cal_type is not None and self.config is not None
        controller = self.controller
        config = self.config
        controller.apply_sweep_config(
            config.start_hz, config.stop_hz, config.points
        )
        readback = controller.read_current_sweep_config()
        if readback is None:
            raise DeviceError(
                "Não foi possível confirmar a faixa aplicada no equipamento."
            )
        if (
            readback.start_hz != config.start_hz
            or readback.stop_hz != config.stop_hz
            or readback.points != config.points
        ):
            raise DeviceError(
                "A faixa aplicada não confere com a solicitada. Solicitada: "
                f"{format_mhz_value(config.start_hz)} a "
                f"{format_mhz_value(config.stop_hz)} MHz, {config.points} pontos. "
                "Equipamento: "
                f"{format_mhz_value(readback.start_hz)} a "
                f"{format_mhz_value(readback.stop_hz)} MHz, "
                f"{readback.points} pontos."
            )
        controller.cal_reset()
        status = controller.read_cal_status()
        error = validate_status(
            CalibrationStepKind.PREPARE, self.cal_type, status
        )
        if error:
            raise DeviceError(error)
        return (
            f"Faixa aplicada com {config.points} pontos e calibração anterior apagada."
        )

    def collect(self, step: CalibrationStepKind) -> str:
        assert self.cal_type is not None
        methods = {
            CalibrationStepKind.OPEN: "cal_open",
            CalibrationStepKind.SHORT: "cal_short",
            CalibrationStepKind.LOAD: "cal_load",
            CalibrationStepKind.THRU: "cal_thru",
            CalibrationStepKind.ISOLN: "cal_isolation",
        }
        method_name = methods.get(step)
        if method_name is None:
            raise DeviceError(f"Passo de coleta inválido: {step.label}.")
        response = getattr(self.controller, method_name)()
        status = self.controller.read_cal_status()
        error = validate_status(step, self.cal_type, status)
        if error:
            raise DeviceError(error)
        tail = f" Resposta: {response.strip()}" if response.strip() else ""
        return f"{step.label} coletado e confirmado no NanoVNA.{tail}"

    def done(self) -> str:
        assert self.cal_type is not None
        response = self.controller.cal_done()
        status = self.controller.read_cal_status()
        error = validate_status(
            CalibrationStepKind.DONE, self.cal_type, status
        )
        if error:
            raise DeviceError(error)
        self.controller.cal_on()
        status_after_on = self.controller.read_cal_status()
        error_after_on = validate_status(
            CalibrationStepKind.DONE, self.cal_type, status_after_on
        )
        if error_after_on:
            raise DeviceError(error_after_on)
        tail = f" Resposta: {response.strip()}" if response.strip() else ""
        return f"Calibração finalizada e ativada no NanoVNA.{tail}"

    def verify(self) -> str:
        assert self.config is not None
        if self.controller.connected_port == "SIMULADOR":
            return (
                "Modo simulado: a conferência física com LOAD não foi realizada. "
                "Isto não é validação de hardware real."
            )
        worst = self.controller.verify_calibration_with_load(self.config)
        if worst is None:
            raise DeviceError(
                "A varredura de conferência não retornou pontos."
            )
        swr_text = format_swr(worst.swr)
        limit_text = format_swr(MAX_LOAD_SWR)
        freq_text = format_mhz_value(worst.frequency_hz)
        if not math.isfinite(worst.swr) or worst.swr > MAX_LOAD_SWR:
            raise DeviceError(
                f"Conferência reprovada: ROE máxima {swr_text} em "
                f"{freq_text} MHz. O limite é {limit_text}. Verifique a carga "
                "LOAD de 50 Ω na Porta 1 e pressione Verificar calibração novamente."
            )
        return (
            f"Conferência aprovada: ROE máxima {swr_text} em {freq_text} MHz "
            f"(limite {limit_text})."
        )

    def save(self) -> str:
        assert self.cal_type is not None and self.config is not None
        if self.slot is None:
            raise DeviceError(
                "Escolha o slot de memória de 0 a 4 antes de salvar a calibração."
            )
        response = self.controller.save_calibration(self.slot)
        record = CalibrationSlotRecord(
            slot=self.slot,
            name=self.name,
            start_hz=self.config.start_hz,
            stop_hz=self.config.stop_hz,
            points=self.config.points,
            saved_at=datetime.now(timezone.utc).isoformat(),
        )
        self.controller.save_calibration_slot(record)
        tail = f" Resposta: {response.strip()}" if response.strip() else ""
        return (
            f"Calibração salva no slot {self.slot} com o nome "
            f"\"{self.name}\".{tail}"
        )
