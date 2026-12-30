from __future__ import annotations

import threading
import wx


class DiagnosticsDialog(wx.Dialog):
    def __init__(self, parent: wx.Window, frame) -> None:
        super().__init__(parent, title="Diagnóstico e relatórios de erro", size=(860, 680))
        self.frame = frame
        self.diagnostics = frame.diagnostics
        self._reports: list[dict] = []

        main = wx.BoxSizer(wx.VERTICAL)
        self.summary_text = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Resumo do diagnóstico",
        )
        self.summary_text.SetName("Resumo do diagnóstico")
        self.summary_text.SetMinSize((-1, 110))
        main.Add(self.summary_text, 0, wx.EXPAND | wx.ALL, 10)

        self.status_text = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Estado do envio dos relatórios",
        )
        self.status_text.SetName("Estado do envio dos relatórios")
        self.status_text.SetMinSize((-1, 48))
        main.Add(self.status_text, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        buttons = wx.BoxSizer(wx.VERTICAL)
        self.send_button = wx.Button(
            self,
            label="Enviar relatórios pendentes agora",
            name="Enviar relatórios pendentes agora",
        )
        self.send_button.SetName("Enviar relatórios pendentes agora")
        buttons.Add(self.send_button, 0, wx.EXPAND | wx.ALL, 4)

        self.manual_button = wx.Button(
            self,
            label="Gerar relatório manual (ver antes de enviar)",
            name="Gerar relatório manual",
        )
        self.manual_button.SetName("Gerar relatório manual")
        buttons.Add(self.manual_button, 0, wx.EXPAND | wx.ALL, 4)

        self.view_button = wx.Button(
            self,
            label="Ver relatório selecionado",
            name="Ver relatório selecionado",
        )
        self.view_button.SetName("Ver relatório selecionado")
        buttons.Add(self.view_button, 0, wx.EXPAND | wx.ALL, 4)

        self.clear_sent_button = wx.Button(
            self,
            label="Remover relatórios já enviados",
            name="Remover relatórios já enviados",
        )
        self.clear_sent_button.SetName("Remover relatórios já enviados")
        buttons.Add(self.clear_sent_button, 0, wx.EXPAND | wx.ALL, 4)

        self.clear_all_button = wx.Button(
            self,
            label="Apagar todos os relatórios locais",
            name="Apagar todos os relatórios locais",
        )
        self.clear_all_button.SetName("Apagar todos os relatórios locais")
        buttons.Add(self.clear_all_button, 0, wx.EXPAND | wx.ALL, 4)

        self.close_button = wx.Button(self, wx.ID_CANCEL, "Fechar", name="Fechar")
        self.close_button.SetName("Fechar")
        buttons.Add(self.close_button, 0, wx.EXPAND | wx.ALL, 4)
        main.Add(buttons, 0, wx.LEFT | wx.RIGHT, 10)

        self.report_list = wx.ListBox(
            self,
            style=wx.LB_SINGLE,
            name="Relatórios guardados no computador",
        )
        self.report_list.SetName("Relatórios guardados no computador")
        self.report_list.SetMinSize((-1, 100))
        main.Add(self.report_list, 0, wx.EXPAND | wx.ALL, 10)

        self.preview_text = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Conteúdo do relatório",
        )
        self.preview_text.SetName("Conteúdo do relatório")
        main.Add(self.preview_text, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        self.SetSizer(main)
        self.send_button.Bind(wx.EVT_BUTTON, self._on_send_pending)
        self.manual_button.Bind(wx.EVT_BUTTON, self._on_manual_report)
        self.view_button.Bind(wx.EVT_BUTTON, self._on_view_selected)
        self.clear_sent_button.Bind(wx.EVT_BUTTON, self._on_clear_sent)
        self.clear_all_button.Bind(wx.EVT_BUTTON, self._on_clear_all)
        self.close_button.Bind(wx.EVT_BUTTON, lambda event: self.EndModal(wx.ID_CANCEL))
        self.report_list.Bind(wx.EVT_LISTBOX, self._on_select)
        self.refresh_state()
        first = self.report_list.GetSelection()
        if first != wx.NOT_FOUND:
            self._show_report(self._reports[first])

    def refresh_state(self) -> None:
        self._reports = self.diagnostics.list_reports()
        pending = sum(1 for item in self._reports if item["state"].get("status") == "PENDING")
        sent = sum(1 for item in self._reports if item["state"].get("status") == "SENT")
        failed = sum(1 for item in self._reports if item["state"].get("status") == "FAILED")
        endpoint = self.diagnostics.uploader.endpoint or "não configurado neste build"
        auto = "ligado" if self.frame.settings.send_diagnostics else "desligado"
        summary = (
            "Serviço de diagnóstico: " + endpoint + "\n"
            f"Envio automático de relatórios: {auto}\n"
            f"Identificador da instalação: {self.diagnostics.install_id}\n"
            f"Relatórios locais: {len(self._reports)} no total; "
            f"{pending} aguardando envio; {sent} enviado(s); {failed} com falha.\n"
            "Os relatórios são enviados ao GitHub e viram issues para análise. "
            "Tokens, senhas, e-mails e caminhos pessoais são removidos."
        )
        self.summary_text.SetValue(summary)
        selected = self.report_list.GetSelection()
        self.report_list.Clear()
        for item in self._reports:
            report = item["report"]
            state = item["state"]
            status = state.get("status", "PENDING")
            status_text = {
                "PENDING": "Aguardando envio",
                "SENT": "Enviado" + (f" (issue {state.get('issue_number')})" if state.get("issue_number") else ""),
                "FAILED": "Falha no envio",
            }.get(status, status)
            when = report.get("created_at_ms", 0)
            import time

            stamp = time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(int(when) / 1000))
            label = f"{stamp} — {report.get('category', '')} — {status_text}"
            if state.get("last_error"):
                label += f" — {state['last_error']}"
            self.report_list.Append(label)
        if self._reports:
            index = min(selected if 0 <= selected < len(self._reports) else 0, len(self._reports) - 1)
            self.report_list.SetSelection(index)
            self._show_report(self._reports[index])
        else:
            self.preview_text.SetValue("Nenhum relatório guardado neste computador.")

    def _selected_item(self) -> dict | None:
        index = self.report_list.GetSelection()
        if 0 <= index < len(self._reports):
            return self._reports[index]
        return None

    def _show_report(self, item: dict) -> None:
        self.preview_text.SetValue(self.diagnostics.report_text(item["report"]))

    def _on_select(self, event: wx.CommandEvent) -> None:
        item = self._selected_item()
        if item is not None:
            self._show_report(item)

    def _on_view_selected(self, event: wx.CommandEvent) -> None:
        item = self._selected_item()
        if item is None:
            self.status_text.SetValue("Nenhum relatório para mostrar.")
            return
        self._show_report(item)
        self.status_text.SetValue("Relatório selecionado mostrado abaixo.")

    def _on_send_pending(self, event: wx.CommandEvent) -> None:
        self.send_button.Disable()
        self.status_text.SetValue("Enviando relatórios pendentes...")

        def work() -> None:
            sent, failed, message = self.diagnostics.upload_pending(force_all=True)
            wx.CallAfter(self._send_finished, sent, failed, message)

        threading.Thread(target=work, daemon=True, name="vna-diagnostics-send").start()

    def _send_finished(self, sent: int, failed: int, message: str) -> None:
        if not self:
            return
        self.send_button.Enable()
        if message:
            self.status_text.SetValue(message)
        else:
            self.status_text.SetValue("Tentativa de envio concluída.")
        self.refresh_state()

    def _on_manual_report(self, event: wx.CommandEvent) -> None:
        report = self.diagnostics.create_report(
            "manual_report",
            "manual",
            "Relatório manual gerado pelo usuário.",
            simulated=self.diagnostics.simulated,
        )
        self.refresh_state()
        self.preview_text.SetValue(self.diagnostics.report_text(report))
        if not self.frame.settings.send_diagnostics:
            self.status_text.SetValue(
                "Relatório manual guardado. O envio automático está desligado nas configurações."
            )
            return
        answer = wx.MessageBox(
            "Relatório manual criado e mostrado abaixo.\n\nDeseja enviar agora?",
            "Enviar relatório manual",
            wx.YES_NO | wx.ICON_QUESTION,
            self,
        )
        if answer == wx.YES:
            self._on_send_pending(event)

    def _on_clear_sent(self, event: wx.CommandEvent) -> None:
        count = self.diagnostics.clear_sent_reports()
        self.status_text.SetValue(f"{count} relatório(s) já enviado(s) removido(s).")
        self.refresh_state()

    def _on_clear_all(self, event: wx.CommandEvent) -> None:
        count = len(self._reports)
        if count == 0:
            self.status_text.SetValue("Nenhum relatório guardado para apagar.")
            return
        answer = wx.MessageBox(
            f"Apagar todos os {count} relatório(s) guardados neste computador? "
            "Relatórios já enviados continuam no GitHub. Esta ação não pode ser desfeita.",
            "Apagar todos os relatórios",
            wx.YES_NO | wx.ICON_WARNING,
            self,
        )
        if answer != wx.YES:
            return
        removed = self.diagnostics.clear_all_reports()
        self.status_text.SetValue(f"{removed} relatório(s) local(is) apagado(s).")
        self.refresh_state()
