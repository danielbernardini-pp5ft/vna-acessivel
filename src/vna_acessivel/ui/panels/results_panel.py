from __future__ import annotations

from typing import TYPE_CHECKING

import wx

from ...domain.calculations import (
    group_delay_seconds_at_point,
    nearest_point,
)
from ...domain.models import Measurement, SweepPoint
from ...domain.results_accessibility import (
    CATEGORY_TITLES,
    AccessibleMeasure,
    ResultsView,
    build_results_view,
    compact_table_values,
)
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
        self.SetName("Painel de resultados da medição")
        self.frame = frame
        self.measurement: Measurement | None = None
        self.points: list[SweepPoint] = []
        self.view: ResultsView | None = None
        self.summary_list: wx.ListBox | None = None
        self.category_lists: dict[str, wx.ListBox] = {}
        self.category_headings: dict[str, wx.StaticText] = {}
        self._category_items: dict[str, tuple[AccessibleMeasure, ...]] = {}
        self._active_list: wx.ListBox | None = None
        self._build()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

        instruction = wx.StaticText(
            self,
            label=(
                "Use as setas na tabela para escolher a frequência. Os valores "
                "do ponto selecionado estão separados em Resumo da medição e "
                "Detalhes técnicos. Pressione Tab para percorrer as categorias, "
                "use as setas para ouvir cada medida e Ctrl+C para copiar o valor "
                "da medida selecionada."
            ),
        )
        instruction.SetName("Instruções da tabela e dos resultados")
        main.Add(instruction, 0, wx.ALL, 8)

        self.selected_label = wx.StaticText(
            self, label="Ponto selecionado: nenhum."
        )
        self.selected_label.SetName("Ponto selecionado na tabela")
        main.Add(self.selected_label, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        self.list_ctrl = wx.ListCtrl(
            self,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SIMPLE,
            name="Tabela de pontos da medição",
        )
        self.list_ctrl.SetName("Tabela de pontos da medição")
        for index, (label, width) in enumerate(self.COLUMNS):
            self.list_ctrl.InsertColumn(index, label, width=width)
        self.list_ctrl.SetMinSize((-1, 160))
        main.Add(self.list_ctrl, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        self.results_scroll = wx.ScrolledWindow(
            self,
            style=wx.VSCROLL | wx.BORDER_SIMPLE,
            name="Resultados do ponto selecionado",
        )
        self.results_scroll.SetName("Resultados do ponto selecionado")
        self.results_scroll.SetScrollRate(0, 12)
        self.results_scroll.SetMinSize((-1, 300))
        content = wx.BoxSizer(wx.VERTICAL)

        summary_heading = self._heading(
            self.results_scroll,
            "Resumo da medição",
            "Título Resumo da medição",
        )
        content.Add(summary_heading, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.summary_list = wx.ListBox(
            self.results_scroll,
            choices=[],
            style=wx.LB_SINGLE | wx.LB_NEEDED_SB,
            name="Resumo da medição: Frequência, ROE, Resistência e Reatância",
        )
        self.summary_list.SetName(
            "Resumo da medição: Frequência, ROE, Resistência e Reatância"
        )
        self._bind_list(self.summary_list)
        self.summary_list.SetMinSize((-1, 128))
        content.Add(
            self.summary_list,
            0,
            wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP | wx.BOTTOM,
            8,
        )

        details_heading = self._heading(
            self.results_scroll,
            "Detalhes técnicos",
            "Título Detalhes técnicos",
        )
        content.Add(details_heading, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        details_instruction = wx.StaticText(
            self.results_scroll,
            label=(
                "Cada categoria abaixo tem um título. Use Tab para escolher uma "
                "categoria e as setas para percorrer cada medida."
            ),
        )
        details_instruction.SetName("Instruções dos detalhes técnicos")
        content.Add(
            details_instruction,
            0,
            wx.LEFT | wx.RIGHT | wx.TOP | wx.BOTTOM,
            8,
        )

        for key, title in CATEGORY_TITLES.items():
            heading = self._heading(
                self.results_scroll,
                title,
                f"Categoria {title}",
            )
            self.category_headings[key] = heading
            content.Add(heading, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            listbox = wx.ListBox(
                self.results_scroll,
                choices=[],
                style=wx.LB_SINGLE | wx.LB_NEEDED_SB,
                name=f"Medidas de {title}",
            )
            listbox.SetName(f"Medidas de {title}")
            self._bind_list(listbox)
            self.category_lists[key] = listbox
            content.Add(
                listbox,
                0,
                wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP | wx.BOTTOM,
                8,
            )

        self.results_scroll.SetSizer(content)
        main.Add(
            self.results_scroll,
            1,
            wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            8,
        )

        button_row = wx.BoxSizer(wx.HORIZONTAL)
        self.copy_measure_button = wx.Button(
            self,
            label="Copiar valor da medida selecionada",
            name="Copiar valor da medida selecionada",
        )
        self.copy_measure_button.SetName("Copiar valor da medida selecionada")
        self.copy_summary_button = wx.Button(
            self,
            label="Copiar resumo da medição",
            name="Copiar resumo da medição",
        )
        self.copy_summary_button.SetName("Copiar resumo da medição")
        self.copy_measure_button.Enable(False)
        self.copy_summary_button.Enable(False)
        button_row.Add(self.copy_measure_button, 0, wx.RIGHT, 8)
        button_row.Add(self.copy_summary_button, 0)
        main.Add(button_row, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        self.SetSizer(main)
        self.list_ctrl.Bind(wx.EVT_LIST_ITEM_SELECTED, self._on_select)
        self.copy_measure_button.Bind(wx.EVT_BUTTON, self._on_copy_measure)
        self.copy_summary_button.Bind(wx.EVT_BUTTON, self._on_copy_summary)

    @staticmethod
    def _heading(parent: wx.Window, label: str, name: str) -> wx.StaticText:
        heading = wx.StaticText(parent, label=label)
        font = heading.GetFont()
        font.MakeBold()
        heading.SetFont(font)
        heading.SetName(name)
        return heading

    def _bind_list(self, listbox: wx.ListBox) -> None:
        listbox.Bind(wx.EVT_SET_FOCUS, self._on_list_focus)
        listbox.Bind(wx.EVT_LISTBOX, self._on_list_selection)
        listbox.Bind(wx.EVT_KEY_DOWN, self._on_list_key)

    def populate(self, measurement: Measurement) -> None:
        self.measurement = measurement
        self.view = None
        self.points = list(measurement.points)
        self.list_ctrl.DeleteAllItems()
        decimals = self.frame.settings.decimal_places
        for index, point in enumerate(self.points):
            group_delay = (
                group_delay_seconds_at_point(self.points, index)
                if point.s21 is not None
                else None
            )
            values = compact_table_values(
                point, measurement.z0, decimals, group_delay
            )
            row = self.list_ctrl.InsertItem(index, str(index + 1))
            for column, key in (
                (1, "frequency"),
                (2, "swr"),
                (3, "resistance"),
                (4, "reactance"),
                (5, "z_magnitude"),
                (6, "z_angle"),
                (7, "return_loss"),
                (8, "s11_db"),
                (9, "s11_phase"),
                (10, "group_delay"),
            ):
                self.list_ctrl.SetItem(row, column, values[key])
        self.summary_list.Set([])
        for listbox in self.category_lists.values():
            listbox.Set([])
        self._category_items.clear()
        self._active_list = self.summary_list
        self.copy_measure_button.Enable(False)
        self.copy_summary_button.Enable(False)
        self.selected_label.SetLabel("Ponto selecionado: nenhum.")
        if self.points:
            self.select_index(0, notify=True)
        else:
            self.frame.set_selected_point(None, "")
        self.results_scroll.FitInside()
        self.Layout()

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
        self.view = None
        self.points = []
        self.list_ctrl.DeleteAllItems()
        self.summary_list.Set([])
        for listbox in self.category_lists.values():
            listbox.Set([])
        self._category_items.clear()
        self._active_list = self.summary_list
        self.selected_label.SetLabel("Ponto selecionado: nenhum.")
        self.copy_measure_button.Enable(False)
        self.copy_summary_button.Enable(False)
        self.frame.set_selected_point(None, "")
        self.results_scroll.FitInside()
        self.Layout()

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
        view = build_results_view(
            point,
            self.measurement.z0,
            self.frame.settings.decimal_places,
            group_delay,
        )
        self.view = view
        self._fill_list(self.summary_list, view.summary)
        for category in view.categories:
            listbox = self.category_lists[category.key]
            self._category_items[category.key] = category.items
            self._fill_list(listbox, category.items)
        self.copy_measure_button.Enable(True)
        self.copy_summary_button.Enable(True)
        self.selected_label.SetLabel(
            f"Ponto {index + 1} de {len(self.points)} — "
            f"{view.summary[0].value_with_unit}"
        )
        # Atualiza os valores sem anunciar cada tecla no NVDA. O leitor lê a
        # medida selecionada apenas quando o usuário navega pelas listas.
        self.frame.set_selected_point(point, view.summary_copy_text)
        self.results_scroll.FitInside()
        self.Layout()

    @staticmethod
    def _fill_list(
        listbox: wx.ListBox, items: tuple[AccessibleMeasure, ...]
    ) -> None:
        texts = [item.accessible_text for item in items]
        listbox.Set(texts)
        if texts:
            listbox.SetSelection(0)
        listbox.Enable(bool(texts))

    def _items_for(self, listbox: wx.ListBox) -> tuple[AccessibleMeasure, ...]:
        if listbox is self.summary_list:
            return self.view.summary if self.view is not None else ()
        for key, candidate in self.category_lists.items():
            if candidate is listbox:
                return self._category_items.get(key, ())
        return ()

    def _on_list_focus(self, event: wx.FocusEvent) -> None:
        self._active_list = event.GetEventObject()
        event.Skip()

    def _on_list_selection(self, event: wx.CommandEvent) -> None:
        self._active_list = event.GetEventObject()
        event.Skip()

    def _on_list_key(self, event: wx.KeyEvent) -> None:
        if event.ControlDown() and event.GetKeyCode() in (ord("C"), ord("c")):
            self.copy_selected_measure()
            return
        event.Skip()

    def _copy_selected(self) -> None:
        listbox = self._active_list or self.summary_list
        items = self._items_for(listbox)
        selection = listbox.GetSelection()
        if not items or selection < 0 or selection >= len(items):
            self.frame.log("Selecione uma medida na lista para copiar.", "info")
            return
        item = items[selection]
        copy_text(item.copy_text)
        self.frame.log(
            f"{item.label} copiado para a área de transferência: {item.copy_text}.",
            "info",
        )

    def copy_selected_measure(self) -> None:
        self._copy_selected()

    def _on_copy_measure(self, event: wx.CommandEvent) -> None:
        self._copy_selected()

    def _on_copy_summary(self, event: wx.CommandEvent) -> None:
        if self.view is None:
            return
        copy_text(self.view.summary_copy_text)
        self.frame.log("Resumo copiado para a área de transferência.", "info")
