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
            "Assistente de calibração: disponível na aba Calibração, com OSL de "
            "1 porta e OSL + THRU + ISOLN de 2 portas.\n\n"
            "Bateria: tensão lida pelo comando vbat e estimativa de carga "
            "Li-ion na aba Equipamento, quando o firmware suportar.\n\n"
            "Cartão microSD: use o botão abaixo para listar, baixar e excluir "
            "arquivos. O console USB do firmware 1.2.44 não tem sd_write; para "
            "salvar, abrir ou carregar .cal, use o menu SD CARD do NanoVNA.\n\n"
            "Diagnóstico e relatórios: o envio automático de relatórios de erro "
            "fica ligado por padrão e pode ser alterado nas Configurações. Use o "
            "botão abaixo ou Ferramentas > Diagnóstico e relatórios de erro para "
            "ver os relatórios e enviar os pendentes.\n\n"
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
        self.sd_button = wx.Button(
            self,
            label="Cartão SD do NanoVNA",
            name="Abrir cartão SD do NanoVNA",
        )
        self.sd_button.SetName("Abrir cartão SD do NanoVNA")
        self.sd_button.Bind(
            wx.EVT_BUTTON, lambda event: self.frame.open_sd_card_dialog()
        )
        main.Add(self.sd_button, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
        self.diagnostics_button = wx.Button(
            self,
            label="Diagnóstico e relatórios de erro",
            name="Abrir diagnóstico e relatórios de erro",
        )
        self.diagnostics_button.SetName("Abrir diagnóstico e relatórios de erro")
        self.diagnostics_button.Bind(
            wx.EVT_BUTTON, lambda event: self.frame.open_diagnostics_dialog()
        )
        main.Add(self.diagnostics_button, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
        self.SetSizer(main)
