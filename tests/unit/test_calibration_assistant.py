import pytest

from vna_acessivel.application.calibration_assistant import (
    MAX_LOAD_SWR,
    CalibrationAssistantType,
    CalibrationStepKind,
    CalibrationWizard,
    default_name,
    describe,
    format_mhz_value,
    parse_flags,
    required_flags,
    steps,
    validate_status,
)
from vna_acessivel.application.controller import AppController
from vna_acessivel.devices.base import DeviceError
from vna_acessivel.devices.nanovna_h4 import NanoVNAH4
from vna_acessivel.devices.transports import FakeTransport
from vna_acessivel.domain.models import CalibrationSlotRecord, SweepConfig
from vna_acessivel.persistence.storage import (
    load_calibration_slots,
    save_calibration_slot_record,
)


def test_steps_osl_has_seven_steps_and_2port_has_nine():
    osl = steps(CalibrationAssistantType.OSL)
    assert osl == (
        CalibrationStepKind.PREPARE,
        CalibrationStepKind.OPEN,
        CalibrationStepKind.SHORT,
        CalibrationStepKind.LOAD,
        CalibrationStepKind.DONE,
        CalibrationStepKind.VERIFY,
        CalibrationStepKind.SAVE,
    )
    full = steps(CalibrationAssistantType.FULL_2PORT)
    assert len(full) == 9
    assert full == (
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


def test_parse_flags_normalizes_apostrophes_and_unknown_tokens():
    assert parse_flags("C0 load Es Er Et cal'ed") == {
        "load",
        "es",
        "er",
        "et",
        "caled",
    }
    assert parse_flags("open short other cal\u2019ed") == {
        "open",
        "short",
        "caled",
    }


def test_required_flags_per_step_and_type():
    osl = CalibrationAssistantType.OSL
    full = CalibrationAssistantType.FULL_2PORT
    assert required_flags(CalibrationStepKind.PREPARE, osl) == set()
    assert required_flags(CalibrationStepKind.OPEN, osl) == {"open"}
    assert required_flags(CalibrationStepKind.SHORT, osl) == {"open", "short"}
    assert required_flags(CalibrationStepKind.LOAD, osl) == {
        "open",
        "short",
        "load",
    }
    assert required_flags(CalibrationStepKind.THRU, full) == {
        "open",
        "short",
        "load",
        "thru",
    }
    assert required_flags(CalibrationStepKind.ISOLN, full) == {
        "open",
        "short",
        "load",
        "thru",
        "isoln",
    }
    assert required_flags(CalibrationStepKind.DONE, osl) == {
        "load",
        "es",
        "er",
        "caled",
    }
    assert required_flags(CalibrationStepKind.DONE, full) == {
        "load",
        "es",
        "er",
        "et",
        "caled",
    }


def test_validate_status_accepts_expected_flags():
    osl = CalibrationAssistantType.OSL
    full = CalibrationAssistantType.FULL_2PORT
    assert validate_status(CalibrationStepKind.PREPARE, osl, "") is None
    assert validate_status(CalibrationStepKind.OPEN, osl, "open") is None
    assert validate_status(CalibrationStepKind.SHORT, osl, "open short") is None
    assert (
        validate_status(CalibrationStepKind.LOAD, osl, "open short load") is None
    )
    assert (
        validate_status(
            CalibrationStepKind.THRU, full, "open short load thru"
        )
        is None
    )
    assert (
        validate_status(
            CalibrationStepKind.ISOLN,
            full,
            "open short load thru isoln",
        )
        is None
    )
    assert (
        validate_status(
            CalibrationStepKind.DONE, osl, "C0 load Es Er cal'ed"
        )
        is None
    )
    assert (
        validate_status(
            CalibrationStepKind.DONE, full, "C0 load Es Er Et cal'ed"
        )
        is None
    )


def test_validate_status_reports_missing_flags_and_device_response():
    osl = CalibrationAssistantType.OSL
    full = CalibrationAssistantType.FULL_2PORT
    message = validate_status(CalibrationStepKind.SHORT, osl, "open")
    assert message is not None
    assert "SHORT" in message
    assert "Estado incompleto" in message
    assert "Resposta do equipamento: open" in message
    message = validate_status(
        CalibrationStepKind.DONE, full, "load Es Er cal'ed"
    )
    assert message is not None
    assert "Et" in message
    message = validate_status(
        CalibrationStepKind.DONE, osl, "load Es Er"
    )
    assert message is not None
    assert "calibração ativa" in message
    message = validate_status(
        CalibrationStepKind.PREPARE, osl, "load es er et cal'ed"
    )
    assert message is not None
    assert "anterior ainda está ativa" in message


def test_validate_status_rejects_command_error_response():
    message = validate_status(
        CalibrationStepKind.OPEN,
        CalibrationAssistantType.OSL,
        "Command not recognised.",
    )
    assert message is not None
    assert "Resposta: Command not recognised." in message


def test_describe_uses_porta_1_and_porta_2_not_ch0_ch1():
    config = SweepConfig(76_000_000, 108_000_000, 401)
    for cal_type in CalibrationAssistantType:
        for step in steps(cal_type):
            description = describe(step, cal_type, config, 2, "Teste")
            text = description.instruction + description.title + description.action_label
            assert "CH0" not in text
            assert "CH1" not in text
    open_text = describe(
        CalibrationStepKind.OPEN,
        CalibrationAssistantType.OSL,
        config,
        0,
        "Teste",
    ).instruction
    thru_text = describe(
        CalibrationStepKind.THRU,
        CalibrationAssistantType.FULL_2PORT,
        config,
        0,
        "Teste",
    ).instruction
    isoln_text = describe(
        CalibrationStepKind.ISOLN,
        CalibrationAssistantType.FULL_2PORT,
        config,
        0,
        "Teste",
    ).instruction
    assert "Porta 1" in open_text
    assert "Porta 1" in thru_text and "Porta 2" in thru_text
    assert "Porta 2" in isoln_text
    assert MAX_LOAD_SWR == 1.5


def test_default_name_and_mhz_formatting():
    config = SweepConfig(76_000_000, 108_000_000, 401)
    assert default_name(CalibrationAssistantType.OSL, config) == "OSL 76–108 MHz"
    full = default_name(CalibrationAssistantType.FULL_2PORT, config)
    assert full == "OSL+THRU+ISOLN 76–108 MHz"
    assert format_mhz_value(100_500_000) == "100.5"
    assert format_mhz_value(100_000_000) == "100"


def test_describe_prepare_hides_slot_and_save_prompts_for_slot():
    config = SweepConfig(76_000_000, 108_000_000, 401)
    prepare = describe(
        CalibrationStepKind.PREPARE,
        CalibrationAssistantType.OSL,
        config,
        None,
        "Teste",
    )
    assert "Slot de destino" not in prepare.instruction
    assert "somente na última etapa" in prepare.instruction
    save = describe(
        CalibrationStepKind.SAVE,
        CalibrationAssistantType.OSL,
        config,
        None,
        "Teste",
    )
    assert "Escolha abaixo o slot de 0 a 4" in save.instruction
    assert save.action_label == "Salvar no NanoVNA"
    save_with_slot = describe(
        CalibrationStepKind.SAVE,
        CalibrationAssistantType.OSL,
        config,
        2,
        "Teste",
    )
    assert "slot 2" in save_with_slot.instruction
    assert save_with_slot.action_label == "Salvar no slot 2"


def test_wizard_slot_is_requested_only_before_save(monkeypatch, tmp_path):
    controller = connected_controller(monkeypatch, tmp_path)
    wizard = CalibrationWizard(controller)
    config = SweepConfig(3_000_000, 30_000_000, 21)
    with pytest.raises(ValueError):
        wizard.start(CalibrationAssistantType.OSL, config, slot=5, name="Inválido")
    wizard.start(CalibrationAssistantType.OSL, config, name="Sem slot")
    assert wizard.slot is None
    wizard.complete_step(wizard.prepare())
    for step in (
        CalibrationStepKind.OPEN,
        CalibrationStepKind.SHORT,
        CalibrationStepKind.LOAD,
    ):
        wizard.complete_step(wizard.collect(step))
    wizard.complete_step(wizard.done())
    wizard.complete_step(wizard.verify())
    assert wizard.current_step == CalibrationStepKind.SAVE
    description = wizard.describe_current()
    assert "Escolha abaixo o slot de 0 a 4" in description.instruction
    with pytest.raises(DeviceError) as info:
        wizard.save()
    assert "slot de memória" in str(info.value)
    assert load_calibration_slots() == []
    with pytest.raises(ValueError):
        wizard.set_slot(6)
    wizard.set_slot(4)
    message = wizard.save()
    assert "slot 4" in message
    records = load_calibration_slots()
    assert len(records) == 1
    assert records[0].slot == 4
    assert records[0].name == "Sem slot"


def connected_controller(monkeypatch, tmp_path, port="SIMULADOR", **transport_kwargs):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    transport = FakeTransport(**transport_kwargs)
    controller = AppController()
    driver = NanoVNAH4(transport)
    info = driver.connect()
    controller.device = driver
    controller.transport = transport
    controller.device_info = info
    controller.capabilities = driver.capabilities
    controller.connected_port = port
    return controller


def test_wizard_full_2port_simulated_flow_saves_record(monkeypatch, tmp_path):
    controller = connected_controller(monkeypatch, tmp_path)
    wizard = CalibrationWizard(controller)
    config = SweepConfig(3_000_000, 30_000_000, 21)
    wizard.start(
        CalibrationAssistantType.FULL_2PORT, config, slot=2, name="FM 2 portas"
    )
    assert len(wizard.steps) == 9
    message = wizard.prepare()
    assert "calibração anterior apagada" in message
    assert controller.read_cal_status() == ""
    wizard.complete_step(message)
    for step in (
        CalibrationStepKind.OPEN,
        CalibrationStepKind.SHORT,
        CalibrationStepKind.LOAD,
        CalibrationStepKind.THRU,
        CalibrationStepKind.ISOLN,
    ):
        assert wizard.current_step == step
        message = wizard.collect(step)
        assert step.label in message
        wizard.complete_step(message)
    assert wizard.current_step == CalibrationStepKind.DONE
    message = wizard.done()
    assert "finalizada e ativada" in message
    status = controller.read_cal_status()
    for flag in ("load", "Es", "Er", "Et", "cal'ed"):
        assert flag in status
    assert "cal on" in controller.transport.calls
    wizard.complete_step(message)
    assert wizard.current_step == CalibrationStepKind.VERIFY
    message = wizard.verify()
    assert "Modo simulado" in message
    assert "conferência física" in message
    assert "não foi realizada" in message
    wizard.complete_step(message)
    assert wizard.current_step == CalibrationStepKind.SAVE
    message = wizard.save()
    assert "slot 2" in message
    assert "FM 2 portas" in message
    wizard.complete_step(message)
    assert wizard.finished
    records = load_calibration_slots()
    assert len(records) == 1
    record = records[0]
    assert record.slot == 2
    assert record.name == "FM 2 portas"
    assert record.start_hz == 3_000_000
    assert record.stop_hz == 30_000_000
    assert record.points == 21
    assert record.saved_at


def test_wizard_osl_flow_and_slot_replacement(monkeypatch, tmp_path):
    controller = connected_controller(monkeypatch, tmp_path)
    wizard = CalibrationWizard(controller)
    config = SweepConfig(76_000_000, 108_000_000, 101)
    wizard.start(CalibrationAssistantType.OSL, config, slot=0, name="OSL antiga")
    wizard.complete_step(wizard.prepare())
    for step in (
        CalibrationStepKind.OPEN,
        CalibrationStepKind.SHORT,
        CalibrationStepKind.LOAD,
    ):
        wizard.complete_step(wizard.collect(step))
    wizard.complete_step(wizard.done())
    status = controller.read_cal_status()
    assert "Es" in status and "Er" in status and "cal'ed" in status
    assert "Et" not in status
    wizard.complete_step(wizard.verify())
    wizard.complete_step(wizard.save())
    assert wizard.finished
    # Salvamento de outro slot e substituição do slot 0 apenas.
    record = CalibrationSlotRecord(
        slot=1, name="Outro", start_hz=1_000_000, stop_hz=2_000_000,
        points=11, saved_at="2026-12-18T12:00:00+00:00",
    )
    save_calibration_slot_record(record)
    wizard2 = CalibrationWizard(controller)
    wizard2.start(CalibrationAssistantType.OSL, config, slot=0, name="OSL nova")
    wizard2.complete_step(wizard2.prepare())
    for step in (
        CalibrationStepKind.OPEN,
        CalibrationStepKind.SHORT,
        CalibrationStepKind.LOAD,
    ):
        wizard2.complete_step(wizard2.collect(step))
    wizard2.complete_step(wizard2.done())
    wizard2.complete_step(wizard2.verify())
    wizard2.complete_step(wizard2.save())
    records = {item.slot: item for item in load_calibration_slots()}
    assert set(records) == {0, 1}
    assert records[0].name == "OSL nova"
    assert records[1].name == "Outro"


def test_wizard_collect_failure_does_not_advance_and_reports_response(
    monkeypatch, tmp_path
):
    controller = connected_controller(
        monkeypatch,
        tmp_path,
        error_commands={"cal open": "Command not recognised."},
    )
    wizard = CalibrationWizard(controller)
    config = SweepConfig(3_000_000, 30_000_000, 21)
    wizard.start(CalibrationAssistantType.OSL, config, slot=0, name="Falha")
    wizard.complete_step(wizard.prepare())
    assert wizard.current_step == CalibrationStepKind.OPEN
    with pytest.raises(DeviceError) as info:
        wizard.collect(CalibrationStepKind.OPEN)
    message = str(info.value)
    assert "Estado incompleto" in message
    assert "OPEN" in message
    assert wizard.current_step == CalibrationStepKind.OPEN


def test_wizard_prepare_rejects_sweep_readback_mismatch(monkeypatch, tmp_path):
    controller = connected_controller(monkeypatch, tmp_path)
    wizard = CalibrationWizard(controller)
    config = SweepConfig(76_000_000, 108_000_000, 101)
    wizard.start(CalibrationAssistantType.OSL, config, slot=0, name="Teste")
    monkeypatch.setattr(
        controller,
        "read_current_sweep_config",
        lambda: SweepConfig(1_000_000, 2_000_000, 11),
    )
    with pytest.raises(DeviceError) as info:
        wizard.prepare()
    assert "não confere com a solicitada" in str(info.value)
    assert "cal reset" not in controller.transport.calls


def test_wizard_verify_pass_and_fail_on_real_hardware_path(
    monkeypatch, tmp_path
):
    controller = connected_controller(monkeypatch, tmp_path, port="COM_TEST")
    wizard = CalibrationWizard(controller)
    narrow = SweepConfig(99_000_000, 101_000_000, 101)
    wizard.start(CalibrationAssistantType.OSL, narrow, slot=0, name="Boa")
    message = wizard.verify()
    assert "Conferência aprovada" in message
    assert "ROE máxima" in message
    assert "MHz" in message
    assert "1.50:1" in message
    wide = SweepConfig(76_000_000, 108_000_000, 101)
    wizard.start(CalibrationAssistantType.OSL, wide, slot=0, name="Ruim")
    with pytest.raises(DeviceError) as info:
        wizard.verify()
    message = str(info.value)
    assert "Conferência reprovada" in message
    assert "ROE máxima" in message
    assert "MHz" in message
    assert "1.50:1" in message
