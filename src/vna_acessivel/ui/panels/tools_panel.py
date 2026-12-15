from __future__ import annotations

from typing import TYPE_CHECKING

import wx

from ... import APP_VERSION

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
            name="Ferramentas e atualizações",
        )
        text.SetName("Ferramentas e atualizações")
        text.SetValue(
            f"VNA Acessível — versão {APP_VERSION}\n\n"
            "Atualizações: o programa instalado verifica sozinho, ao abrir, se há "
            "uma versão nova publicada no GitHub Releases. Quando houver, ele "
            "pergunta se você quer baixar e instalar. Você também pode verificar "
            "a qualquer momento pelo botão abaixo ou pelo menu Ferramentas > "
            "Verificar atualizações.\n\n"
            "Recursos avançados ainda não implementados\n\n"
            "S21: disponível na aba S21 para medir transmissão entre as portas 1 e 2 "
            "com o comando scan do firmware.\n\n"
            "TDR para cabos: exige dados complexos em frequência, largura de banda "
            "adequada e processamento validado.\n\n"
            "Bluetooth/BLE: recurso experimental futuro, com módulo externo e "
            "firmware específico; não presuma Bluetooth integrado no H4.\n\n"
            "Esses recursos não são simulados com dados incompletos."
        )
        main.Add(text, 1, wx.EXPAND | wx.ALL, 12)
        self.update_button = wx.Button(
            self, label="Verificar atualizações", name="Verificar atualizações"
        )
        self.update_button.SetName("Verificar atualizações")
        self.update_button.Bind(
            wx.EVT_BUTTON, lambda event: self.frame.start_update_check(manual=True)
        )
        main.Add(self.update_button, 0, wx.ALL, 12)
        self.SetSizer(main)
