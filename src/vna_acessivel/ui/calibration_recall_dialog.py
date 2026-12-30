from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import wx

from ..domain.formatting import format_frequency_hz, format_timestamp
from .util import apply_display_to_window, wrap_text_for_control

if TYPE_CHECKING:
    from .main_frame import MainFrame


class CalibrationRecallDialog(wx.Dialog):
    """Diálogo acessível para recuperar uma calibração salva no NanoVNA."""

    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(
            parent,
            title="Recuperar calibração",
            name="Recuperar calibração",
            size=(660, 560),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.frame = frame
        self._busy = False
        self._closing = False
        self.last_message = ""
        self._equipment_raw_text = "Equipamento: desconectado."
        self._records_by_slot: dict[int, object] = {}
        self._build()
        apply_display_to_window(self, frame.settings)
        self._rewrap_help()
        self.Bind(wx.EVT_SIZE, self._on_size)
        self.SetMinSize((520, 460))
        self.CentreOnParent()
        self._load_records()
        self.refresh_equipment()
        self.update_record_text()
        self.update_controls()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

        self.equipment_text = wx.StaticText(
            self,
            label="Equipamento: desconectado.",
            name="Equipamento da recuperação de calibração",
        )
        main.Add(self.equipment_text, 0, wx.EXPAND | wx.ALL, 10)

        self._help_raw_text = (
            "Escolha o slot de 0 a 4 onde a calibração foi salva na memória "
            "do NanoVNA. Ao recuperar, a calibração ativa atual será "
            "substituída pela calibração desse slot."
        )
        self.help_text = wx.StaticText(self, label=self._help_raw_text)
        main.Add(self.help_text, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        slot_row = wx.BoxSizer(wx.HORIZONTAL)
        slot_label = wx.StaticText(self, label="Slot no NanoVNA (0 a 4):")
        self.slot_spin = wx.SpinCtrl(
            self,
            min=0,
            max=4,
            initial=0,
            name="Slot de calibração salva no NanoVNA",
        )
        self.slot_spin.SetName("Slot de calibração salva no NanoVNA")
        slot_row.Add(slot_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        slot_row.Add(self.slot_spin, 0, wx.ALIGN_CENTER_VERTICAL)
        main.Add(slot_row, 0, wx.ALL, 10)

        record_label = wx.StaticText(
            self, label="Registro local deste slot:"
        )
        main.Add(record_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)
        self.record_text = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Registro local do slot selecionado",
        )
        self.record_text.SetName("Registro local do slot selecionado")
        self.record_text.SetMinSize((100, 80))
        main.Add(self.record_text, 0, wx.EXPAND | wx.ALL, 10)

        status_label = wx.StaticText(self, label="Status da recuperação:")
        main.Add(status_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)
        self.status_text = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Status da recuperação de calibração",
        )
        self.status_text.SetName("Status da recuperação de calibração")
        self.status_text.SetMinSize((100, 90))
        main.Add(self.status_text, 1, wx.EXPAND | wx.ALL, 10)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.recall_button = wx.Button(
            self,
            label="Recuperar do NanoVNA",
            name="Recuperar calibração do slot selecionado",
        )
        self.recall_button.SetName("Recuperar calibração do slot selecionado")
        self.recall_button.SetMinSize((220, 44))
        self.close_button = wx.Button(
            self,
            wx.ID_CANCEL,
            "Fechar",
            name="Fechar recuperação de calibração",
        )
        self.close_button.SetName("Fechar recuperação de calibração")
        buttons.Add(self.recall_button, 0, wx.RIGHT, 10)
        buttons.Add(self.close_button, 0)
        main.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 10)

        self.SetSizer(main)
        self.slot_spin.Bind(wx.EVT_SPINCTRL, self._on_slot_changed)
        self.recall_button.Bind(wx.EVT_BUTTON, self._on_recall)
        self.close_button.Bind(wx.EVT_BUTTON, self._on_close)
        self.Bind(wx.EVT_CLOSE, self._on_close_event)

    def _on_size(self, event: wx.SizeEvent) -> None:
        event.Skip()
        self._rewrap_help()

    def _rewrap_help(self) -> None:
        if not hasattr(self, "help_text"):
            return
        width = max(240, self.GetClientSize().width - 48)
        equipment_width = max(240, self.GetClientSize().width - 32)
        key = (
            width,
            equipment_width,
            self.help_text.GetFont().GetPointSize(),
            self._help_raw_text,
            self._equipment_raw_text,
        )
        if getattr(self, "_help_wrap_key", None) == key:
            return
        self._help_wrap_key = key
        self.help_text.SetLabel(
            wrap_text_for_control(
                self.help_text, self._help_raw_text, width
            )
        )
        self.equipment_text.SetLabel(
            wrap_text_for_control(
                self.equipment_text, self._equipment_raw_text, equipment_width
            )
        )

    def refresh_equipment(self) -> None:
        controller = self.frame.controller
        info = controller.device_info
        if controller.is_connected and info is not None:
            port = controller.connected_port or "não informada"
            self._equipment_raw_text = (
                f"Equipamento: {info.model}; firmware {info.firmware}; "
                f"porta {port}; conectado."
            )
        else:
            self._equipment_raw_text = "Equipamento: desconectado."
        self._help_wrap_key = None
        self._rewrap_help()

    def _load_records(self) -> None:
        try:
            records = self.frame.controller.load_calibration_slots()
        except Exception:
            records = []
        self._records_by_slot = {record.slot: record for record in records}

    def update_record_text(self) -> None:
        slot = int(self.slot_spin.GetValue())
        record = self._records_by_slot.get(slot)
        if record is None:
            self.record_text.SetValue(
                f"Nenhum registro local para o slot {slot}. A calibração ainda "
                "pode existir na memória do NanoVNA; recuperar consulta o "
                "aparelho."
            )
        else:
            self.record_text.SetValue(
                f"Slot {record.slot}: {record.name} — "
                f"{format_frequency_hz(record.start_hz)} a "
                f"{format_frequency_hz(record.stop_hz)}, "
                f"{record.points} pontos, salvo em "
                f"{format_timestamp(record.saved_at)}."
            )
        self.record_text.SetInsertionPoint(0)

    def update_controls(self) -> None:
        connected = self.frame.controller.is_connected
        self.slot_spin.Enable(connected and not self._busy and not self._closing)
        self.recall_button.Enable(
            connected and not self._busy and not self._closing
        )
        self.close_button.Enable(not self._busy and not self._closing)

    def _on_slot_changed(self, event: wx.CommandEvent) -> None:
        self.update_record_text()
        event.Skip()

    def _confirm(self, title: str, message: str) -> bool:
        dialog = wx.Dialog(
            self,
            title=title,
            name=title,
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        sizer = wx.BoxSizer(wx.VERTICAL)
        label = wx.StaticText(
            dialog, label=message, name="Mensagem de confirmação da recuperação"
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

    def _on_recall(self, event: wx.CommandEvent) -> None:
        if self._busy or self._closing:
            return
        controller = self.frame.controller
        if not controller.is_connected:
            self.frame.show_error(
                "Conecte o equipamento antes de recuperar a calibração."
            )
            return
        slot = int(self.slot_spin.GetValue())
        message = (
            f"Isto recuperará a calibração salva na memória {slot} do "
            "equipamento.\nA calibração ativa atual será substituída.\n"
            "Pressione Confirmar para recuperar."
        )
        if not self._confirm("Calibração - Recuperar", message):
            self.frame.log(
                f"Recuperação da memória {slot} cancelada pelo usuário.",
                "aviso",
            )
            return
        self._busy = True
        self.status_text.SetValue(
            f"Recuperando calibração do slot {slot} do NanoVNA..."
        )
        self.update_controls()
        self.frame.log(
            f"Recuperando calibração do slot {slot} do NanoVNA...", "info"
        )

        def work() -> None:
            try:
                response = controller.load_calibration(slot)
            except Exception as exc:
                wx.CallAfter(self._done, slot, None, str(exc))
            else:
                wx.CallAfter(self._done, slot, response, None)

        threading.Thread(
            target=work, daemon=True, name="vna-cal-recall"
        ).start()

    def _done(
        self, slot: int, response: str | None, error: str | None
    ) -> None:
        if self._closing:
            return
        self._busy = False
        if error is not None:
            message = f"Erro ao recuperar a calibração do slot {slot}: {error}"
            self.status_text.SetValue(message)
            self.frame.log(message, "erro")
            try:
                self.frame.report_error(
                    "calibration_error", "ui.calibration_recall", message
                )
            except Exception:
                pass
        else:
            message = f"Calibração recuperada do slot {slot}."
            if response and response.strip():
                message += f" Resposta do NanoVNA: {response.strip()}"
            self.last_message = message
            self.status_text.SetValue(message)
            self.frame.log(message, "info")
            self.frame.calibration_panel.set_result(message)
        self.status_text.SetInsertionPoint(0)
        self.refresh_equipment()
        self.update_controls()
        self.status_text.SetFocus()

    def _close_dialog(self) -> None:
        if self._busy:
            return
        self._closing = True
        if self.IsModal():
            self.EndModal(wx.ID_CANCEL)
        else:
            self.Destroy()

    def _on_close(self, event: wx.CommandEvent) -> None:
        self._close_dialog()

    def _on_close_event(self, event: wx.CloseEvent) -> None:
        if self._busy:
            event.Veto()
            return
        self._closing = True
        if self.IsModal():
            self.EndModal(wx.ID_CANCEL)
        else:
            self.Destroy()
