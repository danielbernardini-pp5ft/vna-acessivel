from __future__ import annotations

from typing import TYPE_CHECKING

import wx

from ...domain.formatting import format_fm_channel
from ...domain.frequency_profiles import (
    CHANNEL_FIRST,
    CHANNEL_LAST,
    all_profiles,
    fm_channel_frequency_hz,
)
from ...domain.models import DeviceCapabilities, SweepConfig
from ..util import format_mhz, parse_mhz

if TYPE_CHECKING:
    from ..main_frame import MainFrame


class MeasurementPanel(wx.Panel):
    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent)
        self.frame = frame
        self._profiles = all_profiles()
        self._scanning = False
        self._build()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

        profile_box_ctrl = wx.StaticBox(self, label="Perfil de faixa")
        profile_box = wx.StaticBoxSizer(profile_box_ctrl, wx.HORIZONTAL)
        profile_label = wx.StaticText(profile_box_ctrl, label="Perfil:")
        self.profile_choice = wx.Choice(
            profile_box_ctrl, name="Perfil de faixa de varredura"
        )
        self.profile_choice.SetName("Perfil de faixa de varredura")
        self.profile_choice.Append("Personalizado")
        for profile in self._profiles:
            self.profile_choice.Append(profile.name)
        self.profile_choice.SetSelection(0)
        profile_box.Add(profile_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        profile_box.Add(self.profile_choice, 1, wx.EXPAND)
        main.Add(profile_box, 0, wx.EXPAND | wx.ALL, 8)

        form_box_ctrl = wx.StaticBox(self, label="Parâmetros da varredura")
        form_box = wx.StaticBoxSizer(form_box_ctrl, wx.VERTICAL)
        grid = wx.FlexGridSizer(cols=4, vgap=8, hgap=8)
        grid.AddGrowableCol(1, 1)
        grid.AddGrowableCol(3, 1)

        self.start_field = self._add_field(
            form_box_ctrl, grid, "Início (MHz):", "Frequência inicial em MHz"
        )
        self.stop_field = self._add_field(
            form_box_ctrl, grid, "Fim (MHz):", "Frequência final em MHz"
        )
        self.center_field = self._add_field(
            form_box_ctrl, grid, "Centro (MHz):", "Frequência central em MHz"
        )
        self.span_field = self._add_field(
            form_box_ctrl, grid, "Span (MHz):", "Span em MHz"
        )

        points_label = wx.StaticText(form_box_ctrl, label="Pontos:")
        self.points_spin = wx.SpinCtrl(
            form_box_ctrl,
            min=2,
            max=1001,
            initial=101,
            name="Quantidade de pontos da varredura",
        )
        self.points_spin.SetName("Quantidade de pontos da varredura")
        grid.Add(points_label, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.points_spin, 1, wx.EXPAND)

        self.apply_center_button = wx.Button(
            form_box_ctrl,
            label="Aplicar centro e span",
            name="Aplicar centro e span à faixa",
        )
        grid.Add(self.apply_center_button, 0)
        form_box.Add(grid, 0, wx.EXPAND | wx.ALL, 6)

        limits_row = wx.BoxSizer(wx.HORIZONTAL)
        self.limits_text = wx.StaticText(
            form_box_ctrl,
            label="Limites do equipamento ainda não consultados.",
            name="Limites detectados do equipamento",
        )
        limits_row.Add(self.limits_text, 1, wx.ALIGN_CENTER_VERTICAL)
        form_box.Add(limits_row, 0, wx.EXPAND | wx.ALL, 6)
        main.Add(form_box, 0, wx.EXPAND | wx.ALL, 8)

        channel_box_ctrl = wx.StaticBox(self, label="Canal de FM")
        channel_box = wx.StaticBoxSizer(channel_box_ctrl, wx.VERTICAL)
        channel_row = wx.BoxSizer(wx.HORIZONTAL)
        channel_label = wx.StaticText(channel_box_ctrl, label="Canal (141 a 300):")
        self.channel_spin = wx.SpinCtrl(
            channel_box_ctrl,
            min=CHANNEL_FIRST,
            max=CHANNEL_LAST,
            initial=198,
            name="Número do canal de FM",
        )
        self.channel_spin.SetName("Número do canal de FM")
        self.channel_info = wx.StaticText(
            channel_box_ctrl, label=format_fm_channel(198)
        )
        self.channel_info.SetName("Descrição do canal de FM")
        self.use_channel_button = wx.Button(
            channel_box_ctrl,
            label="Usar canal como faixa",
            name="Usar canal de FM como faixa",
        )
        channel_row.Add(channel_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        channel_row.Add(self.channel_spin, 0, wx.RIGHT, 8)
        channel_row.Add(self.channel_info, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        channel_row.Add(self.use_channel_button, 0)
        channel_box.Add(channel_row, 0, wx.EXPAND | wx.ALL, 6)
        main.Add(channel_box, 0, wx.EXPAND | wx.ALL, 8)

        action_row = wx.BoxSizer(wx.HORIZONTAL)
        self.start_button = wx.Button(
            self, label="Iniciar varredura (F5)", name="Iniciar varredura"
        )
        self.cancel_button = wx.Button(
            self, label="Cancelar (Esc)", name="Cancelar varredura"
        )
        self.cancel_button.Enable(False)
        self.start_button.Enable(False)
        action_row.Add(self.start_button, 0, wx.RIGHT, 8)
        action_row.Add(self.cancel_button, 0)
        main.Add(action_row, 0, wx.ALL, 12)

        self.status_text = wx.StaticText(
            self,
            label="Pronto. Conecte o equipamento e configure uma faixa.",
            name="Estado da varredura",
        )
        self.status_text.SetName("Estado da varredura")
        main.Add(self.status_text, 0, wx.ALL, 12)

        note = wx.StaticText(
            self,
            label=(
                "O perfil de canal FM é uma conveniência de navegação; ele não "
                "impõe passo de 200 kHz a outras varreduras de antena."
            ),
        )
        note.Wrap(760)
        main.Add(note, 0, wx.ALL, 12)

        self.SetSizer(main)

        self.profile_choice.Bind(wx.EVT_CHOICE, self._on_profile)
        self.apply_center_button.Bind(wx.EVT_BUTTON, self._on_apply_center)
        self.channel_spin.Bind(wx.EVT_SPINCTRL, self._on_channel_changed)
        self.use_channel_button.Bind(wx.EVT_BUTTON, self._on_use_channel)
        self.start_button.Bind(wx.EVT_BUTTON, self._on_start)
        self.cancel_button.Bind(wx.EVT_BUTTON, self._on_cancel)

        self._set_default_range(76_000_000, 108_000_000)

    def _add_field(
        self, parent: wx.Window, grid: wx.FlexGridSizer, label: str, name: str
    ) -> wx.TextCtrl:
        text = wx.StaticText(parent, label=label)
        field = wx.TextCtrl(parent, name=name)
        field.SetName(name)
        grid.Add(text, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(field, 1, wx.EXPAND)
        return field

    def _set_default_range(self, start_hz: int, stop_hz: int) -> None:
        self.start_field.SetValue(format_mhz(start_hz))
        self.stop_field.SetValue(format_mhz(stop_hz))
        self.center_field.SetValue(format_mhz((start_hz + stop_hz) // 2))
        self.span_field.SetValue(format_mhz(stop_hz - start_hz))

    def _on_profile(self, event: wx.CommandEvent) -> None:
        index = self.profile_choice.GetSelection()
        if index <= 0:
            return
        profile = self._profiles[index - 1]
        self._set_default_range(profile.start_hz, profile.stop_hz)
        self.frame.log(f"Perfil selecionado: {profile.name}.", "info")

    def _on_apply_center(self, event: wx.CommandEvent) -> None:
        try:
            center_hz = parse_mhz(self.center_field.GetValue(), "o centro")
            span_hz = parse_mhz(self.span_field.GetValue(), "o span")
            start_hz = center_hz - span_hz // 2
            stop_hz = center_hz + span_hz // 2
            if start_hz <= 0 or start_hz >= stop_hz:
                raise ValueError("Centro e span resultam em faixa inválida.")
        except ValueError as exc:
            self.frame.show_error(str(exc))
            return
        self.start_field.SetValue(format_mhz(start_hz))
        self.stop_field.SetValue(format_mhz(stop_hz))
        self.profile_choice.SetSelection(0)
        self.frame.log(
            f"Faixa definida por centro e span: {start_hz / 1e6:.6f} a "
            f"{stop_hz / 1e6:.6f} MHz.",
            "info",
        )

    def _on_channel_changed(self, event: wx.CommandEvent) -> None:
        number = self.channel_spin.GetValue()
        try:
            self.channel_info.SetLabel(format_fm_channel(number))
        except ValueError as exc:
            self.channel_info.SetLabel(str(exc))

    def _on_use_channel(self, event: wx.CommandEvent) -> None:
        number = self.channel_spin.GetValue()
        try:
            center_hz = fm_channel_frequency_hz(number)
        except ValueError as exc:
            self.frame.show_error(str(exc))
            return
        span_hz = 200_000
        start_hz = center_hz - span_hz // 2
        stop_hz = center_hz + span_hz // 2
        self.start_field.SetValue(format_mhz(start_hz))
        self.stop_field.SetValue(format_mhz(stop_hz))
        self.center_field.SetValue(format_mhz(center_hz))
        self.span_field.SetValue(format_mhz(span_hz))
        self.profile_choice.SetSelection(0)
        self.frame.log(
            f"Canal {number} aplicado: {center_hz / 1e6:.6f} MHz, "
            "span de 200 kHz.",
            "info",
        )

    def _on_start(self, event: wx.CommandEvent) -> None:
        if self._scanning:
            return
        try:
            config = self.build_config()
        except ValueError as exc:
            self.frame.show_error(str(exc))
            return
        self.frame.start_scan(config)

    def _on_cancel(self, event: wx.CommandEvent) -> None:
        self.frame.cancel_scan()

    def build_config(self) -> SweepConfig:
        start_hz = parse_mhz(self.start_field.GetValue(), "a frequência inicial")
        stop_hz = parse_mhz(self.stop_field.GetValue(), "a frequência final")
        points = self.points_spin.GetValue()
        return SweepConfig(start_hz=start_hz, stop_hz=stop_hz, points=points)

    def update_capabilities(self, capabilities: DeviceCapabilities) -> None:
        if capabilities.min_frequency_hz and capabilities.max_frequency_hz:
            text = (
                "Faixa do equipamento: "
                f"{capabilities.min_frequency_hz / 1e6:.6f} a "
                f"{capabilities.max_frequency_hz / 1e6:.6f} MHz; "
            )
        else:
            text = "Faixa do equipamento não identificada; "
        if capabilities.max_points is not None:
            if capabilities.max_points == capabilities.min_points:
                text += f"quantidade fixa de {capabilities.max_points} pontos."
            else:
                text += (
                    f"pontos de {capabilities.min_points} a {capabilities.max_points}."
                )
            self.points_spin.SetRange(
                capabilities.min_points, capabilities.max_points
            )
            if capabilities.max_points == capabilities.min_points:
                self.points_spin.SetValue(capabilities.max_points)
        else:
            text += (
                f"pontos a partir de {capabilities.min_points}; máximo não confirmado."
            )
            self.points_spin.SetRange(2, 1001)
        if not capabilities.validated:
            text += " Limites não validados com hardware real."
        self.limits_text.SetLabel(text)
        self.limits_text.Wrap(760)

    def reset_capabilities(self) -> None:
        self.limits_text.SetLabel("Limites do equipamento ainda não consultados.")
        self.points_spin.SetRange(2, 1001)

    def set_scanning(self, scanning: bool) -> None:
        self._scanning = scanning
        self.start_button.Enable(not scanning)
        self.cancel_button.Enable(scanning)
        self.start_button.SetLabel(
            "Varredura em andamento..." if scanning else "Iniciar varredura (F5)"
        )

    def set_status(self, text: str) -> None:
        self.status_text.SetLabel(text)

    def set_connected(self, connected: bool) -> None:
        self.start_button.Enable(connected and not self._scanning)
        if not connected:
            self.set_status("Desconectado. Conecte o equipamento para medir.")
