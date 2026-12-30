from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import wx

from ..domain.models import SdFile

if TYPE_CHECKING:
    from .main_frame import MainFrame


def format_file_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} bytes"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024.0:.1f} KB"
    return f"{size_bytes / (1024.0 * 1024.0):.2f} MB"


class SdCardDialog(wx.Dialog):
    """Painel acessível do cartão microSD do NanoVNA."""

    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(
            parent,
            title="Cartão SD do NanoVNA",
            name="Cartão SD do NanoVNA",
            size=(820, 640),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.frame = frame
        self.files: list[SdFile] = []
        self._busy = False
        self._closing = False
        self._build()
        self.SetMinSize((640, 480))
        self.CentreOnParent()
        self.refresh_equipment()
        self.update_controls()
        wx.CallAfter(self.refresh_files, False)

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

        explanation = wx.TextCtrl(
            self,
            value=(
                "O slot microSD do NanoVNA serve para guardar calibrações (.cal), "
                "medições S1P/S2P, capturas de tela, despejo de firmware e scripts.\n\n"
                "Pelo console USB do firmware 1.2.44 existem somente os comandos "
                "sd_list, sd_read e sd_delete. Não existe sd_write. Para salvar, "
                "abrir ou carregar um arquivo .cal, use o menu SD CARD do próprio "
                "NanoVNA.\n\n"
                "Este painel lista, baixa com os bytes originais e exclui arquivos "
                "do cartão. Nomes com espaços, aspas, caracteres de controle ou "
                "mais de 48 caracteres não são aceitos pelo console."
            ),
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Explicação sobre o cartão SD do NanoVNA",
        )
        explanation.SetName("Explicação sobre o cartão SD do NanoVNA")
        explanation.SetMinSize((-1, 120))
        main.Add(explanation, 0, wx.EXPAND | wx.ALL, 10)

        self.equipment_text = wx.StaticText(
            self,
            label="Equipamento: desconectado.",
            name="Equipamento do cartão SD",
        )
        main.Add(self.equipment_text, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        self.status_text = wx.StaticText(
            self,
            label="Conecte o equipamento para acessar o cartão SD.",
            name="Status do cartão SD",
        )
        self.status_text.SetName("Status do cartão SD")
        main.Add(self.status_text, 0, wx.EXPAND | wx.ALL, 10)

        self.list_ctrl = wx.ListCtrl(
            self,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SIMPLE,
            name="Arquivos do cartão SD",
        )
        self.list_ctrl.SetName("Arquivos do cartão SD")
        self.list_ctrl.InsertColumn(0, "Nome", width=420)
        self.list_ctrl.InsertColumn(1, "Tamanho", width=160)
        main.Add(self.list_ctrl, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.refresh_button = wx.Button(
            self,
            label="Atualizar lista",
            name="Atualizar lista de arquivos do cartão SD",
        )
        self.refresh_button.SetName("Atualizar lista de arquivos do cartão SD")
        self.download_button = wx.Button(
            self,
            label="Baixar arquivo selecionado",
            name="Baixar arquivo selecionado do cartão SD",
        )
        self.download_button.SetName("Baixar arquivo selecionado do cartão SD")
        self.delete_button = wx.Button(
            self,
            label="Excluir arquivo selecionado",
            name="Excluir arquivo selecionado do cartão SD",
        )
        self.delete_button.SetName("Excluir arquivo selecionado do cartão SD")
        self.close_button = wx.Button(
            self, wx.ID_CANCEL, "Fechar", name="Fechar cartão SD"
        )
        self.close_button.SetName("Fechar cartão SD")
        buttons.Add(self.refresh_button, 0, wx.RIGHT, 8)
        buttons.Add(self.download_button, 0, wx.RIGHT, 8)
        buttons.Add(self.delete_button, 0, wx.RIGHT, 8)
        buttons.AddStretchSpacer(1)
        buttons.Add(self.close_button, 0)
        main.Add(buttons, 0, wx.EXPAND | wx.ALL, 10)

        self.SetSizer(main)
        self.list_ctrl.Bind(wx.EVT_LIST_ITEM_SELECTED, self._on_select)
        self.list_ctrl.Bind(wx.EVT_LIST_ITEM_DESELECTED, self._on_select)
        self.refresh_button.Bind(
            wx.EVT_BUTTON, lambda event: self.refresh_files(True)
        )
        self.download_button.Bind(wx.EVT_BUTTON, self._on_download)
        self.delete_button.Bind(wx.EVT_BUTTON, self._on_delete)
        self.close_button.Bind(wx.EVT_BUTTON, self._on_close_button)
        self.Bind(wx.EVT_CLOSE, self._on_close_event)

    def _on_select(self, event: wx.ListEvent) -> None:
        self.update_controls()

    def _on_close_button(self, event: wx.CommandEvent) -> None:
        self._close_dialog()

    def _on_close_event(self, event: wx.CloseEvent) -> None:
        self._close_dialog()

    def _close_dialog(self) -> None:
        self._closing = True
        if self.IsModal():
            self.EndModal(wx.ID_CANCEL)
        else:
            self.Destroy()

    def refresh_equipment(self) -> None:
        controller = self.frame.controller
        info = controller.device_info
        if controller.is_connected and info is not None:
            port = controller.connected_port or "não informada"
            self.equipment_text.SetLabel(
                f"Equipamento: {info.model}; firmware {info.firmware}; "
                f"porta {port}; conectado."
            )
        else:
            self.equipment_text.SetLabel("Equipamento: desconectado.")

    def selected_file(self) -> SdFile | None:
        index = self.list_ctrl.GetFirstSelected()
        if index < 0 or index >= len(self.files):
            return None
        return self.files[index]

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.update_controls()

    def update_controls(self) -> None:
        connected = self.frame.controller.is_connected
        enabled = connected and not self._busy and not self._closing
        self.refresh_button.Enable(enabled)
        has_selection = self.selected_file() is not None
        self.download_button.Enable(enabled and has_selection)
        self.delete_button.Enable(enabled and has_selection)
        self.close_button.Enable(not self._busy)

    def set_status(self, message: str) -> None:
        self.status_text.SetLabel(message)

    def _show_card_error(self, message: str) -> None:
        text = (message or "").strip().lower()
        if not text.startswith(("conecte o equipamento", "este firmware não oferece")):
            try:
                self.frame.report_error("app_error", "sd_card", message)
            except Exception:
                pass
        wx.MessageBox(message, "Cartão SD", wx.OK | wx.ICON_ERROR, self)

    def refresh_files(
        self, show_errors: bool = False, success_message: str | None = None
    ) -> None:
        if self._busy or self._closing:
            return
        controller = self.frame.controller
        self.refresh_equipment()
        if not controller.is_connected:
            message = "Conecte o equipamento para acessar o cartão SD."
            self.set_status(message)
            if show_errors:
                self._show_card_error(message)
            return
        capabilities = controller.capabilities
        if capabilities is not None and not capabilities.supports_sd_card:
            message = (
                "Este firmware não oferece os comandos sd_list e sd_read "
                "para acessar o cartão SD."
            )
            self.files = []
            self.list_ctrl.DeleteAllItems()
            self.set_status(message)
            self.update_controls()
            if show_errors:
                self._show_card_error(message)
            return
        self.set_busy(True)
        self.set_status("Lendo a lista de arquivos do cartão SD...")

        def work() -> None:
            try:
                files = controller.list_sd_files()
            except Exception as exc:
                message = str(exc) or "Falha ao ler o cartão SD."
                wx.CallAfter(self._refresh_failed, message, show_errors)
            else:
                wx.CallAfter(self._refresh_done, files, success_message)

        threading.Thread(target=work, daemon=True, name="vna-sd-list").start()

    def _refresh_failed(self, message: str, show_errors: bool) -> None:
        if self._closing:
            return
        self.set_busy(False)
        self.files = []
        self.list_ctrl.DeleteAllItems()
        self.set_status(message)
        self.update_controls()
        self.frame.log(f"Cartão SD: {message}", "erro")
        if show_errors:
            self._show_card_error(message)

    def _refresh_done(
        self, files: list[SdFile], success_message: str | None
    ) -> None:
        if self._closing:
            return
        self.set_busy(False)
        self.files = list(files)
        self.list_ctrl.DeleteAllItems()
        for index, file in enumerate(self.files):
            row = self.list_ctrl.InsertItem(index, file.name)
            self.list_ctrl.SetItem(row, 1, format_file_size(file.size_bytes))
        if success_message:
            message = success_message
        elif not self.files:
            message = "Nenhum arquivo encontrado no cartão SD."
        else:
            message = (
                f"{len(self.files)} arquivo(s) encontrado(s) no cartão SD."
            )
        self.set_status(message)
        self.update_controls()

    def _on_download(self, event: wx.CommandEvent) -> None:
        if self._busy:
            return
        file = self.selected_file()
        if file is None:
            message = "Selecione um arquivo para baixar."
            self.set_status(message)
            return
        controller = self.frame.controller
        if not controller.is_connected:
            message = "Conecte o equipamento para baixar o arquivo."
            self.set_status(message)
            self._show_card_error(message)
            return
        dialog = wx.FileDialog(
            self,
            "Salvar arquivo do cartão SD",
            defaultDir=self.frame.settings.last_directory,
            defaultFile=file.name,
            wildcard="Todos os arquivos (*.*)|*.*",
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        )
        try:
            if dialog.ShowModal() != wx.ID_OK:
                self.set_status("Operação cancelada.")
                return
            path = dialog.GetPath()
        finally:
            dialog.Destroy()
        self.frame._remember_directory(path)
        self.set_busy(True)
        self.set_status(
            f"Baixando {file.name} ({format_file_size(file.size_bytes)})..."
        )

        def work() -> None:
            try:
                data = controller.read_sd_file(file.name)
                with open(path, "wb") as handle:
                    handle.write(data)
            except Exception as exc:
                message = str(exc) or f"Falha ao baixar {file.name}."
                wx.CallAfter(self._download_failed, message)
            else:
                wx.CallAfter(
                    self._download_done, file.name, path, len(data)
                )

        threading.Thread(target=work, daemon=True, name="vna-sd-download").start()

    def _download_failed(self, message: str) -> None:
        if self._closing:
            return
        self.set_busy(False)
        self.set_status(message)
        self.frame.log(f"Cartão SD: {message}", "erro")
        self._show_card_error(message)

    def _download_done(self, name: str, path: str, size: int) -> None:
        if self._closing:
            return
        self.set_busy(False)
        message = (
            f"Arquivo {name} salvo em {path} ({format_file_size(size)})."
        )
        self.set_status(message)
        self.frame.log(message, "info")

    def confirm_delete(self, name: str) -> bool:
        dialog = wx.Dialog(
            self,
            title="Excluir arquivo do cartão SD",
            name="Confirmar exclusão de arquivo do cartão SD",
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        sizer = wx.BoxSizer(wx.VERTICAL)
        label = wx.StaticText(
            dialog,
            label=f"Excluir \"{name}\" do cartão SD?\nIsto não pode ser desfeito.",
            name="Mensagem de confirmação de exclusão",
        )
        label.Wrap(420)
        sizer.Add(label, 0, wx.ALL, 12)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        delete_button = wx.Button(
            dialog,
            wx.ID_OK,
            "Excluir",
            name="Excluir arquivo do cartão SD definitivamente",
        )
        cancel_button = wx.Button(
            dialog, wx.ID_CANCEL, "Cancelar", name="Cancelar exclusão"
        )
        delete_button.SetDefault()
        cancel_button.SetFocus()
        buttons.Add(delete_button, 0, wx.RIGHT, 8)
        buttons.Add(cancel_button, 0)
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 12)
        dialog.SetSizerAndFit(sizer)
        dialog.SetMinSize((380, 160))
        dialog.CentreOnParent()
        try:
            return dialog.ShowModal() == wx.ID_OK
        finally:
            dialog.Destroy()

    def _on_delete(self, event: wx.CommandEvent) -> None:
        if self._busy:
            return
        file = self.selected_file()
        if file is None:
            message = "Selecione um arquivo para excluir."
            self.set_status(message)
            return
        controller = self.frame.controller
        if not controller.is_connected:
            message = "Conecte o equipamento para excluir o arquivo."
            self.set_status(message)
            self._show_card_error(message)
            return
        if not self.confirm_delete(file.name):
            self.set_status("Exclusão cancelada.")
            self.frame.log(
                f"Exclusão de {file.name} no cartão SD cancelada pelo usuário.",
                "aviso",
            )
            return
        self.set_busy(True)
        self.set_status(f"Excluindo {file.name} do cartão SD...")

        def work() -> None:
            try:
                controller.delete_sd_file(file.name)
            except Exception as exc:
                message = str(exc) or f"Falha ao excluir {file.name}."
                wx.CallAfter(self._delete_failed, message)
            else:
                wx.CallAfter(self._delete_done, file.name)

        threading.Thread(target=work, daemon=True, name="vna-sd-delete").start()

    def _delete_failed(self, message: str) -> None:
        if self._closing:
            return
        self.set_busy(False)
        self.set_status(message)
        self.frame.log(f"Cartão SD: {message}", "erro")
        self._show_card_error(message)

    def _delete_done(self, name: str) -> None:
        if self._closing:
            return
        message = f"Arquivo excluído do cartão SD: {name}."
        self.frame.log(message, "info")
        self.set_busy(False)
        self.refresh_files(show_errors=True, success_message=message)
