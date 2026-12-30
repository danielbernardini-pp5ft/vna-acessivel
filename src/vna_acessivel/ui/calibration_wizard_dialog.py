from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import wx

from ..application.calibration_assistant import (
    CalibrationAssistantType,
    CalibrationStepKind,
    CalibrationWizard,
    default_name,
    format_mhz_value,
)
from ..domain.models import SweepConfig
from .util import (
    apply_display_to_window,
    format_mhz,
    parse_mhz,
    wrap_text_for_control,
)

if TYPE_CHECKING:
    from .main_frame import MainFrame


class CalibrationAssistantDialog(wx.Dialog):
    """Assistente acessível de calibração OSL e OSL+THRU+ISOLN."""

    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(
            parent,
            title="Assistente de calibração",
            name="Assistente de calibração",
            size=(860, 720),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.frame = frame
        self.wizard = CalibrationWizard(frame.controller)
        self._busy = False
        self._closing = False
        self._build()
        apply_display_to_window(self, frame.settings)
        self._wrap_help()
        self.SetMinSize((700, 560))
        self.CentreOnParent()
        self.refresh_equipment()
        self.refresh_screen(False)

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)
        self.equipment_text = wx.StaticText(
            self,
            label="Equipamento: desconectado.",
            name="Equipamento do assistente de calibração",
        )
        main.Add(self.equipment_text, 0, wx.EXPAND | wx.ALL, 10)

        self.setup_panel = wx.Panel(self, name="Configuração do assistente")
        setup_sizer = wx.BoxSizer(wx.VERTICAL)
        config_box_ctrl = wx.StaticBox(
            self.setup_panel, label="Configuração do assistente"
        )
        config_box = wx.StaticBoxSizer(config_box_ctrl, wx.VERTICAL)

        type_label = wx.StaticText(config_box_ctrl, label="Tipo de calibração:")
        config_box.Add(type_label, 0, wx.ALL, 6)
        self.radio_osl = wx.RadioButton(
            config_box_ctrl,
            label="OSL (1 porta), sem S21",
            name="Tipo OSL de 1 porta",
            style=wx.RB_GROUP,
        )
        self.radio_osl.SetName("Tipo OSL de 1 porta")
        self.radio_two = wx.RadioButton(
            config_box_ctrl,
            label="OSL + THRU + ISOLN (2 portas), com S21",
            name="Tipo OSL com THRU e ISOLN de 2 portas",
        )
        self.radio_two.SetName("Tipo OSL com THRU e ISOLN de 2 portas")
        self.radio_osl.SetValue(True)
        config_box.Add(self.radio_osl, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)
        config_box.Add(self.radio_two, 0, wx.EXPAND | wx.ALL, 6)
        self._type_help_text = (
            "OSL: preparar, OPEN, SHORT, LOAD, finalizar, conferir e salvar. "
            "A opção de 2 portas inclui THRU e ISOLN, além de S21. O slot de "
            "memória é escolhido só na última etapa."
        )
        self.type_help_text = wx.StaticText(
            config_box_ctrl, label=self._type_help_text
        )
        config_box.Add(
            self.type_help_text, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6
        )

        grid = wx.FlexGridSizer(cols=2, vgap=8, hgap=10)
        grid.AddGrowableCol(1, 1)
        measurement = self.frame.measurement
        config = measurement.config if measurement is not None else None
        caps = self.frame.controller.capabilities
        fixed_points = (
            caps.max_points
            if caps is not None
            and caps.max_points is not None
            and caps.max_points == caps.min_points
            else None
        )
        start_value = format_mhz(config.start_hz) if config else "76"
        stop_value = format_mhz(config.stop_hz) if config else "108"
        points_value = (
            str(config.points)
            if config
            else (str(fixed_points) if fixed_points is not None else "401")
        )

        def add_field(label_text: str, field_name: str, value: str) -> wx.TextCtrl:
            label = wx.StaticText(config_box_ctrl, label=label_text)
            field = wx.TextCtrl(
                config_box_ctrl, value=value, name=field_name
            )
            field.SetName(field_name)
            grid.Add(label, 0, wx.ALIGN_CENTER_VERTICAL)
            grid.Add(field, 1, wx.EXPAND)
            return field

        self.field_start = add_field(
            "Início (MHz):",
            "Frequência inicial do assistente em MHz",
            start_value,
        )
        self.field_stop = add_field(
            "Fim (MHz):",
            "Frequência final do assistente em MHz",
            stop_value,
        )
        suggested_points = fixed_points if fixed_points is not None else 401
        self.field_points = add_field(
            f"Pontos (sugerido {suggested_points}):",
            "Quantidade de pontos do assistente",
            points_value,
        )
        self.field_name = add_field(
            "Nome da calibração (opcional):",
            "Nome da calibração do assistente",
            "",
        )
        config_box.Add(grid, 0, wx.EXPAND | wx.ALL, 6)
        self.start_button = wx.Button(
            config_box_ctrl,
            label="Iniciar assistente de calibração",
            name="Iniciar assistente de calibração",
        )
        self.start_button.SetName("Iniciar assistente de calibração")
        config_box.Add(self.start_button, 0, wx.ALL, 6)
        setup_sizer.Add(config_box, 0, wx.EXPAND | wx.ALL, 6)
        self.setup_panel.SetSizer(setup_sizer)
        main.Add(self.setup_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        self.active_panel = wx.Panel(self, name="Etapas do assistente")
        active_sizer = wx.BoxSizer(wx.VERTICAL)
        active_box_ctrl = wx.StaticBox(
            self.active_panel, label="Etapas do assistente"
        )
        active_box = wx.StaticBoxSizer(active_box_ctrl, wx.VERTICAL)
        self.progress_text = wx.StaticText(
            active_box_ctrl,
            label="",
            name="Progresso do assistente de calibração",
        )
        self.title_text = wx.StaticText(
            active_box_ctrl,
            label="",
            name="Título da etapa do assistente de calibração",
        )
        active_box.Add(self.progress_text, 0, wx.ALL, 6)
        active_box.Add(self.title_text, 0, wx.ALL, 6)
        self.instruction_text = wx.TextCtrl(
            active_box_ctrl,
            value="",
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Instruções da etapa do assistente de calibração",
        )
        self.instruction_text.SetName(
            "Instruções da etapa do assistente de calibração"
        )
        self.instruction_text.SetMinSize((-1, 170))
        active_box.Add(self.instruction_text, 1, wx.EXPAND | wx.ALL, 6)

        self.save_slot_panel = wx.Panel(
            active_box_ctrl, name="Escolha do slot de salvamento"
        )
        slot_sizer = wx.BoxSizer(wx.HORIZONTAL)
        slot_label = wx.StaticText(
            self.save_slot_panel,
            label="Slot no NanoVNA para salvar (0 a 4):",
        )
        self.save_slot_spin = wx.SpinCtrl(
            self.save_slot_panel,
            min=0,
            max=4,
            initial=0,
            name="Slot de memória no NanoVNA para salvar a calibração",
        )
        self.save_slot_spin.SetName(
            "Slot de memória no NanoVNA para salvar a calibração"
        )
        slot_sizer.Add(
            slot_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8
        )
        slot_sizer.Add(self.save_slot_spin, 0, wx.ALIGN_CENTER_VERTICAL)
        self.save_slot_panel.SetSizer(slot_sizer)
        self.save_slot_panel.Show(False)
        active_box.Add(
            self.save_slot_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6
        )

        status_label = wx.StaticText(active_box_ctrl, label="Status da etapa:")
        active_box.Add(status_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)
        self.status_text = wx.TextCtrl(
            active_box_ctrl,
            value="",
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Status do assistente de calibração",
        )
        self.status_text.SetName("Status do assistente de calibração")
        self.status_text.SetMinSize((-1, 80))
        active_box.Add(self.status_text, 0, wx.EXPAND | wx.ALL, 6)
        active_buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.advance_button = wx.Button(
            active_box_ctrl,
            label="Executar etapa",
            name="Executar etapa atual do assistente de calibração",
        )
        self.advance_button.SetName(
            "Executar etapa atual do assistente de calibração"
        )
        self.cancel_button = wx.Button(
            active_box_ctrl,
            label="Cancelar assistente",
            name="Cancelar assistente de calibração",
        )
        self.cancel_button.SetName("Cancelar assistente de calibração")
        active_buttons.Add(self.advance_button, 0, wx.RIGHT, 8)
        active_buttons.Add(self.cancel_button, 0)
        active_box.Add(active_buttons, 0, wx.ALL, 6)
        active_sizer.Add(active_box, 1, wx.EXPAND | wx.ALL, 6)
        self.active_panel.SetSizer(active_sizer)
        main.Add(
            self.active_panel, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10
        )

        bottom = wx.BoxSizer(wx.HORIZONTAL)
        bottom.AddStretchSpacer(1)
        self.close_button = wx.Button(
            self, wx.ID_CANCEL, "Fechar", name="Fechar assistente de calibração"
        )
        self.close_button.SetName("Fechar assistente de calibração")
        bottom.Add(self.close_button, 0)
        main.Add(bottom, 0, wx.EXPAND | wx.ALL, 10)
        self.SetSizer(main)

        self.start_button.Bind(wx.EVT_BUTTON, self._on_start)
        self.advance_button.Bind(wx.EVT_BUTTON, self._on_advance)
        self.save_slot_spin.Bind(wx.EVT_SPINCTRL, self._on_slot_changed)
        self.cancel_button.Bind(wx.EVT_BUTTON, self._on_cancel)
        self.close_button.Bind(wx.EVT_BUTTON, self._on_cancel)
        self.Bind(wx.EVT_CLOSE, self._on_close_event)

    def _wrap_help(self) -> None:
        if not hasattr(self, "type_help_text"):
            return
        width = max(240, self.GetClientSize().width - 100)
        self.type_help_text.SetLabel(
            wrap_text_for_control(
                self.type_help_text, self._type_help_text, width
            )
        )

    def refresh_equipment(self) -> None:
        controller = self.frame.controller
        info = controller.device_info
        if controller.is_connected and info is not None:
            port = controller.connected_port or "não informada"
            self.equipment_text.SetLabel(
                f"Equipamento: {info.model}; firmware {info.firmware}; "
                f"porta {port}; conectado."
            )
        else:
            self.equipment_text.SetLabel("Equipamento: desconectado.")

    def selected_type(self) -> CalibrationAssistantType:
        if self.radio_two.GetValue():
            return CalibrationAssistantType.FULL_2PORT
        return CalibrationAssistantType.OSL

    def _setup_controls(self) -> list[wx.Window]:
        return [
            self.radio_osl,
            self.radio_two,
            self.field_start,
            self.field_stop,
            self.field_points,
            self.field_name,
            self.start_button,
        ]

    def update_controls(self) -> None:
        connected = self.frame.controller.is_connected
        if not self.wizard.started:
            enabled = connected and not self._busy and not self._closing
            for control in self._setup_controls():
                control.Enable(enabled)
            self.advance_button.Enable(False)
            self.cancel_button.Enable(False)
        else:
            for control in self._setup_controls():
                control.Enable(False)
            if self.wizard.finished:
                self.advance_button.Enable(not self._busy and not self._closing)
                self.save_slot_spin.Enable(False)
            else:
                self.advance_button.Enable(
                    connected and not self._busy and not self._closing
                )
                self.save_slot_spin.Enable(
                    connected
                    and not self._busy
                    and not self._closing
                    and self.wizard.current_step == CalibrationStepKind.SAVE
                )
            self.cancel_button.Enable(not self._busy and not self._closing)
        self.close_button.Enable(not self._busy and not self._closing)

    def set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        if message:
            self.status_text.SetValue(message)
        self.update_controls()

    def refresh_screen(self, announce: bool = False) -> None:
        self.refresh_equipment()
        if not self.wizard.started:
            self.setup_panel.Show(True)
            self.active_panel.Show(False)
            self.save_slot_panel.Show(False)
            self.update_controls()
            self.Layout()
            return
        self.setup_panel.Show(False)
        self.active_panel.Show(True)
        self.update_controls()
        cal_type = self.wizard.cal_type
        config = self.wizard.config
        if cal_type is None or config is None:
            return
        if self.wizard.finished:
            self.save_slot_panel.Show(False)
            self.progress_text.SetLabel("Concluído")
            self.title_text.SetLabel("Calibração concluída")
            suffix = (
                f"\n{self.wizard.status_message}"
                if self.wizard.status_message.strip()
                else ""
            )
            self.instruction_text.SetValue(
                f"A calibração {cal_type.label} de "
                f"{format_mhz_value(config.start_hz)} a "
                f"{format_mhz_value(config.stop_hz)} MHz, com {config.points} "
                f"pontos, foi salva no slot {self.wizard.slot} com o nome "
                f"\"{self.wizard.name}\".{suffix}\n"
                "Use Recuperar calibração na aba Medição para usar este slot."
            )
            self.status_text.SetValue("")
            self.advance_button.SetLabel("Voltar à calibração")
            self.cancel_button.Show(False)
            self.active_panel.Layout()
            self.Layout()
            if announce:
                self.frame.log(
                    "Assistente de calibração: calibração concluída e salva "
                    f"no slot {self.wizard.slot} com o nome {self.wizard.name}.",
                    "info",
                )
            return
        kind = self.wizard.current_step
        if kind is None:
            return
        is_save = kind == CalibrationStepKind.SAVE
        self.save_slot_panel.Show(is_save)
        if is_save and self.wizard.slot is None:
            self.save_slot_spin.SetValue(0)
        description = self.wizard.describe_current()
        self.progress_text.SetLabel(
            f"Etapa {self.wizard.step_index + 1} de {len(self.wizard.steps)}"
        )
        self.title_text.SetLabel(description.title)
        self.instruction_text.SetValue(description.instruction)
        self.instruction_text.SetInsertionPoint(0)
        self.status_text.SetValue(self.wizard.status_message)
        self.advance_button.SetLabel(description.action_label)
        self.cancel_button.Show(True)
        self.active_panel.Layout()
        self.Layout()
        if announce:
            self.frame.log(
                f"Assistente de calibração: etapa "
                f"{self.wizard.step_index + 1} de {len(self.wizard.steps)}: "
                f"{description.title}.",
                "info",
            )

    def _on_start(self, event: wx.CommandEvent) -> None:
        if self._busy:
            return
        controller = self.frame.controller
        if not controller.is_connected:
            self.frame.show_error(
                "Conecte o equipamento antes de iniciar o assistente."
            )
            return
        try:
            cal_type = self.selected_type()
            start_hz = parse_mhz(
                self.field_start.GetValue(), "a frequência inicial"
            )
            stop_hz = parse_mhz(
                self.field_stop.GetValue(), "a frequência final"
            )
            try:
                points = int(self.field_points.GetValue().strip())
            except ValueError as exc:
                raise ValueError("Quantidade de pontos inválida.") from exc
            config = SweepConfig(start_hz, stop_hz, points)
            controller.validate_sweep_config(start_hz, stop_hz, points)
            raw_name = self.field_name.GetValue().strip()
            name = raw_name or default_name(cal_type, config)
        except Exception as exc:
            self.frame.show_error(str(exc))
            return
        self.wizard.start(cal_type, config, None, name)
        self.refresh_screen(True)

    def _on_slot_changed(self, event: wx.CommandEvent) -> None:
        if self._busy or self.wizard.finished:
            return
        if self.wizard.current_step == CalibrationStepKind.SAVE:
            try:
                self.wizard.set_slot(int(self.save_slot_spin.GetValue()))
            except ValueError:
                return
            self.refresh_screen(False)

    def _confirm(self, title: str, message: str) -> bool:
        dialog = wx.Dialog(
            self,
            title=title,
            name=title,
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        sizer = wx.BoxSizer(wx.VERTICAL)
        label = wx.StaticText(
            dialog, label=message, name="Mensagem de confirmação do assistente"
        )
        label.Wrap(480)
        sizer.Add(label, 0, wx.ALL, 12)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        ok = wx.Button(dialog, wx.ID_OK, "Confirmar", name="Confirmar")
        cancel = wx.Button(dialog, wx.ID_CANCEL, "Cancelar", name="Cancelar")
        ok.SetDefault()
        ok.SetFocus()
        buttons.Add(ok, 0, wx.RIGHT, 8)
        buttons.Add(cancel, 0)
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 12)
        dialog.SetSizerAndFit(sizer)
        dialog.SetMinSize((420, 180))
        dialog.CentreOnParent()
        try:
            return dialog.ShowModal() == wx.ID_OK
        finally:
            dialog.Destroy()

    def _confirm_exit_assistant(self) -> bool:
        dialog = wx.Dialog(
            self,
            title="Cancelar assistente",
            name="Cancelar assistente de calibração",
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        sizer = wx.BoxSizer(wx.VERTICAL)
        label = wx.StaticText(
            dialog,
            label=(
                "A calibração atual no NanoVNA não será apagada. "
                "Se você já coletou alguns padrões, ela pode ficar incompleta.\n"
                "Pressione Sair para fechar o assistente."
            ),
            name="Mensagem de cancelamento do assistente",
        )
        label.Wrap(480)
        sizer.Add(label, 0, wx.ALL, 12)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        exit_button = wx.Button(
            dialog, wx.ID_OK, "Sair", name="Sair do assistente de calibração"
        )
        continue_button = wx.Button(
            dialog,
            wx.ID_CANCEL,
            "Continuar no assistente",
            name="Continuar no assistente de calibração",
        )
        continue_button.SetDefault()
        continue_button.SetFocus()
        buttons.Add(exit_button, 0, wx.RIGHT, 8)
        buttons.Add(continue_button, 0)
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 12)
        dialog.SetSizerAndFit(sizer)
        dialog.SetMinSize((460, 200))
        dialog.CentreOnParent()
        try:
            return dialog.ShowModal() == wx.ID_OK
        finally:
            dialog.Destroy()

    def _on_advance(self, event: wx.CommandEvent) -> None:
        if self._busy:
            return
        controller = self.frame.controller
        if self.wizard.finished:
            self._close_dialog()
            return
        if not controller.is_connected:
            self.frame.show_error(
                "Conecte o equipamento para continuar a calibração."
            )
            self.refresh_screen(False)
            return
        kind = self.wizard.current_step
        if kind is None:
            return
        assert self.wizard.config is not None
        config = self.wizard.config
        if kind == CalibrationStepKind.PREPARE:
            message = (
                "Isto apaga a calibração atual do NanoVNA e aplica a faixa de "
                f"{format_mhz_value(config.start_hz)} a "
                f"{format_mhz_value(config.stop_hz)} MHz com {config.points} "
                "pontos.\nPressione Confirmar para continuar."
            )
            if not self._confirm("Aplicar faixa e redefinir", message):
                return
        elif kind == CalibrationStepKind.SAVE:
            try:
                self.wizard.set_slot(int(self.save_slot_spin.GetValue()))
            except ValueError as exc:
                self.frame.show_error(str(exc))
                return
            self.refresh_screen(False)
            message = (
                f"Salvar a calibração no slot {self.wizard.slot} com o nome "
                f"\"{self.wizard.name}\"?\n"
                "Isto substitui o que houver nesse slot."
            )
            if not self._confirm("Salvar calibração", message):
                return
        self._execute_step(kind)

    def _execute_step(self, kind: CalibrationStepKind) -> None:
        if kind == CalibrationStepKind.PREPARE:
            working = "Aplicando faixa e redefinindo a calibração..."
        elif kind == CalibrationStepKind.VERIFY:
            working = "Fazendo varredura de conferência com LOAD na Porta 1..."
        elif kind == CalibrationStepKind.SAVE:
            working = (
                f"Salvando calibração no slot {self.wizard.slot}..."
            )
        elif kind == CalibrationStepKind.DONE:
            working = "Finalizando a calibração..."
        else:
            working = f"Coletando {kind.label}..."
        self.set_busy(True, working)

        def work() -> None:
            try:
                wizard = self.wizard
                if kind == CalibrationStepKind.PREPARE:
                    message = wizard.prepare()
                elif kind in (
                    CalibrationStepKind.OPEN,
                    CalibrationStepKind.SHORT,
                    CalibrationStepKind.LOAD,
                    CalibrationStepKind.THRU,
                    CalibrationStepKind.ISOLN,
                ):
                    message = wizard.collect(kind)
                elif kind == CalibrationStepKind.DONE:
                    message = wizard.done()
                elif kind == CalibrationStepKind.VERIFY:
                    message = wizard.verify()
                else:
                    message = wizard.save()
            except Exception as exc:
                import traceback

                try:
                    self.frame.controller.report_error(
                        "calibration_error",
                        "calibration.assistant",
                        f"Erro no passo {kind.label}: {exc}",
                        traceback.format_exc(),
                    )
                except Exception:
                    pass
                wx.CallAfter(self._step_failed, kind, str(exc))
            else:
                wx.CallAfter(self._step_done, kind, message)

        threading.Thread(
            target=work, daemon=True, name=f"vna-wizard-{kind.value.lower()}"
        ).start()

    def _step_done(self, kind: CalibrationStepKind, message: str) -> None:
        if self._closing:
            return
        self._busy = False
        self.wizard.complete_step(message)
        self.frame.log(f"Assistente de calibração: {message}", "info")
        if kind == CalibrationStepKind.SAVE:
            self.frame.calibration_panel.refresh_records()
            self.frame.log(
                f"Registro local de calibração atualizado no slot "
                f"{self.wizard.slot}.",
                "info",
            )
        self.refresh_screen(True)

    def _step_failed(self, kind: CalibrationStepKind, message: str) -> None:
        if self._closing:
            return
        self._busy = False
        full_message = (
            f"Erro no passo {kind.label}: {message}\n"
            "A calibração está incompleta. Corrija o problema e tente novamente."
        )
        self.wizard.status_message = "Erro: " + message
        self.status_text.SetValue(full_message)
        self.update_controls()
        self.frame.log(
            f"Assistente de calibração: erro em {kind.label}: {message}",
            "erro",
        )
        wx.MessageBox(
            full_message,
            "Erro no assistente de calibração",
            wx.OK | wx.ICON_ERROR,
            self,
        )

    def _on_cancel(self, event: wx.CommandEvent) -> None:
        if self._busy:
            return
        if not self.wizard.started or self.wizard.finished:
            self._close_dialog()
            return
        if not self._confirm_exit_assistant():
            return
        self.frame.log(
            "Assistente de calibração cancelado pelo usuário.", "aviso"
        )
        self._close_dialog()

    def _on_close_event(self, event: wx.CloseEvent) -> None:
        if self._busy:
            event.Veto()
            return
        if self.wizard.started and not self.wizard.finished:
            if not self._confirm_exit_assistant():
                event.Veto()
                return
            self.frame.log(
                "Assistente de calibração cancelado pelo usuário.", "aviso"
            )
        self._closing = True
        event.Skip()

    def _close_dialog(self) -> None:
        self._closing = True
        if self.IsModal():
            self.EndModal(wx.ID_CANCEL)
        else:
            self.Destroy()
