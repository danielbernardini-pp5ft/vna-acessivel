from __future__ import annotations

from typing import TYPE_CHECKING

import wx

from ...domain.calculations import (
    group_delay_seconds_at_point,
    nearest_point,
)
from ...domain.formatting import (
    format_angle,
    format_db,
    format_group_delay,
    format_measurement_summary,
    format_ohms,
    format_point,
    format_swr,
)
from ...domain.models import Measurement, SweepPoint
from ..util import copy_text

if TYPE_CHECKING:
    from ..main_frame import MainFrame


class ResultsPanel(wx.Panel):
    COLUMNS = (
        ("#", 60),
        ("Frequência (MHz)", 150),
        ("ROE", 90),
        ("R (Ω)", 100),
        ("X (Ω)", 100),
        ("|Z| (Ω)", 100),
        ("Ângulo Z (graus)", 120),
        ("RL (dB)", 100),
        ("S11 (dB)", 100),
        ("Fase S11 (graus)", 120),
        ("Atraso de grupo", 120),
    )

    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent)
        self.frame = frame
        self.measurement: Measurement | None = None
        self.points: list[SweepPoint] = []
        self._build()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

        instruction = wx.StaticText(
            self,
            label=(
                "Use as setas para percorrer os pontos. O ponto selecionado é "
                "descrito no campo de detalhes."
            ),
        )
        main.Add(instruction, 0, wx.ALL, 8)

        self.list_ctrl = wx.ListCtrl(
            self,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SIMPLE,
            name="Tabela de pontos da medição",
        )
        self.list_ctrl.SetName("Tabela de pontos da medição")
        for index, (label, width) in enumerate(self.COLUMNS):
            self.list_ctrl.InsertColumn(index, label, width=width)
        main.Add(self.list_ctrl, 1, wx.EXPAND | wx.ALL, 8)

        details_box_ctrl = wx.StaticBox(self, label="Ponto selecionado")
        details_box = wx.StaticBoxSizer(details_box_ctrl, wx.VERTICAL)
        self.detail_text = wx.TextCtrl(
            details_box_ctrl,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Detalhes do ponto selecionado",
        )
        self.detail_text.SetName("Detalhes do ponto selecionado")
        self.detail_text.SetMinSize((-1, 110))
        details_box.Add(self.detail_text, 1, wx.EXPAND | wx.ALL, 6)
        main.Add(details_box, 0, wx.EXPAND | wx.ALL, 8)

        summary_box_ctrl = wx.StaticBox(self, label="Resumo da medição")
        summary_box = wx.StaticBoxSizer(summary_box_ctrl, wx.VERTICAL)
        self.summary_text = wx.TextCtrl(
            summary_box_ctrl,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Resumo da medição",
        )
        self.summary_text.SetName("Resumo da medição")
        self.summary_text.SetMinSize((-1, 130))
        summary_box.Add(self.summary_text, 1, wx.EXPAND | wx.ALL, 6)
        main.Add(summary_box, 0, wx.EXPAND | wx.ALL, 8)

        button_row = wx.BoxSizer(wx.HORIZONTAL)
        self.copy_point_button = wx.Button(
            self, label="Copiar ponto selecionado", name="Copiar ponto selecionado"
        )
        self.copy_summary_button = wx.Button(
            self, label="Copiar resumo", name="Copiar resumo da medição"
        )
        button_row.Add(self.copy_point_button, 0, wx.RIGHT, 8)
        button_row.Add(self.copy_summary_button, 0)
        main.Add(button_row, 0, wx.ALL, 8)

        self.SetSizer(main)
        self.list_ctrl.Bind(wx.EVT_LIST_ITEM_SELECTED, self._on_select)
        self.copy_point_button.Bind(wx.EVT_BUTTON, self._on_copy_point)
        self.copy_summary_button.Bind(wx.EVT_BUTTON, self._on_copy_summary)

    def populate(self, measurement: Measurement) -> None:
        self.measurement = measurement
        self.points = list(measurement.points)
        self.list_ctrl.DeleteAllItems()
        decimals = self.frame.settings.decimal_places
        for index, point in enumerate(self.points):
            metrics = point_metrics(point, measurement.z0)
            row = self.list_ctrl.InsertItem(
                index,
                str(index + 1),
            )
            self.list_ctrl.SetItem(
                row, 1, f"{point.frequency_hz / 1e6:.6f} MHz"
            )
            self.list_ctrl.SetItem(row, 2, format_swr(metrics.swr))
            self.list_ctrl.SetItem(
                row,
                3,
                format_ohms(metrics.impedance.real if metrics.impedance else None, decimals),
            )
            self.list_ctrl.SetItem(
                row,
                4,
                format_ohms(metrics.impedance.imag if metrics.impedance else None, decimals),
            )
            self.list_ctrl.SetItem(row, 5, format_ohms(metrics.z_magnitude, decimals))
            self.list_ctrl.SetItem(
                row, 6, format_angle(metrics.z_angle_deg, decimals)
            )
            self.list_ctrl.SetItem(row, 7, format_db(metrics.return_loss_db, decimals))
            self.list_ctrl.SetItem(row, 8, format_db(metrics.s11_db, decimals))
            self.list_ctrl.SetItem(
                row, 9, format_angle(metrics.s11_phase_deg, decimals)
            )
            group_delay = (
                group_delay_seconds_at_point(self.points, index)
                if point.s21 is not None
                else None
            )
            self.list_ctrl.SetItem(
                row, 10, format_group_delay(group_delay, decimals)
            )
        self.summary_text.SetValue(format_measurement_summary(measurement, decimals))
        self.summary_text.SetInsertionPoint(0)
        self.detail_text.SetValue("")
        if self.points:
            self.select_index(0, notify=True)
        else:
            self.frame.set_selected_point(None, "")

    def select_frequency(self, frequency_hz: int) -> None:
        if not self.points:
            return
        target = nearest_point(self.points, frequency_hz)
        if target is None:
            return
        index = self.points.index(target)
        self.select_index(index, notify=True)
        self.list_ctrl.SetFocus()

    def select_index(self, index: int, notify: bool = True) -> None:
        if index < 0 or index >= len(self.points):
            return
        self.list_ctrl.SetItemState(
            index,
            wx.LIST_STATE_SELECTED | wx.LIST_STATE_FOCUSED,
            wx.LIST_STATE_SELECTED | wx.LIST_STATE_FOCUSED,
        )
        self.list_ctrl.EnsureVisible(index)
        self.list_ctrl.Focus(index)
        if notify:
            self._update_selected(index)

    def focus_list(self) -> None:
        self.list_ctrl.SetFocus()
        if self.points and self.list_ctrl.GetFirstSelected() < 0:
            self.select_index(0, notify=True)

    def clear(self) -> None:
        self.measurement = None
        self.points = []
        self.list_ctrl.DeleteAllItems()
        self.detail_text.SetValue("")
        self.summary_text.SetValue("")

    def _on_select(self, event: wx.ListEvent) -> None:
        self._update_selected(event.GetIndex())

    def _update_selected(self, index: int) -> None:
        if self.measurement is None or index < 0 or index >= len(self.points):
            return
        point = self.points[index]
        group_delay = (
            group_delay_seconds_at_point(self.points, index)
            if point.s21 is not None
            else None
        )
        text = format_point(
            point,
            self.measurement.z0,
            self.frame.settings.decimal_places,
            group_delay,
        )
        self.detail_text.SetValue(text)
        self.detail_text.SetInsertionPoint(0)
        self.frame.set_selected_point(point, text)
        self.frame.set_status_message(
            f"Ponto {index + 1} de {len(self.points)}: {text}"
        )

    def _on_copy_point(self, event: wx.CommandEvent) -> None:
        copy_text(self.detail_text.GetValue())
        self.frame.log("Ponto selecionado copiado para a área de transferência.", "info")

    def _on_copy_summary(self, event: wx.CommandEvent) -> None:
        copy_text(self.summary_text.GetValue())
        self.frame.log("Resumo copiado para a área de transferência.", "info")


def point_metrics(point: SweepPoint, z0: float):
    from ...domain.calculations import metrics_for_point

    return metrics_for_point(point, z0)
