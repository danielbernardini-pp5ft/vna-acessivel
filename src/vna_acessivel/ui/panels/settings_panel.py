from __future__ import annotations

import math
from typing import TYPE_CHECKING

import wx

if TYPE_CHECKING:
    from ..main_frame import MainFrame


class SettingsPanel(wx.Panel):
    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent)
        self.frame = frame
        self._build()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

        box_ctrl = wx.StaticBox(self, label="Preferências")
        box = wx.StaticBoxSizer(box_ctrl, wx.VERTICAL)
        grid = wx.FlexGridSizer(cols=2, vgap=10, hgap=10)
        grid.AddGrowableCol(1, 1)

        label = wx.StaticText(box_ctrl, label="Casas decimais:")
        self.decimals_spin = wx.SpinCtrl(
            box_ctrl, min=0, max=9, initial=self.frame.settings.decimal_places,
            name="Casas decimais",
        )
        self.decimals_spin.SetName("Casas decimais")
        grid.Add(label, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.decimals_spin, 1, wx.EXPAND)

        label = wx.StaticText(box_ctrl, label="Impedância característica Z0 (Ω):")
        self.z0_field = wx.TextCtrl(
            box_ctrl, value=f"{self.frame.settings.z0:g}", name="Impedância característica Z0"
        )
        self.z0_field.SetName("Impedância característica Z0")
        grid.Add(label, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.z0_field, 1, wx.EXPAND)

        label = wx.StaticText(box_ctrl, label="Tamanho da fonte:")
        self.font_spin = wx.SpinCtrl(
            box_ctrl, min=8, max=24, initial=self.frame.settings.font_size,
            name="Tamanho da fonte",
        )
        self.font_spin.SetName("Tamanho da fonte")
        grid.Add(label, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.font_spin, 1, wx.EXPAND)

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

        self.save_button = wx.Button(
            box_ctrl, label="Aplicar e salvar", name="Aplicar e salvar configurações"
        )
        box.Add(self.save_button, 0, wx.ALL, 8)
        main.Add(box, 0, wx.EXPAND | wx.ALL, 12)

        note = wx.StaticText(
            self,
            label=(
                "Z0 é usado nos cálculos de impedância. Altere apenas se o "
                "instrumento e o fluxo de calibração usarem outro valor."
            ),
        )
        note.Wrap(720)
        main.Add(note, 0, wx.ALL, 12)

        self.SetSizer(main)
        self.save_button.Bind(wx.EVT_BUTTON, self._on_save)

    def _on_save(self, event: wx.CommandEvent) -> None:
        try:
            z0 = float(self.z0_field.GetValue().replace(",", "."))
            if not math.isfinite(z0) or z0 <= 0:
                raise ValueError
        except ValueError:
            self.frame.show_error("Z0 inválido. Use um número positivo, por exemplo 50.")
            return
        self.frame.apply_settings(
            decimals=self.decimals_spin.GetValue(),
            z0=z0,
            font_size=self.font_spin.GetValue(),
            announce_level=self.announce_choice.GetStringSelection() or "normal",
        )
