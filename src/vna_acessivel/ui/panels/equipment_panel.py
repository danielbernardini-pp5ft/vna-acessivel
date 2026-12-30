from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import wx

from ...devices.serial_ports import normalize_serial_port, serial_port_error
from ...domain.formatting import format_battery_reading
from ...domain.models import BatteryStatus, DeviceCapabilities, DeviceInfo

if TYPE_CHECKING:
    from ..main_frame import MainFrame


class EquipmentPanel(wx.Panel):
    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent)
        self.frame = frame
        self._port_devices: list[str] = []
        self._port_labels: list[str] = []
        self._port_descriptions: list[str] = []
        self._updating_ports = False
        self._manual_port_text: str | None = None
        self._build()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

        box_ctrl = wx.StaticBox(self, label="Conexão USB")
        box = wx.StaticBoxSizer(box_ctrl, wx.VERTICAL)
        port_row = wx.BoxSizer(wx.HORIZONTAL)
        port_label = wx.StaticText(box_ctrl, label="Porta serial:")
        self.port_choice = wx.ComboBox(
            box_ctrl,
            value="",
            style=wx.CB_DROPDOWN | wx.TE_PROCESS_ENTER,
            name="Porta serial do equipamento",
        )
        self.port_choice.SetName("Porta serial do equipamento")
        self.refresh_button = wx.Button(
            box_ctrl, label="Atualizar lista de portas", name="Atualizar lista de portas"
        )
        port_row.Add(port_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        port_row.Add(self.port_choice, 1, wx.RIGHT, 6)
        port_row.Add(self.refresh_button, 0)
        box.Add(port_row, 0, wx.EXPAND | wx.ALL, 6)
        self.port_hint = wx.StaticText(box_ctrl, label="")
        self.port_hint.SetName("Ajuda da porta serial")
        box.Add(self.port_hint, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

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
        self.port_choice.Bind(wx.EVT_TEXT, self._on_port_text)
        self.port_choice.Bind(wx.EVT_COMBOBOX, self._on_port_text)
        self.port_choice.Bind(wx.EVT_TEXT_ENTER, self._on_port_enter)
        self.refresh_ports()
        self.set_connected(False)
        self._port_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._on_port_timer, self._port_timer)
        self.Bind(wx.EVT_WINDOW_DESTROY, self._on_port_destroy)
        self._port_timer.Start(2500)

    def _update_port_hint(self) -> None:
        text = self.port_choice.GetValue().strip()
        port = self.selected_port()
        if port is not None:
            index = self._port_devices.index(port) if port in self._port_devices else -1
            if index >= 0:
                description = self._port_descriptions[index]
                if description:
                    self.port_hint.SetLabel(
                        f"Porta detectada: {port} — {description}. "
                        "Escolha na lista ou digite outra porta, se necessário."
                    )
                else:
                    self.port_hint.SetLabel(
                        f"Porta detectada: {port}. "
                        "Escolha na lista ou digite outra porta, se necessário."
                    )
                return
            self.port_hint.SetLabel(
                f"Porta digitada manualmente: {port}. "
                "Use Atualizar lista de portas para procurar novamente."
            )
            return
        if text:
            self.port_hint.SetLabel(
                "Porta inválida. Digite um nome como COM5 ou escolha uma porta da lista."
            )
        elif self._port_devices:
            self.port_hint.SetLabel(
                "Escolha uma porta na lista ou digite o nome, por exemplo COM5."
            )
        else:
            self.port_hint.SetLabel(
                "Nenhuma porta detectada. Verifique o cabo USB, a alimentação do "
                "NanoVNA e o driver no Gerenciador de Dispositivos. Você também pode "
                "digitar a porta manualmente, por exemplo COM5, ou usar Atualizar "
                "lista de portas."
            )

    def _list_ports(self, report_errors: bool) -> list[tuple[str, str]]:
        method = self.frame.controller.list_ports
        try:
            return method(report_errors=report_errors)
        except TypeError:
            # Compatibilidade com listas de portas substituídas em testes.
            return method()

    def refresh_ports(self, announce: bool = True) -> None:
        ports = self._list_ports(report_errors=True)
        self._apply_ports(ports, announce=announce)

    def _on_port_timer(self, event: wx.TimerEvent) -> None:
        if self._updating_ports:
            return
        try:
            ports = self._list_ports(report_errors=False)
            current = list(zip(self._port_devices, self._port_descriptions))
            if ports == current:
                return
            self._apply_ports(ports, announce=True)
        except Exception:
            pass

    def _on_port_destroy(self, event: wx.WindowDestroyEvent) -> None:
        try:
            self._port_timer.Stop()
        except Exception:
            pass
        event.Skip()

    def _apply_ports(
        self, ports: list[tuple[str, str]], announce: bool = True
    ) -> None:
        previous_device = self.selected_port()
        manual_text = self._manual_port_text
        manual_device = normalize_serial_port(manual_text) if manual_text else None
        self._port_devices = [device for device, _ in ports]
        self._port_descriptions = [description for _, description in ports]
        labels = [
            f"{device} — {description}" if description else device
            for device, description in ports
        ]
        self._port_labels = labels
        target_label = ""
        if previous_device in self._port_devices:
            target_label = labels[self._port_devices.index(previous_device)]
        elif manual_device:
            target_label = manual_device
        elif manual_text:
            target_label = manual_text
        elif labels:
            target_label = labels[0]
        self._updating_ports = True
        try:
            self.port_choice.Clear()
            for label in labels:
                self.port_choice.Append(label)
            self.port_choice.SetValue(target_label)
        finally:
            self._updating_ports = False
        self._update_port_hint()
        if not announce:
            return
        if ports:
            described = "; ".join(
                f"{device} ({description})" if description else device
                for device, description in ports
            )
            self.frame.log(
                f"{len(ports)} porta(s) serial(is) encontrada(s): {described}.",
                "info",
            )
        else:
            self.frame.log("Nenhuma porta serial encontrada.", "aviso")

    def _on_port_text(self, event: wx.CommandEvent) -> None:
        if self._updating_ports:
            return
        text = self.port_choice.GetValue().strip()
        self._manual_port_text = self.selected_port() or text or None
        self._update_port_hint()

    def _on_port_enter(self, event: wx.CommandEvent) -> None:
        self._on_connect(event)

    def selected_port(self) -> str | None:
        text = self.port_choice.GetValue().strip()
        if not text:
            return None
        for label, device in zip(self._port_labels, self._port_devices):
            if text == label:
                return device
        return normalize_serial_port(text)

    def set_busy(self, busy: bool) -> None:
        self.connect_button.Enable(not busy)
        self.refresh_button.Enable(not busy)
        self.port_choice.Enable(not busy)
        self.simulated_check.Enable(not busy)

    def set_connected(self, connected: bool) -> None:
        self.connect_button.Enable(not connected)
        self.disconnect_button.Enable(connected)
        self.port_choice.Enable(not connected)
        self.refresh_button.Enable(not connected)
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
        if (
            capabilities.max_points is not None
            and capabilities.max_points == capabilities.min_points
        ):
            lines.append(
                "Pontos por varredura: quantidade fixa de "
                f"{capabilities.min_points}"
            )
        else:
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
            "Pontos configuráveis no comando sweep: "
            + ("sim" if capabilities.supports_sweep_points else "não (pontos fixos)")
        )
        lines.append(
            "Medição S21 disponível: "
            + ("sim" if capabilities.supports_s21 else "não detectada")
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
        if not simulated:
            self.refresh_ports(announce=False)
        port = self.selected_port()
        if not simulated and not port:
            self.frame.show_error(
                serial_port_error(self.port_choice.GetValue())
            )
            self.port_choice.SetFocus()
            return
        self.frame.connect_device(port, simulated)

    def _on_disconnect(self, event: wx.CommandEvent) -> None:
        self.frame.disconnect_device()

    def _on_simulated_changed(self, event: wx.CommandEvent) -> None:
        simulated = self.simulated_check.GetValue()
        enabled = not simulated
        self.port_choice.Enable(enabled)
        self.refresh_button.Enable(enabled)
