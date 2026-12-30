from __future__ import annotations

import math
from typing import TYPE_CHECKING

import wx

from ..util import FONT_COLOR_OPTIONS, wrap_text_for_control

if TYPE_CHECKING:
    from ..main_frame import MainFrame


class SettingsPanel(wx.Panel):
    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent)
        self.frame = frame
        self._build()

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
        )
