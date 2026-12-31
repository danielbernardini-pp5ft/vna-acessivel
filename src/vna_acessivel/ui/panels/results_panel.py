from __future__ import annotations

from typing import TYPE_CHECKING

import wx

from ...domain.calculations import (
    group_delay_seconds_at_point,
    nearest_point,
)
from ...domain.models import Measurement, SweepPoint
from ...domain.result_fields import normalize_result_fields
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
    TABLE_COLUMNS = (
        ("frequency", "Frequência (MHz)", 150),
        ("swr", "ROE", 90),
        ("resistance", "R (Ω)", 100),
        ("reactance", "X (Ω)", 100),
        ("z_magnitude", "|Z| (Ω)", 100),
        ("z_angle", "Ângulo Z (graus)", 120),
        ("return_loss", "RL (dB)", 100),
        ("s11_db", "S11 (dB)", 100),
        ("s11_phase", "Fase S11 (graus)", 120),
        ("group_delay", "Atraso de grupo", 120),
    )
    COLUMNS = (("#", 60),) + tuple(
        (label, width) for _key, label, width in TABLE_COLUMNS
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
        self._table_column_keys: tuple[str, ...] = ()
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
        self.summary_heading = summary_heading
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
        self.summary_sizer = content
        self.summary_list_index = len(content.GetChildren()) - 1
        content.Add(
            self.summary_list,
            0,
            wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP | wx.BOTTOM,
            8,
        )

        self.details_heading = self._heading(
            self.results_scroll,
            "Detalhes técnicos",
            "Título Detalhes técnicos",
        )
        details_heading = self.details_heading
        content.Add(details_heading, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        details_instruction = wx.StaticText(
            self.results_scroll,
            label=(
                "Cada categoria abaixo tem um título. Use Tab para escolher uma "
                "categoria e as setas para percorrer cada medida."
            ),
        )
        details_instruction.SetName("Instruções dos detalhes técnicos")
        self.details_instruction = details_instruction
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

    def _configure_table_columns(self) -> None:
        selected = set(
            normalize_result_fields(
                getattr(
                    self.frame.settings,
                    "displayed_result_fields",
                    None,
                )
            )
        )
        keys = tuple(
            key for key, _label, _width in self.TABLE_COLUMNS if key in selected
        )
        if keys == self._table_column_keys:
            return
        self.list_ctrl.DeleteAllItems()
        while self.list_ctrl.GetColumnCount():
            self.list_ctrl.DeleteColumn(0)
        self.list_ctrl.InsertColumn(0, "#", width=60)
        widths = {
            key: (label, width)
            for key, label, width in self.TABLE_COLUMNS
        }
        for index, key in enumerate(keys, start=1):
            label, width = widths[key]
            self.list_ctrl.InsertColumn(index, label, width=width)
        self._table_column_keys = keys

    def _set_visible(self, window: wx.Window, visible: bool) -> None:
        if window.IsShown() != visible:
            window.Show(visible)

    def _hide_result_sections(self) -> None:
        self._set_visible(self.summary_heading, False)
        self._set_visible(self.summary_list, False)
        self._set_visible(self.details_heading, False)
        self._set_visible(self.details_instruction, False)
        for key, listbox in self.category_lists.items():
            self._set_visible(self.category_headings[key], False)
            self._set_visible(listbox, False)

    def populate(self, measurement: Measurement) -> None:
        self.measurement = measurement
        self.view = None
        self.points = list(measurement.points)
        self._configure_table_columns()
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
            for column, key in enumerate(self._table_column_keys, start=1):
                self.list_ctrl.SetItem(row, column, values.get(key, ""))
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
            self._hide_result_sections()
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
        self._hide_result_sections()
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
        displayed_fields = getattr(
            self.frame.settings, "displayed_result_fields", None
        )
        view = build_results_view(
            point,
            self.measurement.z0,
            self.frame.settings.decimal_places,
            group_delay,
            displayed_fields,
        )
        self.view = view
        self._fill_list(self.summary_list, view.summary)
        summary_labels = [item.label for item in view.summary]
        if len(summary_labels) > 1:
            summary_names = (
                ", ".join(summary_labels[:-1])
                + " e "
                + summary_labels[-1]
            )
        elif summary_labels:
            summary_names = summary_labels[0]
        else:
            summary_names = "nenhum campo selecionado"
        self.summary_list.SetName(
            f"Resumo da medição: {summary_names}"
        )
        self._set_visible(self.summary_heading, bool(view.summary))
        self._set_visible(self.summary_list, bool(view.summary))
        categories_by_key = {category.key: category for category in view.categories}
        for key, listbox in self.category_lists.items():
            category = categories_by_key.get(key)
            items = category.items if category is not None else ()
            self._category_items[key] = items
            self._fill_list(listbox, items)
            self._set_visible(self.category_headings[key], bool(items))
            self._set_visible(listbox, bool(items))
        has_details = bool(view.categories)
        self._set_visible(self.details_heading, has_details)
        self._set_visible(self.details_instruction, has_details)
        self.copy_measure_button.Enable(bool(view.summary or view.categories))
        self.copy_summary_button.Enable(bool(view.summary))
        unit_summary = ""
        if "frequency" in set(normalize_result_fields(displayed_fields)):
            unit_summary = compact_table_values(
                point,
                self.measurement.z0,
                self.frame.settings.decimal_places,
                group_delay,
            )["frequency"]
        prefix = f"Ponto {index + 1} de {len(self.points)}"
        self.selected_label.SetLabel(
            f"{prefix} — {unit_summary}" if unit_summary else f"{prefix}."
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
