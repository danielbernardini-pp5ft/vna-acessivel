from __future__ import annotations

from typing import TYPE_CHECKING

import wx

from ..util import copy_text

if TYPE_CHECKING:
    from ..main_frame import MainFrame


class HistoryPanel(wx.Panel):
    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent)
        self.frame = frame
        self._build()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

        row = wx.BoxSizer(wx.HORIZONTAL)
        self.filter_errors = wx.CheckBox(
            self,
            label="Mostrar apenas erros e avisos",
            name="Filtrar histórico por erros e avisos",
        )
        self.copy_button = wx.Button(
            self, label="Copiar histórico", name="Copiar histórico"
        )
        self.clear_button = wx.Button(
            self, label="Limpar histórico", name="Limpar histórico"
        )
        row.Add(self.filter_errors, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        row.Add(self.copy_button, 0, wx.RIGHT, 8)
        row.Add(self.clear_button, 0)
        main.Add(row, 0, wx.EXPAND | wx.ALL, 8)

        self.text = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2,
            name="Histórico de eventos",
        )
        self.text.SetName("Histórico de eventos")
        main.Add(self.text, 1, wx.EXPAND | wx.ALL, 8)

        self.SetSizer(main)
        self.filter_errors.Bind(wx.EVT_CHECKBOX, self._on_filter)
        self.copy_button.Bind(wx.EVT_BUTTON, self._on_copy)
        self.clear_button.Bind(wx.EVT_BUTTON, self._on_clear)
        self.refresh()

    def refresh(self) -> None:
        only_errors = self.filter_errors.GetValue()
        lines = []
        for timestamp, category, message in self.frame.history:
            if only_errors and category not in ("erro", "aviso"):
                continue
            lines.append(f"[{timestamp}] {category.upper()}: {message}")
        self.text.SetValue("\n".join(lines))
        if lines:
            self.text.ShowPosition(self.text.GetLastPosition())

    def select_last(self) -> None:
        self.text.SetInsertionPointEnd()

    def focus_text(self) -> None:
        self.text.SetFocus()
        self.text.SetInsertionPointEnd()

    def _on_filter(self, event: wx.CommandEvent) -> None:
        self.refresh()

    def _on_copy(self, event: wx.CommandEvent) -> None:
        copy_text(self.text.GetValue())
        self.frame.log("Histórico copiado para a área de transferência.", "info")

    def _on_clear(self, event: wx.CommandEvent) -> None:
        self.frame.history.clear()
        self.refresh()
        self.frame.log("Histórico limpo.", "info")
