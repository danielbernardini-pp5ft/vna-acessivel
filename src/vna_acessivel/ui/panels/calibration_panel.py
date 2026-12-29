from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import wx

from ...application.controller import ControllerError, DeviceError
from ...domain.formatting import format_frequency_hz, format_timestamp
from ...domain.models import DeviceInfo

if TYPE_CHECKING:
    from ..main_frame import MainFrame


class CalibrationPanel(wx.Panel):
    """Painel de calibração acessível do NanoVNA-H4.

    Toda a operação é conduzida por teclado e anunciada por texto.
    Nenhuma informação essencial depende de cor, gráfico ou visão.
    """

    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent)
        self.frame = frame
        self._busy = False
        self._build()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

        # --- Identificação do equipamento ---
        info_box = wx.StaticBox(self, label="Identificação do equipamento")
        info_sizer = wx.StaticBoxSizer(info_box, wx.VERTICAL)
        grid = wx.FlexGridSizer(cols=2, vgap=6, hgap=10)
        grid.AddGrowableCol(1, 1)

        self.label_model = wx.StaticText(
            self, label="Modelo:", name="Rótulo modelo"
        )
        self.value_model = wx.StaticText(
            self, label="Não identificado", name="Modelo do equipamento"
        )
        grid.Add(self.label_model, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.value_model, 0, wx.EXPAND)

        self.label_firmware = wx.StaticText(
            self, label="Firmware:", name="Rótulo firmware"
        )
        self.value_firmware = wx.StaticText(
            self, label="Não identificado", name="Firmware do equipamento"
        )
        grid.Add(self.label_firmware, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.value_firmware, 0, wx.EXPAND)

        self.label_port = wx.StaticText(
            self, label="Porta serial:", name="Rótulo porta serial"
        )
        self.value_port = wx.StaticText(
            self, label="Desconectado", name="Porta serial do equipamento"
        )
        grid.Add(self.label_port, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.value_port, 0, wx.EXPAND)

        self.label_connection = wx.StaticText(
            self, label="Conexão:", name="Rótulo conexão"
        )
        self.value_connection = wx.StaticText(
            self, label="Desconectado", name="Estado da conexão"
        )
        grid.Add(self.label_connection, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.value_connection, 0, wx.EXPAND)

        self.label_cal_status = wx.StaticText(
            self, label="Estado da calibração:", name="Rótulo estado calibração"
        )
        self.value_cal_status = wx.StaticText(
            self, label="Não consultado", name="Estado da calibração"
        )
        grid.Add(self.label_cal_status, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.value_cal_status, 0, wx.EXPAND)

        info_sizer.Add(grid, 0, wx.EXPAND | wx.ALL, 8)
        main.Add(info_sizer, 0, wx.EXPAND | wx.ALL, 8)

        # --- Configuração de frequência ---
        freq_box = wx.StaticBox(self, label="Configuração da medição")
        freq_sizer = wx.StaticBoxSizer(freq_box, wx.VERTICAL)
        freq_grid = wx.FlexGridSizer(cols=4, vgap=8, hgap=10)
        freq_grid.AddGrowableCol(1, 1)
        freq_grid.AddGrowableCol(3, 1)

        self.label_start = wx.StaticText(
            self, label="Início (MHz):", name="Rótulo frequência inicial"
        )
        self.field_start = wx.TextCtrl(
            self, value="", name="Frequência inicial em MHz"
        )
        freq_grid.Add(self.label_start, 0, wx.ALIGN_CENTER_VERTICAL)
        freq_grid.Add(self.field_start, 0, wx.EXPAND)

        self.label_stop = wx.StaticText(
            self, label="Fim (MHz):", name="Rótulo frequência final"
        )
        self.field_stop = wx.TextCtrl(
            self, value="", name="Frequência final em MHz"
        )
        freq_grid.Add(self.label_stop, 0, wx.ALIGN_CENTER_VERTICAL)
        freq_grid.Add(self.field_stop, 0, wx.EXPAND)

        self.label_points = wx.StaticText(
            self, label="Pontos:", name="Rótulo quantidade de pontos"
        )
        self.field_points = wx.TextCtrl(
            self, value="", name="Quantidade de pontos da varredura"
        )
        freq_grid.Add(self.label_points, 0, wx.ALIGN_CENTER_VERTICAL)
        freq_grid.Add(self.field_points, 0, wx.EXPAND)

        self.button_apply_freq = wx.Button(
            self,
            label="Aplicar faixa de frequência",
            name="Aplicar faixa de frequência",
        )
        freq_grid.Add(self.button_apply_freq, 0)

        self.label_limits = wx.StaticText(
            self,
            label="Limites do equipamento ainda não consultados.",
            name="Limites de frequência do equipamento",
        )
        self.label_limits.Wrap(760)
        freq_sizer.Add(freq_grid, 0, wx.EXPAND | wx.ALL, 6)
        freq_sizer.Add(self.label_limits, 0, wx.EXPAND | wx.ALL, 6)
        main.Add(freq_sizer, 0, wx.EXPAND | wx.ALL, 8)

        # --- Etapas de calibração ---
        steps_box = wx.StaticBox(self, label="Etapas de calibração")
        steps_sizer = wx.StaticBoxSizer(steps_box, wx.VERTICAL)

        row1 = wx.BoxSizer(wx.HORIZONTAL)
        self.button_reset = wx.Button(
            self,
            label="Redefinir calibração",
            name="Redefinir calibração",
        )
        self.button_open = wx.Button(
            self,
            label="Coletar padrão OPEN",
            name="Coletar padrão OPEN",
        )
        self.button_short = wx.Button(
            self,
            label="Coletar padrão SHORT",
            name="Coletar padrão SHORT",
        )
        self.button_load = wx.Button(
            self,
            label="Coletar padrão LOAD",
            name="Coletar padrão LOAD",
        )
        for btn in (self.button_reset, self.button_open, self.button_short, self.button_load):
            row1.Add(btn, 0, wx.RIGHT, 6)
        steps_sizer.Add(row1, 0, wx.EXPAND | wx.ALL, 4)

        row2 = wx.BoxSizer(wx.HORIZONTAL)
        self.button_thru = wx.Button(
            self,
            label="Coletar padrão THRU",
            name="Coletar padrão THRU",
        )
        self.button_isoln = wx.Button(
            self,
            label="Coletar padrão ISOLN",
            name="Coletar padrão ISOLN",
        )
        self.button_done = wx.Button(
            self,
            label="Finalizar calibração (DONE)",
            name="Finalizar calibração DONE",
        )
        self.button_cal_on = wx.Button(
            self,
            label="Habilitar correção",
            name="Habilitar correção de calibração",
        )
        self.button_cal_off = wx.Button(
            self,
            label="Desabilitar correção",
            name="Desabilitar correção de calibração",
        )
        for btn in (self.button_thru, self.button_isoln, self.button_done, self.button_cal_on, self.button_cal_off):
            row2.Add(btn, 0, wx.RIGHT, 6)
        steps_sizer.Add(row2, 0, wx.EXPAND | wx.ALL, 4)

        # --- Salvar / recuperar ---
        slot_box = wx.BoxSizer(wx.HORIZONTAL)
        self.label_slot = wx.StaticText(
            self, label="Slot de memória (0-4):", name="Rótulo slot de calibração"
        )
        self.field_slot = wx.TextCtrl(
            self, value="0", name="Slot de memória de calibração"
        )
        self.button_save = wx.Button(
            self,
            label="Salvar calibração",
            name="Salvar calibração em slot",
        )
        self.button_load_slot = wx.Button(
            self,
            label="Recuperar calibração",
            name="Recuperar calibração de slot",
        )
        slot_box.Add(self.label_slot, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        slot_box.Add(self.field_slot, 0, wx.RIGHT, 6)
        slot_box.Add(self.button_save, 0, wx.RIGHT, 6)
        slot_box.Add(self.button_load_slot, 0)
        steps_sizer.Add(slot_box, 0, wx.EXPAND | wx.ALL, 4)

        assistant_row = wx.BoxSizer(wx.HORIZONTAL)
        self.button_assistant = wx.Button(
            self,
            label="Abrir assistente de calibração",
            name="Abrir assistente de calibração guiado",
        )
        self.button_assistant.SetName("Abrir assistente de calibração guiado")
        assistant_row.Add(self.button_assistant, 0)
        steps_sizer.Add(assistant_row, 0, wx.EXPAND | wx.ALL, 4)

        main.Add(steps_sizer, 0, wx.EXPAND | wx.ALL, 8)

        # --- Registro local de calibrações ---
        records_box = wx.StaticBox(self, label="Calibrações registradas localmente")
        records_sizer = wx.StaticBoxSizer(records_box, wx.VERTICAL)
        self.records_text = wx.TextCtrl(
            records_box,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Registro local de calibrações salvas",
        )
        self.records_text.SetName("Registro local de calibrações salvas")
        self.records_text.SetMinSize((-1, 90))
        records_sizer.Add(self.records_text, 1, wx.EXPAND | wx.ALL, 6)
        main.Add(records_sizer, 0, wx.EXPAND | wx.ALL, 8)

        # --- Resultado e histórico ---
        result_box = wx.StaticBox(self, label="Resultado e histórico de operações")
        result_sizer = wx.StaticBoxSizer(result_box, wx.VERTICAL)
        self.result_text = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Resultado e histórico de calibração",
        )
        self.result_text.SetValue(
            "Aguardando operações. Conecte o equipamento e configure a faixa antes de calibrar.\n"
        )
        result_sizer.Add(self.result_text, 1, wx.EXPAND | wx.ALL, 6)
        main.Add(result_sizer, 1, wx.EXPAND | wx.ALL, 8)

        self.SetSizer(main)

        # Bindings
        self.button_reset.Bind(wx.EVT_BUTTON, self._on_reset)
        self.button_open.Bind(wx.EVT_BUTTON, lambda evt: self._run_step("open", "cal_open"))
        self.button_short.Bind(wx.EVT_BUTTON, lambda evt: self._run_step("short", "cal_short"))
        self.button_load.Bind(wx.EVT_BUTTON, lambda evt: self._run_step("load", "cal_load"))
        self.button_thru.Bind(wx.EVT_BUTTON, lambda evt: self._run_step("thru", "cal_thru"))
        self.button_isoln.Bind(wx.EVT_BUTTON, lambda evt: self._run_step("isoln", "cal_isolation"))
        self.button_done.Bind(wx.EVT_BUTTON, self._on_done)
        self.button_cal_on.Bind(wx.EVT_BUTTON, lambda evt: self._run_simple("cal_on", "Habilitando correção de calibração..."))
        self.button_cal_off.Bind(wx.EVT_BUTTON, lambda evt: self._run_simple("cal_off", "Desabilitando correção de calibração..."))
        self.button_save.Bind(wx.EVT_BUTTON, self._on_save)
        self.button_load_slot.Bind(wx.EVT_BUTTON, self._on_load_slot)
        self.button_apply_freq.Bind(wx.EVT_BUTTON, self._on_apply_freq)
        self.button_assistant.Bind(wx.EVT_BUTTON, self._on_open_assistant)

        self.set_connected(False, None)
        self.refresh_records()

    # ------------------------------------------------------------------
    # Estado de conexão
    # ------------------------------------------------------------------

    def set_result(self, text: str) -> None:
        self.result_text.SetValue(text)
        self.result_text.SetInsertionPoint(0)

    def refresh_records(self) -> None:
        try:
            records = self.frame.controller.load_calibration_slots()
        except Exception as exc:
            self.records_text.SetValue(
                f"Não foi possível ler o registro local: {exc}"
            )
            return
        if not records:
            self.records_text.SetValue(
                "Nenhuma calibração registrada localmente."
            )
            return
        lines = []
        for record in records:
            lines.append(
                f"Slot {record.slot}: {record.name} — "
                f"{format_frequency_hz(record.start_hz)} a "
                f"{format_frequency_hz(record.stop_hz)}, "
                f"{record.points} pontos, salvo em "
                f"{format_timestamp(record.saved_at)}."
            )
        self.records_text.SetValue("\n".join(lines))
        self.records_text.SetInsertionPoint(0)

    def _on_open_assistant(self, event: wx.CommandEvent) -> None:
        from ..calibration_wizard_dialog import CalibrationAssistantDialog

        dialog = CalibrationAssistantDialog(self, self.frame)
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()
        self.refresh_records()

    def set_connected(
        self,
        connected: bool,
        info: DeviceInfo | None,
        supports_status: bool = False,
        port: str = "",
    ) -> None:
        enabled = connected
        for btn in (
            self.button_reset,
            self.button_open,
            self.button_short,
            self.button_load,
            self.button_thru,
            self.button_isoln,
            self.button_done,
            self.button_cal_on,
            self.button_cal_off,
            self.button_save,
            self.button_load_slot,
            self.button_apply_freq,
            self.button_assistant,
        ):
            btn.Enable(enabled and not self._busy)

        for field in (self.field_start, self.field_stop, self.field_points, self.field_slot):
            field.Enable(enabled and not self._busy)

        if connected and info is not None:
            self.value_model.SetLabel(info.model or "Não identificado")
            self.value_firmware.SetLabel(info.firmware or "Não identificado")
            self.value_port.SetLabel(port or "Não informada")
            self.value_connection.SetLabel("Conectado")
            status = (
                "Suporte a calibração detectado no firmware."
                if supports_status
                else "O firmware não confirmou suporte à consulta de calibração."
            )
            self.value_cal_status.SetLabel(status)
            self._update_limits(info, supports_status)
        else:
            self.value_model.SetLabel("Não identificado")
            self.value_firmware.SetLabel("Não identificado")
            self.value_port.SetLabel("Desconectado")
            self.value_connection.SetLabel("Desconectado")
            self.value_cal_status.SetLabel("Não consultado")
            self.label_limits.SetLabel("Limites do equipamento ainda não consultados.")

    def _update_limits(self, info: DeviceInfo, supports_status: bool) -> None:
        caps = self.frame.controller.capabilities
        if caps is None:
            return
        parts: list[str] = []
        if caps.min_frequency_hz is not None and caps.max_frequency_hz is not None:
            parts.append(
                f"Faixa: {caps.min_frequency_hz / 1e6:.6f} a {caps.max_frequency_hz / 1e6:.6f} MHz"
            )
        else:
            parts.append("Faixa: não identificada")
        if caps.max_points is not None and caps.max_points == caps.min_points:
            parts.append(f"pontos fixos: {caps.min_points}")
        else:
            if caps.min_points is not None:
                parts.append(f"pontos mínimos: {caps.min_points}")
            if caps.max_points is not None:
                parts.append(f"pontos máximos: {caps.max_points}")
            else:
                parts.append("pontos máximos: não confirmado")
        if not caps.validated:
            parts.append("Limites não validados com hardware real.")
        self.label_limits.SetLabel("; ".join(parts) + ".")
        self.label_limits.Wrap(760)

    # ------------------------------------------------------------------
    # Log / resultado
    # ------------------------------------------------------------------
    def _log(self, message: str, category: str = "info") -> None:
        prefix = {"erro": "ERRO: ", "aviso": "AVISO: ", "info": ""}.get(category, "")
        self.result_text.AppendText(f"{prefix}{message}\n")
        self.result_text.ShowPosition(self.result_text.GetLastPosition())

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        connected = self.frame.controller.is_connected
        for btn in (
            self.button_reset,
            self.button_open,
            self.button_short,
            self.button_load,
            self.button_thru,
            self.button_isoln,
            self.button_done,
            self.button_cal_on,
            self.button_cal_off,
            self.button_save,
            self.button_load_slot,
            self.button_apply_freq,
            self.button_assistant,
        ):
            btn.Enable(connected and not busy)
        for field in (self.field_start, self.field_stop, self.field_points, self.field_slot):
            field.Enable(connected and not busy)

    # ------------------------------------------------------------------
    # Aplicar faixa de frequência
    # ------------------------------------------------------------------
    def _on_apply_freq(self, event: wx.CommandEvent) -> None:
        if not self.frame.controller.is_connected:
            self.frame.show_error("Conecte o equipamento antes de configurar a faixa.")
            return
        try:
            start_hz = int(float(self.field_start.GetValue().strip()) * 1e6)
            stop_hz = int(float(self.field_stop.GetValue().strip()) * 1e6)
            points = int(self.field_points.GetValue().strip())
        except ValueError:
            self.frame.show_error(
                "Informe frequência inicial, fim e pontos válidos (números)."
            )
            return
        if start_hz <= 0 or stop_hz <= 0 or start_hz >= stop_hz:
            self.frame.show_error(
                "A frequência inicial deve ser maior que zero e menor que a final."
            )
            return
        if points < 2:
            self.frame.show_error("A quantidade de pontos deve ser pelo menos 2.")
            return

        self._set_busy(True)
        self._log("Aplicando faixa de frequência...")

        def work() -> None:
            try:
                response = self.frame.controller.apply_sweep_config(
                    start_hz, stop_hz, points
                )
                msg = (
                    f"Faixa aplicada no equipamento: {start_hz / 1e6:.6f} MHz a "
                    f"{stop_hz / 1e6:.6f} MHz com {points} pontos."
                )
                if response:
                    msg += f" Resposta do equipamento: {response}"
                wx.CallAfter(self._log, msg, "info")
                wx.CallAfter(self.frame.log, msg, "info")
            except Exception as exc:
                wx.CallAfter(self.frame.show_error, str(exc))
                wx.CallAfter(self.frame.log, f"Erro ao aplicar faixa: {exc}", "erro")
            finally:
                wx.CallAfter(self._set_busy, False)

        threading.Thread(target=work, daemon=True, name="vna-cal-freq").start()

    def _confirm(self, message: str, title: str) -> bool:
        """Diálogo de confirmação acessível com botões Confirmar e Cancelar."""
        dlg = wx.Dialog(self, title=title, name=title)
        sizer = wx.BoxSizer(wx.VERTICAL)
        label = wx.StaticText(dlg, label=message, name="Mensagem de confirmação")
        sizer.Add(label, 0, wx.ALL, 10)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        ok = wx.Button(dlg, wx.ID_OK, "Confirmar", name="Confirmar")
        cancel = wx.Button(dlg, wx.ID_CANCEL, "Cancelar", name="Cancelar")
        ok.SetDefault()
        ok.SetFocus()
        buttons.Add(ok, 0, wx.RIGHT, 8)
        buttons.Add(cancel, 0)
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
        dlg.SetSizerAndFit(sizer)
        dlg.CentreOnParent()
        result = dlg.ShowModal()
        dlg.Destroy()
        return result == wx.ID_OK

    # ------------------------------------------------------------------
    # Etapas de calibração com confirmação do usuário
    # ------------------------------------------------------------------
    def _run_step(self, step_key: str, controller_method: str) -> None:
        if not self.frame.controller.is_connected:
            self.frame.show_error("Conecte o equipamento antes de iniciar a calibração.")
            return
        if self._busy:
            return

        instructions = {
            "open": (
                "Conecte o padrão OPEN na Porta 1.\n"
                "O conector OPEN é o conector sem pino central.\n"
                "Pressione Confirmar para coletar o padrão OPEN."
            ),
            "short": (
                "Conecte o padrão SHORT na Porta 1.\n"
                "O conector SHORT é o conector com pino central curto-circuitado.\n"
                "Pressione Confirmar para coletar o padrão SHORT."
            ),
            "load": (
                "Conecte a carga LOAD de 50 ohms na Porta 1.\n"
                "Pressione Confirmar para coletar o padrão LOAD."
            ),
            "thru": (
                "Conecte um cabo coaxial entre a Porta 1 e a Porta 2.\n"
                "Pressione Confirmar para coletar o padrão THRU."
            ),
            "isoln": (
                "Conecte a carga LOAD de 50 ohms na Porta 2.\n"
                "Pressione Confirmar para coletar o padrão ISOLN."
            ),
        }
        message = instructions.get(step_key, f"Confirme a etapa {step_key}.")
        if not self._confirm(message, f"Calibração - {step_key.upper()}"):
            self._log(f"Etapa {step_key.upper()} cancelada pelo usuário.", "aviso")
            return

        method = getattr(self.frame.controller, controller_method)
        self._run_calibration_command(step_key.upper(), method)

    def _run_simple(self, controller_method: str, working_message: str) -> None:
        if not self.frame.controller.is_connected:
            self.frame.show_error("Conecte o equipamento antes desta operação.")
            return
        if self._busy:
            return
        method = getattr(self.frame.controller, controller_method)
        self._run_calibration_command(controller_method, method, working_message)

    def _run_calibration_command(
        self, label: str, method, working_message: str | None = None
    ) -> None:
        if working_message is None:
            working_message = f"Executando {label}..."
        self._set_busy(True)
        self._log(working_message)

        def work() -> None:
            try:
                response = method()
                wx.CallAfter(self._log, f"{label}: {response}", "info")
                wx.CallAfter(self.frame.log, f"Calibração {label}: {response}", "info")
                if label.upper() in ("OPEN", "SHORT", "LOAD", "THRU", "ISOLN"):
                    wx.CallAfter(self.frame.read_calibration_status)
            except Exception as exc:
                wx.CallAfter(self.frame.show_error, str(exc))
                wx.CallAfter(self.frame.log, f"Erro em {label}: {exc}", "erro")
            finally:
                wx.CallAfter(self._set_busy, False)

        threading.Thread(target=work, daemon=True, name=f"vna-cal-{label.lower()}").start()

    def _on_reset(self, event: wx.CommandEvent) -> None:
        if not self.frame.controller.is_connected:
            self.frame.show_error("Conecte o equipamento antes de redefinir a calibração.")
            return
        if self._busy:
            return
        if not self._confirm(
            "Esta ação apagará qualquer calibração existente no equipamento.\n"
            "Pressione Confirmar para confirmar a redefinição.",
            "Calibração - Redefinir",
        ):
            self._log("Redefinição de calibração cancelada pelo usuário.", "aviso")
            return
        self._run_calibration_command("RESET", self.frame.controller.cal_reset)

    def _on_done(self, event: wx.CommandEvent) -> None:
        if not self.frame.controller.is_connected:
            self.frame.show_error("Conecte o equipamento antes de finalizar a calibração.")
            return
        if self._busy:
            return
        if not self._confirm(
            "Isso calculará os termos de erro e habilitará a correção de calibração.\n"
            "Pressione Confirmar para finalizar a calibração (DONE).",
            "Calibração - Finalizar",
        ):
            self._log("Finalização de calibração cancelada pelo usuário.", "aviso")
            return
        self._run_calibration_command("DONE", self.frame.controller.cal_done)

    def _parse_slot(self) -> int | None:
        try:
            slot = int(self.field_slot.GetValue().strip())
        except ValueError:
            self.frame.show_error("Informe um slot de memória válido (0 a 4).")
            return None
        if not 0 <= slot <= 4:
            self.frame.show_error("O slot de memória deve estar entre 0 e 4.")
            return None
        return slot

    def _on_save(self, event: wx.CommandEvent) -> None:
        if not self.frame.controller.is_connected:
            self.frame.show_error("Conecte o equipamento antes de salvar a calibração.")
            return
        if self._busy:
            return
        slot = self._parse_slot()
        if slot is None:
            return
        if not self._confirm(
            f"Isto salvará a calibração atual na memória {slot} do equipamento.\n"
            "Pressione Confirmar para confirmar.",
            "Calibração - Salvar",
        ):
            self._log(f"Salvamento na memória {slot} cancelado pelo usuário.", "aviso")
            return
        self._run_calibration_command(f"SAVE {slot}", lambda: self.frame.controller.save_calibration(slot))

    def _on_load_slot(self, event: wx.CommandEvent) -> None:
        if not self.frame.controller.is_connected:
            self.frame.show_error("Conecte o equipamento antes de recuperar a calibração.")
            return
        if self._busy:
            return
        slot = self._parse_slot()
        if slot is None:
            return
        if not self._confirm(
            f"Isto recuperará a calibração salva na memória {slot} do equipamento.\n"
            "Pressione Confirmar para confirmar.",
            "Calibração - Recuperar",
        ):
            self._log(f"Recuperação da memória {slot} cancelada pelo usuário.", "aviso")
            return
        self._run_calibration_command(f"RECALL {slot}", lambda: self.frame.controller.load_calibration(slot))
