from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import wx

from ...domain.formatting import format_battery_reading
from ...domain.models import BatteryStatus, DeviceCapabilities, DeviceInfo

if TYPE_CHECKING:
    from ..main_frame import MainFrame


class EquipmentPanel(wx.Panel):
    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent)
        self.frame = frame
        self._port_devices: list[str] = []
        self._build()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

        box_ctrl = wx.StaticBox(self, label="Conexão USB")
        box = wx.StaticBoxSizer(box_ctrl, wx.VERTICAL)
        port_row = wx.BoxSizer(wx.HORIZONTAL)
        port_label = wx.StaticText(box_ctrl, label="Porta serial:")
        self.port_choice = wx.Choice(box_ctrl, name="Porta serial do equipamento")
        self.port_choice.SetName("Porta serial do equipamento")
        self.refresh_button = wx.Button(
            box_ctrl, label="Atualizar lista de portas", name="Atualizar lista de portas"
        )
        port_row.Add(port_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        port_row.Add(self.port_choice, 1, wx.RIGHT, 6)
        port_row.Add(self.refresh_button, 0)
        box.Add(port_row, 0, wx.EXPAND | wx.ALL, 6)

        self.simulated_check = wx.CheckBox(
            box_ctrl,
            label="Usar simulador sem hardware",
            name="Usar simulador sem hardware",
        )
        box.Add(self.simulated_check, 0, wx.ALL, 6)

        button_row = wx.BoxSizer(wx.HORIZONTAL)
        self.connect_button = wx.Button(
            box_ctrl, label="Conectar", name="Conectar ao equipamento"
        )
        self.disconnect_button = wx.Button(
            box_ctrl, label="Desconectar", name="Desconectar do equipamento"
        )
        button_row.Add(self.connect_button, 0, wx.RIGHT, 6)
        button_row.Add(self.disconnect_button, 0)
        box.Add(button_row, 0, wx.ALL, 6)
        main.Add(box, 0, wx.EXPAND | wx.ALL, 8)

        battery_box_ctrl = wx.StaticBox(self, label="Bateria do NanoVNA")
        battery_box = wx.StaticBoxSizer(battery_box_ctrl, wx.HORIZONTAL)
        self.battery_text = wx.StaticText(
            battery_box_ctrl,
            label="Bateria do NanoVNA: desconectado.",
            name="Bateria do NanoVNA: tensão e carga estimada",
        )
        self.battery_text.SetName("Bateria do NanoVNA: tensão e carga estimada")
        self.read_battery_button = wx.Button(
            battery_box_ctrl,
            label="Ler bateria",
            name="Ler bateria do NanoVNA",
        )
        self.read_battery_button.SetName("Ler bateria do NanoVNA")
        battery_box.Add(self.battery_text, 1, wx.ALIGN_CENTER_VERTICAL | wx.ALL, 6)
        battery_box.Add(self.read_battery_button, 0, wx.ALL, 6)
        main.Add(battery_box, 0, wx.EXPAND | wx.ALL, 8)

        info_box_ctrl = wx.StaticBox(self, label="Informações do equipamento")
        info_box = wx.StaticBoxSizer(info_box_ctrl, wx.VERTICAL)
        self.info_text = wx.TextCtrl(
            info_box_ctrl,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Informações do equipamento",
        )
        self.info_text.SetName("Informações do equipamento")
        self.info_text.SetMinSize((-1, 220))
        info_box.Add(self.info_text, 1, wx.EXPAND | wx.ALL, 6)
        main.Add(info_box, 1, wx.EXPAND | wx.ALL, 8)

        warning = wx.StaticText(
            self,
            label=(
                "Segurança: não conecte o NanoVNA a saída de transmissor, "
                "amplificador ou circuito energizado. Respeite os limites do fabricante."
            ),
        )
        warning.Wrap(760)
        warning.SetName("Aviso de segurança elétrica")
        main.Add(warning, 0, wx.ALL, 12)

        self.SetSizer(main)
        self.refresh_button.Bind(wx.EVT_BUTTON, self._on_refresh)
        self.connect_button.Bind(wx.EVT_BUTTON, self._on_connect)
        self.disconnect_button.Bind(wx.EVT_BUTTON, self._on_disconnect)
        self.simulated_check.Bind(wx.EVT_CHECKBOX, self._on_simulated_changed)
        self.read_battery_button.Bind(wx.EVT_BUTTON, self._on_read_battery)
        self.refresh_ports()
        self.set_connected(False)

    def refresh_ports(self) -> None:
        previous = self.selected_port()
        ports = self.frame.controller.list_ports()
        self._port_devices = [device for device, _ in ports]
        self.port_choice.Clear()
        if not ports:
            self.port_choice.Append("Nenhuma porta serial encontrada")
            self.port_choice.SetSelection(0)
        else:
            for device, description in ports:
                label = f"{device} — {description}" if description else device
                self.port_choice.Append(label)
            if previous in self._port_devices:
                self.port_choice.SetSelection(self._port_devices.index(previous))
            else:
                self.port_choice.SetSelection(0)
        self.frame.log(
            f"{len(ports)} porta(s) serial(is) encontrada(s).", "info"
        )

    def selected_port(self) -> str | None:
        index = self.port_choice.GetSelection()
        if index < 0 or index >= len(self._port_devices):
            return None
        return self._port_devices[index]

    def set_busy(self, busy: bool) -> None:
        self.connect_button.Enable(not busy)
        self.refresh_button.Enable(not busy)
        self.port_choice.Enable(not busy)
        self.simulated_check.Enable(not busy)

    def set_connected(self, connected: bool) -> None:
        self.connect_button.Enable(not connected)
        self.disconnect_button.Enable(connected)
        self.port_choice.Enable(not connected)
        self.simulated_check.Enable(not connected)
        self.read_battery_button.Enable(connected)
        if not connected:
            self.battery_text.SetLabel("Bateria do NanoVNA: desconectado.")

    def _on_read_battery(self, event: wx.CommandEvent) -> None:
        self.start_battery_read(announce_errors=True)

    def start_battery_read(self, announce_errors: bool = False) -> None:
        if not self.frame.controller.is_connected:
            self.update_battery(None)
            return
        self.read_battery_button.Enable(False)
        self.battery_text.SetLabel("Bateria do NanoVNA: consultando...")

        def work() -> None:
            try:
                status = self.frame.controller.read_battery_status()
            except Exception as exc:
                status = BatteryStatus(None, str(exc), False)
            wx.CallAfter(self._battery_read_done, status, announce_errors)

        threading.Thread(
            target=work, daemon=True, name="vna-battery"
        ).start()

    def _battery_read_done(
        self, status: BatteryStatus, announce_errors: bool
    ) -> None:
        if not self.frame.controller.is_connected:
            return
        self.read_battery_button.Enable(True)
        self.update_battery(status)
        if announce_errors and not status.supported:
            self.frame.log(
                "Bateria do NanoVNA: não disponível."
                + (f" Resposta: {status.raw}" if status.raw else ""),
                "aviso",
            )

    def update_battery(self, status: BatteryStatus | None) -> None:
        if status is None or not status.supported:
            self.battery_text.SetLabel("Bateria do NanoVNA: não disponível.")
            return
        self.battery_text.SetLabel(
            "Bateria do NanoVNA: "
            + format_battery_reading(status.voltage_mv)
            + "."
        )

    def update_device(
        self, info: DeviceInfo, capabilities: DeviceCapabilities, port: str
    ) -> None:
        lines = [
            f"Modelo: {info.model}",
            f"Firmware: {info.firmware}",
            f"Número de série: {info.serial or 'não informado'}",
            f"Porta: {port}",
        ]
        if capabilities.min_frequency_hz and capabilities.max_frequency_hz:
            lines.append(
                "Faixa detectada: "
                f"{capabilities.min_frequency_hz / 1e6:.6f} a "
                f"{capabilities.max_frequency_hz / 1e6:.6f} MHz"
            )
        else:
            lines.append("Faixa de frequência: não identificada.")
        max_points = (
            str(capabilities.max_points)
            if capabilities.max_points is not None
            else "não confirmado"
        )
        lines.append(
            f"Pontos por varredura: mínimo {capabilities.min_points}, máximo {max_points}"
        )
        lines.append(
            "Varredura pelo comando scan: "
            + ("suportada" if capabilities.supports_scan else "não detectada")
        )
        lines.append(
            "Estado de calibração consultável: "
            + ("sim" if capabilities.supports_cal_status else "não detectado")
        )
        lines.append(
            "Cartão SD (sd_list/sd_read): "
            + ("detectado" if capabilities.supports_sd_card else "não detectado")
        )
        lines.append(
            "Validação com hardware real: "
            + ("registrada" if capabilities.validated else "pendente")
        )
        if capabilities.notes:
            lines.append("Observações:")
            lines.extend(f"- {note}" for note in capabilities.notes)
        if info.info_text:
            lines.append("")
            lines.append("Resposta de identificação:")
            lines.append(info.info_text)
        self.info_text.SetValue("\n".join(lines))
        self.info_text.SetInsertionPoint(0)

    def clear_device(self) -> None:
        self.info_text.SetValue("")
        self.battery_text.SetLabel("Bateria do NanoVNA: desconectado.")

    def _on_refresh(self, event: wx.CommandEvent) -> None:
        self.refresh_ports()

    def _on_connect(self, event: wx.CommandEvent) -> None:
        simulated = self.simulated_check.GetValue()
        port = self.selected_port()
        if not simulated and not port:
            self.frame.show_error(
                "Nenhuma porta serial selecionada. Conecte o equipamento, "
                "atualize a lista ou marque a opção de simulador."
            )
            return
        self.frame.connect_device(port, simulated)

    def _on_disconnect(self, event: wx.CommandEvent) -> None:
        self.frame.disconnect_device()

    def _on_simulated_changed(self, event: wx.CommandEvent) -> None:
        simulated = self.simulated_check.GetValue()
        self.port_choice.Enable(not simulated)
        self.refresh_button.Enable(not simulated)
