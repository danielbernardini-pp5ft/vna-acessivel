from __future__ import annotations

from typing import TYPE_CHECKING

import wx

if TYPE_CHECKING:
    from ..main_frame import MainFrame


class ToolsPanel(wx.Panel):
    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent)
        self.frame = frame
        self._build()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)
        text = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Ferramentas futuras",
        )
        text.SetName("Ferramentas futuras")
        text.SetValue(
            "Recursos avançados ainda não implementados\n\n"
            "S21: disponível na aba S21 para medir transmissão entre as portas 1 e 2 "
            "com o comando scan do firmware.\n\n"
            "TDR para cabos: exige dados complexos em frequência, largura de banda "
            "adequada e processamento validado.\n\n"
            "Calibração assistida: depende de sequência confirmada para o H4 e o "
            "firmware instalado.\n\n"
            "Bluetooth/BLE: recurso experimental futuro, com módulo externo e "
            "firmware específico; não presuma Bluetooth integrado no H4.\n\n"
            "Esses recursos não são simulados com dados incompletos."
        )
        main.Add(text, 1, wx.EXPAND | wx.ALL, 12)
        self.SetSizer(main)
