from __future__ import annotations

import math
from typing import TYPE_CHECKING

import wx

from ...domain.result_fields import (
    CATEGORY_DESCRIPTIONS,
    CATEGORY_TITLES,
    FIELD_ORDER,
    RESULT_FIELD_OPTIONS,
    normalize_result_fields,
    selected_fields_summary,
)
from ..util import FONT_COLOR_OPTIONS, wrap_text_for_control

if TYPE_CHECKING:
    from ..main_frame import MainFrame


class ResultFieldsDialog(wx.Dialog):
    """Escolha por categoria dos campos apresentados nos resultados."""

    def __init__(
        self,
        parent: wx.Window,
        current_fields,
        frame: "MainFrame | None" = None,
    ) -> None:
        super().__init__(
            parent,
            title="Campos exibidos nos resultados",
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
            name="Janela de campos exibidos nos resultados",
        )
        self.frame = frame
        self.result_fields = normalize_result_fields(current_fields)
        self.checkboxes: dict[str, wx.CheckBox] = {}
        self._build()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)
        instruction = wx.StaticText(
            self,
            label=(
                "Marque os parâmetros que devem aparecer nos resultados de "
                "medição. Use Tab para percorrer as categorias e a barra de "
                "espaço para marcar ou desmarcar. Depois acione Aplicar seleção "
                "e, na tela de Configurações, Aplicar e salvar."
            ),
        )
        instruction.SetName("Instruções dos campos exibidos nos resultados")
        instruction.Wrap(560)
        main.Add(instruction, 0, wx.ALL, 10)

        self.scroll = wx.ScrolledWindow(
            self,
            style=wx.VSCROLL | wx.BORDER_SIMPLE,
            name="Categorias e campos dos resultados",
        )
        self.scroll.SetName("Categorias e campos dos resultados")
        self.scroll.SetScrollRate(0, 12)
        content = wx.BoxSizer(wx.VERTICAL)
        selected = set(self.result_fields)
        for category_key, category_title in CATEGORY_TITLES.items():
            box_ctrl = wx.StaticBox(
                self.scroll,
                label=category_title,
                name=f"Categoria {category_title}",
            )
            box = wx.StaticBoxSizer(box_ctrl, wx.VERTICAL)
            description = wx.StaticText(
                box_ctrl,
                label=CATEGORY_DESCRIPTIONS[category_key],
            )
            description.SetName(f"Descrição da categoria {category_title}")
            box.Add(description, 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)
            for option_category, key, label in RESULT_FIELD_OPTIONS:
                if option_category != category_key:
                    continue
                checkbox = wx.CheckBox(
                    box_ctrl,
                    label=label,
                    name=f"{label} — {category_title}",
                )
                checkbox.SetName(f"{label} — {category_title}")
                checkbox.SetValue(key in selected)
                checkbox.Bind(wx.EVT_CHECKBOX, self._on_checkbox_changed)
                self.checkboxes[key] = checkbox
                box.Add(checkbox, 0, wx.ALL, 5)
            content.Add(box, 0, wx.EXPAND | wx.ALL, 8)
        self.scroll.SetSizer(content)
        main.Add(self.scroll, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        self.selection_label = wx.StaticText(self, label="")
        self.selection_label.SetName("Campos selecionados")
        main.Add(
            self.selection_label,
            0,
            wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP,
            10,
        )
        self._update_selection_label()

        tools_row = wx.BoxSizer(wx.HORIZONTAL)
        self.select_all_button = wx.Button(
            self,
            label="Marcar todos",
            name="Marcar todos os campos",
        )
        self.select_all_button.SetName("Marcar todos os campos")
        self.clear_all_button = wx.Button(
            self,
            label="Desmarcar todos",
            name="Desmarcar todos os campos",
        )
        self.clear_all_button.SetName("Desmarcar todos os campos")
        tools_row.Add(self.select_all_button, 0, wx.RIGHT, 8)
        tools_row.Add(self.clear_all_button, 0)
        main.Add(tools_row, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)

        button_row = wx.BoxSizer(wx.HORIZONTAL)
        self.ok_button = wx.Button(
            self,
            wx.ID_OK,
            "Aplicar seleção",
            name="Aplicar campos exibidos nos resultados",
        )
        self.ok_button.SetName("Aplicar campos exibidos nos resultados")
        self.cancel_button = wx.Button(
            self,
            wx.ID_CANCEL,
            "Cancelar",
            name="Cancelar edição dos campos exibidos nos resultados",
        )
        self.cancel_button.SetName(
            "Cancelar edição dos campos exibidos nos resultados"
        )
        button_row.Add(self.ok_button, 0, wx.RIGHT, 8)
        button_row.Add(self.cancel_button, 0)
        main.Add(
            button_row,
            0,
            wx.ALIGN_RIGHT | wx.ALL,
            10,
        )

        self.SetSizer(main)
        self.SetMinSize((620, 540))
        self.SetSize((660, 640))
        self.SetEscapeId(wx.ID_CANCEL)
        self.SetAffirmativeId(wx.ID_OK)
        self.ok_button.SetDefault()
        self.select_all_button.Bind(wx.EVT_BUTTON, self._on_select_all)
        self.clear_all_button.Bind(wx.EVT_BUTTON, self._on_clear_all)
        self.ok_button.Bind(wx.EVT_BUTTON, self._on_ok)
        self.cancel_button.Bind(wx.EVT_BUTTON, self._on_cancel)
        self.CentreOnParent()
        self.scroll.FitInside()
        self._focus_first()

    def _focus_first(self) -> None:
        first = self.checkboxes.get(FIELD_ORDER[0])
        if first is not None:
            first.SetFocus()

    def _selected_fields(self) -> tuple[str, ...]:
        return tuple(
            key
            for key in FIELD_ORDER
            if key in self.checkboxes and self.checkboxes[key].GetValue()
        )

    def _update_selection_label(self) -> None:
        self.result_fields = self._selected_fields()
        self.selection_label.SetLabel(
            "Campos selecionados: "
            + selected_fields_summary(self.result_fields)
        )

    def _on_checkbox_changed(self, event: wx.CommandEvent) -> None:
        self._update_selection_label()
        event.Skip()

    def _on_select_all(self, event: wx.CommandEvent) -> None:
        for checkbox in self.checkboxes.values():
            checkbox.SetValue(True)
        self._update_selection_label()

    def _on_clear_all(self, event: wx.CommandEvent) -> None:
        for checkbox in self.checkboxes.values():
            checkbox.SetValue(False)
        self._update_selection_label()
        self._focus_first()

    def _on_ok(self, event: wx.CommandEvent) -> None:
        fields = self._selected_fields()
        if not fields:
            message = "Selecione pelo menos um campo para exibir nos resultados."
            if self.frame is not None:
                self.frame.log(message, "aviso")
            wx.MessageBox(
                message,
                "Campos exibidos nos resultados",
                wx.OK | wx.ICON_WARNING,
                self,
            )
            self._focus_first()
            return
        self.result_fields = fields
        self.EndModal(wx.ID_OK)

    def _on_cancel(self, event: wx.CommandEvent) -> None:
        self.EndModal(wx.ID_CANCEL)


class SettingsPanel(wx.Panel):
    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent)
        self.frame = frame
        self._result_fields = normalize_result_fields(
            getattr(frame.settings, "displayed_result_fields", None)
        )
        self._build()

    def _update_result_fields_status(self) -> None:
        summary = selected_fields_summary(self._result_fields)
        self.result_fields_status.SetLabel(summary)
        self.result_fields_status.SetName(
            f"Resumo dos campos exibidos nos resultados: {summary}"
        )

    def _on_edit_result_fields(self, event: wx.CommandEvent) -> None:
        dialog = ResultFieldsDialog(self, self._result_fields, self.frame)
        try:
            if dialog.ShowModal() == wx.ID_OK:
                self._result_fields = normalize_result_fields(
                    dialog.result_fields
                )
                self._update_result_fields_status()
        finally:
            dialog.Destroy()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

        display_box_ctrl = wx.StaticBox(self, label="Exibição para baixa visão")
        display_box = wx.StaticBoxSizer(display_box_ctrl, wx.VERTICAL)
        display_grid = wx.FlexGridSizer(cols=2, vgap=10, hgap=10)
        display_grid.AddGrowableCol(1, 1)

        label = wx.StaticText(display_box_ctrl, label="Tamanho da fonte:")
        self.font_spin = wx.SpinCtrl(
            display_box_ctrl,
            min=8,
            max=36,
            initial=self.frame.settings.font_size,
            name="Tamanho da fonte",
        )
        self.font_spin.SetName("Tamanho da fonte")
        display_grid.Add(label, 0, wx.ALIGN_CENTER_VERTICAL)
        display_grid.Add(self.font_spin, 1, wx.EXPAND)

        label = wx.StaticText(display_box_ctrl, label="Cor da fonte:")
        self.font_color_choice = wx.Choice(
            display_box_ctrl,
            choices=[text for _key, text in FONT_COLOR_OPTIONS],
            name="Cor da fonte",
        )
        self.font_color_choice.SetName("Cor da fonte")
        current_color = self.frame.settings.font_color
        keys = [key for key, _text in FONT_COLOR_OPTIONS]
        self.font_color_choice.SetSelection(
            keys.index(current_color) if current_color in keys else 0
        )
        display_grid.Add(label, 0, wx.ALIGN_CENTER_VERTICAL)
        display_grid.Add(self.font_color_choice, 1, wx.EXPAND)

        self.auto_contrast_check = wx.CheckBox(
            display_box_ctrl,
            label=(
                "Auto-contraste: escolher fundo claro ou escuro para manter "
                "a leitura"
            ),
            name="Auto-contraste",
        )
        self.auto_contrast_check.SetName("Auto-contraste")
        self.auto_contrast_check.SetValue(bool(self.frame.settings.auto_contrast))
        display_grid.Add(wx.StaticText(display_box_ctrl, label="Contraste:"), 0)
        display_grid.Add(self.auto_contrast_check, 1, wx.EXPAND)

        self.graph_check = wx.CheckBox(
            display_box_ctrl,
            label="Mostrar gráfico simples da análise na aba Antenas",
            name="Mostrar gráfico da análise",
        )
        self.graph_check.SetName("Mostrar gráfico da análise")
        self.graph_check.SetValue(bool(self.frame.settings.show_analysis_graph))
        display_grid.Add(wx.StaticText(display_box_ctrl, label="Gráfico:"), 0)
        display_grid.Add(self.graph_check, 1, wx.EXPAND)

        display_box.Add(display_grid, 0, wx.EXPAND | wx.ALL, 8)
        self._preview_raw_text = (
            "Exemplo de leitura: use fonte grande, cor de alto contraste e "
            "o gráfico de ROE quando ele ajudar."
        )
        self.preview_text = wx.StaticText(
            display_box_ctrl, label=self._preview_raw_text
        )
        display_box.Add(
            self.preview_text, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8
        )
        main.Add(display_box, 0, wx.EXPAND | wx.ALL, 12)

        box_ctrl = wx.StaticBox(self, label="Cálculo e anúncios")
        box = wx.StaticBoxSizer(box_ctrl, wx.VERTICAL)
        grid = wx.FlexGridSizer(cols=2, vgap=10, hgap=10)
        grid.AddGrowableCol(1, 1)

        label = wx.StaticText(box_ctrl, label="Casas decimais:")
        self.decimals_spin = wx.SpinCtrl(
            box_ctrl,
            min=0,
            max=9,
            initial=self.frame.settings.decimal_places,
            name="Casas decimais",
        )
        self.decimals_spin.SetName("Casas decimais")
        grid.Add(label, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.decimals_spin, 1, wx.EXPAND)

        label = wx.StaticText(box_ctrl, label="Impedância característica Z0 (Ω):")
        self.z0_field = wx.TextCtrl(
            box_ctrl,
            value=f"{self.frame.settings.z0:g}",
            name="Impedância característica Z0",
        )
        self.z0_field.SetName("Impedância característica Z0")
        grid.Add(label, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.z0_field, 1, wx.EXPAND)

        label = wx.StaticText(box_ctrl, label="Nível de anúncios:")
        self.announce_choice = wx.Choice(
            box_ctrl,
            choices=["normal", "curto", "nenhum"],
            name="Nível de anúncios automáticos",
        )
        self.announce_choice.SetName("Nível de anúncios automáticos")
        values = ["normal", "curto", "nenhum"]
        if self.frame.settings.announce_level in values:
            self.announce_choice.SetSelection(
                values.index(self.frame.settings.announce_level)
            )
        else:
            self.announce_choice.SetSelection(0)
        grid.Add(label, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.announce_choice, 1, wx.EXPAND)
        box.Add(grid, 0, wx.EXPAND | wx.ALL, 8)
        main.Add(box, 0, wx.EXPAND | wx.ALL, 12)

        results_box_ctrl = wx.StaticBox(
            self, label="Campos exibidos nos resultados"
        )
        results_box = wx.StaticBoxSizer(results_box_ctrl, wx.VERTICAL)
        results_row = wx.BoxSizer(wx.HORIZONTAL)
        self.result_fields_button = wx.Button(
            results_box_ctrl,
            label="Campos exibidos nos resultados",
            name="Campos exibidos nos resultados",
        )
        self.result_fields_button.SetName("Campos exibidos nos resultados")
        result_fields_description = (
            "Abre a escolha dos parâmetros que aparecem em Resumo, Detalhes "
            "técnicos e na tabela de resultados. Use Espaço ou Enter para abrir."
        )
        self.result_fields_button.SetToolTip(result_fields_description)
        results_row.Add(
            self.result_fields_button,
            0,
            wx.ALIGN_CENTER_VERTICAL | wx.RIGHT,
            10,
        )
        self.result_fields_status = wx.StaticText(results_box_ctrl, label="")
        results_row.Add(
            self.result_fields_status, 1, wx.ALIGN_CENTER_VERTICAL
        )
        results_box.Add(results_row, 0, wx.EXPAND | wx.ALL, 8)
        self.result_fields_description = wx.StaticText(
            results_box_ctrl, label=result_fields_description
        )
        self.result_fields_description.SetName(
            "Descrição do botão Campos exibidos nos resultados"
        )
        self.result_fields_description.Wrap(680)
        results_box.Add(
            self.result_fields_description,
            0,
            wx.LEFT | wx.RIGHT | wx.BOTTOM,
            8,
        )
        main.Add(
            results_box,
            0,
            wx.EXPAND | wx.LEFT | wx.RIGHT,
            12,
        )
        self._update_result_fields_status()

        diag_box_ctrl = wx.StaticBox(self, label="Diagnóstico e relatórios")
        diag_box = wx.StaticBoxSizer(diag_box_ctrl, wx.VERTICAL)
        self.send_diagnostics_check = wx.CheckBox(
            diag_box_ctrl,
            label="Enviar relatórios de erro automaticamente para o GitHub (recomendado)",
            name="Enviar relatórios de erro automaticamente",
        )
        self.send_diagnostics_check.SetName("Enviar relatórios de erro automaticamente")
        self.send_diagnostics_check.SetValue(bool(self.frame.settings.send_diagnostics))
        diag_box.Add(self.send_diagnostics_check, 0, wx.ALL, 8)
        diag_note = wx.StaticText(
            diag_box_ctrl,
            label=(
                "Os relatórios incluem versão, sistema, trocas de protocolo e "
                "pilha de erro. Tokens, senhas, e-mails e caminhos pessoais são "
                "removidos antes do envio. Relatórios ficam guardados no PC se "
                "não houver conexão."
            ),
        )
        diag_note.Wrap(680)
        diag_box.Add(diag_note, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        main.Add(diag_box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)

        self.save_button = wx.Button(
            self,
            label="Aplicar e salvar",
            name="Aplicar e salvar configurações",
        )
        main.Add(self.save_button, 0, wx.ALL, 12)

        note = wx.StaticText(
            self,
            label=(
                "Z0 é usado nos cálculos de impedância. Altere apenas se o "
                "instrumento e o fluxo de calibração usarem outro valor."
            ),
        )
        note.Wrap(720)
        main.Add(note, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)

        self.SetSizer(main)
        self.result_fields_button.Bind(
            wx.EVT_BUTTON, self._on_edit_result_fields
        )
        self.save_button.Bind(wx.EVT_BUTTON, self._on_save)
        self.Bind(wx.EVT_SIZE, self._on_size)

    def _on_size(self, event: wx.SizeEvent) -> None:
        event.Skip()
        self.rewrap_text()

    def rewrap_text(self) -> None:
        width = max(240, self.GetClientSize().width - 64)
        key = (width, self.preview_text.GetFont().GetPointSize())
        if getattr(self, "_wrap_key", None) == key:
            return
        self._wrap_key = key
        self.preview_text.SetLabel(
            wrap_text_for_control(
                self.preview_text, self._preview_raw_text, width
            )
        )

    def _on_save(self, event: wx.CommandEvent) -> None:
        try:
            z0 = float(self.z0_field.GetValue().replace(",", "."))
            if not math.isfinite(z0) or z0 <= 0:
                raise ValueError
        except ValueError:
            self.frame.show_error("Z0 inválido. Use um número positivo, por exemplo 50.")
            return
        color_index = self.font_color_choice.GetSelection()
        font_color = (
            FONT_COLOR_OPTIONS[color_index][0]
            if 0 <= color_index < len(FONT_COLOR_OPTIONS)
            else "auto"
        )
        self.frame.apply_settings(
            decimals=self.decimals_spin.GetValue(),
            z0=z0,
            font_size=self.font_spin.GetValue(),
            announce_level=self.announce_choice.GetStringSelection() or "normal",
            font_color=font_color,
            auto_contrast=self.auto_contrast_check.GetValue(),
            show_analysis_graph=self.graph_check.GetValue(),
            send_diagnostics=self.send_diagnostics_check.GetValue(),
            displayed_result_fields=self._result_fields,
        )
        self._result_fields = normalize_result_fields(
            self.frame.settings.displayed_result_fields
        )
        self._update_result_fields_status()
