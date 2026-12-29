from __future__ import annotations

from typing import TYPE_CHECKING

import wx

from ...domain.formatting import format_frequency_hz, format_timestamp
from ...domain.models import DeviceInfo
from ..util import wrap_text_for_control

if TYPE_CHECKING:
    from ..main_frame import MainFrame


class CalibrationPanel(wx.Panel):
    """Painel de calibração: toda a coleta e o salvamento ficam no assistente."""

    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent)
        self.frame = frame
        self._build()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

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

        assistant_box = wx.StaticBox(self, label="Calibração guiada")
        assistant_sizer = wx.StaticBoxSizer(assistant_box, wx.VERTICAL)
        self._assistant_help_text = (
            "Toda a calibração é feita dentro do assistente, com instruções "
            "detalhadas de qual conector usar em cada porta. O slot de "
            "memória do NanoVNA é escolhido somente na etapa final. "
            "Para usar uma calibração já salva, abra Recuperar calibração "
            "na aba Medição."
        )
        self.assistant_help = wx.StaticText(
            self, label=self._assistant_help_text
        )
        assistant_sizer.Add(self.assistant_help, 0, wx.EXPAND | wx.ALL, 8)
        self.button_assistant = wx.Button(
            self,
            label="Abrir assistente de calibração",
            name="Abrir assistente de calibração",
        )
        self.button_assistant.SetName("Abrir assistente de calibração")
        self.button_assistant.SetMinSize((280, 44))
        assistant_sizer.Add(self.button_assistant, 0, wx.ALL, 8)
        main.Add(assistant_sizer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        records_box = wx.StaticBox(self, label="Registros locais de calibração")
        records_sizer = wx.StaticBoxSizer(records_box, wx.VERTICAL)
        self.records_text = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Registros locais de calibração",
        )
        self.records_text.SetName("Registros locais de calibração")
        self.records_text.SetMinSize((100, 70))
        records_sizer.Add(self.records_text, 1, wx.EXPAND | wx.ALL, 8)
        main.Add(records_sizer, 0, wx.EXPAND | wx.ALL, 8)

        result_box = wx.StaticBox(self, label="Estado reportado pelo equipamento")
        result_sizer = wx.StaticBoxSizer(result_box, wx.VERTICAL)
        self.result_text = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Resultado da calibração",
        )
        self.result_text.SetName("Resultado da calibração")
        self.result_text.SetValue("O estado bruto reportado pelo firmware aparecerá aqui.")
        self.result_text.SetMinSize((100, 70))
        result_sizer.Add(self.result_text, 1, wx.EXPAND | wx.ALL, 8)
        main.Add(result_sizer, 1, wx.EXPAND | wx.ALL, 8)

        self.SetSizer(main)
        self.button_assistant.Bind(wx.EVT_BUTTON, self._on_open_assistant)
        self.Bind(wx.EVT_SIZE, self._on_size)
        self.set_connected(False, None)
        self.refresh_records()

    def _on_size(self, event: wx.SizeEvent) -> None:
        event.Skip()
        self.rewrap_text()

    def rewrap_text(self) -> None:
        width = max(240, self.GetClientSize().width - 48)
        key = (width, self.assistant_help.GetFont().GetPointSize())
        if getattr(self, "_wrap_key", None) == key:
            return
        self._wrap_key = key
        self.assistant_help.SetLabel(
            wrap_text_for_control(
                self.assistant_help, self._assistant_help_text, width
            )
        )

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
        self.frame.open_calibration_assistant()

    def set_connected(
        self,
        connected: bool,
        info: DeviceInfo | None,
        supports_status: bool = False,
        port: str = "",
    ) -> None:
        self.button_assistant.Enable(connected)
        if connected and info is not None:
            self.value_model.SetLabel(info.model or "Não identificado")
            self.value_firmware.SetLabel(info.firmware or "Não identificado")
            self.value_port.SetLabel(port or "Não informada")
            self.value_connection.SetLabel("Conectado")
            self.value_cal_status.SetLabel(
                "Suporte a calibração detectado no firmware."
                if supports_status
                else "O firmware não confirmou suporte à consulta de calibração."
            )
        else:
            self.value_model.SetLabel("Não identificado")
            self.value_firmware.SetLabel("Não identificado")
            self.value_port.SetLabel("Desconectado")
            self.value_connection.SetLabel("Desconectado")
            self.value_cal_status.SetLabel("Não consultado")
