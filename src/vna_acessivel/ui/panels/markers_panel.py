from __future__ import annotations

from typing import TYPE_CHECKING

import wx

from ...domain.formatting import format_frequency_hz, format_marker
from ...domain.models import Measurement, Marker
from ..util import copy_text, format_mhz, parse_mhz

if TYPE_CHECKING:
    from ..main_frame import MainFrame


class MarkersPanel(wx.Panel):
    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent)
        self.frame = frame
        self.measurement: Measurement | None = None
        self.markers: list[Marker] = []
        self._build()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

        instruction = wx.StaticText(
            self,
            label=(
                "Marcadores guardam frequências de interesse. Use Ctrl+M para "
                "criar no ponto selecionado ou informe uma frequência em MHz."
            ),
        )
        instruction.Wrap(760)
        main.Add(instruction, 0, wx.ALL, 8)

        self.marker_list = wx.ListBox(
            self, name="Lista de marcadores"
        )
        self.marker_list.SetName("Lista de marcadores")
        main.Add(self.marker_list, 1, wx.EXPAND | wx.ALL, 8)

        details_box_ctrl = wx.StaticBox(self, label="Marcador selecionado")
        details_box = wx.StaticBoxSizer(details_box_ctrl, wx.VERTICAL)
        self.detail_text = wx.TextCtrl(
            details_box_ctrl,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Detalhes do marcador selecionado",
        )
        self.detail_text.SetName("Detalhes do marcador selecionado")
        self.detail_text.SetMinSize((-1, 110))
        details_box.Add(self.detail_text, 1, wx.EXPAND | wx.ALL, 6)
        main.Add(details_box, 0, wx.EXPAND | wx.ALL, 8)

        freq_box_ctrl = wx.StaticBox(self, label="Criar marcador por frequência")
        freq_box = wx.StaticBoxSizer(freq_box_ctrl, wx.HORIZONTAL)
        freq_label = wx.StaticText(freq_box_ctrl, label="Frequência (MHz):")
        self.frequency_field = wx.TextCtrl(
            freq_box_ctrl, name="Frequência do novo marcador em MHz"
        )
        self.frequency_field.SetName("Frequência do novo marcador em MHz")
        self.interpolate_check = wx.CheckBox(
            freq_box_ctrl,
            label="Interpolar quando não houver ponto exato",
            name="Interpolar marcador",
        )
        self.create_freq_button = wx.Button(
            freq_box_ctrl,
            label="Criar marcador pela frequência",
            name="Criar marcador pela frequência",
        )
        freq_box.Add(freq_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        freq_box.Add(self.frequency_field, 0, wx.RIGHT, 8)
        freq_box.Add(self.interpolate_check, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        freq_box.Add(self.create_freq_button, 0)
        main.Add(freq_box, 0, wx.EXPAND | wx.ALL, 8)

        button_row = wx.BoxSizer(wx.HORIZONTAL)
        self.create_selected_button = wx.Button(
            self, label="Criar no ponto selecionado (Ctrl+M)", name="Criar marcador no ponto selecionado"
        )
        self.goto_button = wx.Button(self, label="Ir para o marcador", name="Ir para o marcador")
        self.rename_button = wx.Button(self, label="Renomear", name="Renomear marcador")
        self.remove_button = wx.Button(self, label="Excluir", name="Excluir marcador")
        self.copy_button = wx.Button(self, label="Copiar detalhes", name="Copiar detalhes do marcador")
        for button in (
            self.create_selected_button,
            self.goto_button,
            self.rename_button,
            self.remove_button,
            self.copy_button,
        ):
            button_row.Add(button, 0, wx.RIGHT, 6)
        main.Add(button_row, 0, wx.ALL, 8)

        self.SetSizer(main)

        self.marker_list.Bind(wx.EVT_LISTBOX, self._on_select)
        self.marker_list.Bind(wx.EVT_LISTBOX_DCLICK, self._on_goto)
        self.create_freq_button.Bind(wx.EVT_BUTTON, self._on_create_frequency)
        self.create_selected_button.Bind(wx.EVT_BUTTON, self._on_create_selected)
        self.goto_button.Bind(wx.EVT_BUTTON, self._on_goto)
        self.rename_button.Bind(wx.EVT_BUTTON, self._on_rename)
        self.remove_button.Bind(wx.EVT_BUTTON, self._on_remove)
        self.copy_button.Bind(wx.EVT_BUTTON, self._on_copy)
        self._update_buttons()

    def set_measurement(self, measurement: Measurement | None) -> None:
        self.measurement = measurement
        if measurement is not None and measurement.points:
            self.frequency_field.SetValue(
                format_mhz(measurement.config.center_hz)
            )
        self.update_markers()

    def update_markers(self) -> None:
        selected_id = self._selected_marker_id()
        self.markers = list(self.frame.controller.markers)
        self.marker_list.Clear()
        for marker in self.markers:
            self.marker_list.Append(
                f"{marker.id}: {marker.name} — {format_frequency_hz(marker.frequency_hz)}"
            )
        if self.markers:
            index = next(
                (
                    index
                    for index, marker in enumerate(self.markers)
                    if marker.id == selected_id
                ),
                0,
            )
            self.marker_list.SetSelection(index)
            self._show_marker(self.markers[index])
        else:
            self.detail_text.SetValue(
                "Nenhum marcador criado nesta medição."
                if self.measurement is not None
                else "Carregue ou faça uma medição para criar marcadores."
            )
        self._update_buttons()

    def focus_list(self) -> None:
        self.marker_list.SetFocus()
        if not self.markers:
            self.frame.log(
                "Não há marcadores. Use Ctrl+M na aba Resultados para criar.", "info"
            )

    def selected_marker(self) -> Marker | None:
        index = self.marker_list.GetSelection()
        if index < 0 or index >= len(self.markers):
            return None
        return self.markers[index]

    def _selected_marker_id(self) -> int | None:
        marker = self.selected_marker()
        return marker.id if marker else None

    def _show_marker(self, marker: Marker) -> None:
        if self.measurement is None:
            self.detail_text.SetValue("Marcador sem medição associada.")
            return
        self.detail_text.SetValue(
            format_marker(marker, self.measurement, self.frame.settings.decimal_places)
        )
        self.detail_text.SetInsertionPoint(0)

    def _update_buttons(self) -> None:
        has_marker = bool(self.markers)
        has_measurement = self.measurement is not None
        self.create_selected_button.Enable(has_measurement)
        self.create_freq_button.Enable(has_measurement)
        for button in (
            self.goto_button,
            self.rename_button,
            self.remove_button,
            self.copy_button,
        ):
            button.Enable(has_marker)

    def _on_select(self, event: wx.CommandEvent) -> None:
        marker = self.selected_marker()
        if marker is not None:
            self._show_marker(marker)

    def _on_create_selected(self, event: wx.CommandEvent) -> None:
        self.frame.create_marker_at_selected()

    def _on_create_frequency(self, event: wx.CommandEvent) -> None:
        try:
            frequency_hz = parse_mhz(
                self.frequency_field.GetValue(), "a frequência do marcador"
            )
        except ValueError as exc:
            self.frame.show_error(str(exc))
            return
        self.frame.create_marker_from_frequency(
            frequency_hz, self.interpolate_check.GetValue()
        )

    def _on_goto(self, event: wx.CommandEvent) -> None:
        marker = self.selected_marker()
        if marker is not None:
            self.frame.goto_marker(marker)

    def _on_rename(self, event: wx.CommandEvent) -> None:
        marker = self.selected_marker()
        if marker is None:
            return
        dialog = wx.TextEntryDialog(
            self,
            "Novo nome do marcador:",
            "Renomear marcador",
            marker.name,
        )
        try:
            if dialog.ShowModal() == wx.ID_OK:
                self.frame.rename_marker(marker.id, dialog.GetValue().strip())
        finally:
            dialog.Destroy()

    def _on_remove(self, event: wx.CommandEvent) -> None:
        marker = self.selected_marker()
        if marker is not None:
            self.frame.remove_marker(marker.id)

    def _on_copy(self, event: wx.CommandEvent) -> None:
        copy_text(self.detail_text.GetValue())
        self.frame.log("Detalhes do marcador copiados.", "info")
