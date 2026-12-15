from __future__ import annotations

import math
from typing import TYPE_CHECKING

import wx

from ...application.analysis import format_analysis, format_comparison
from ...domain.formatting import format_measurement_summary
from ..util import copy_text, parse_mhz

if TYPE_CHECKING:
    from ..main_frame import MainFrame


class AntennaPanel(wx.Panel):
    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent)
        self.frame = frame
        self._build()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

        form_box_ctrl = wx.StaticBox(self, label="Parâmetros da análise")
        form_box = wx.StaticBoxSizer(form_box_ctrl, wx.VERTICAL)
        row = wx.BoxSizer(wx.HORIZONTAL)
        target_label = wx.StaticText(
            form_box_ctrl, label="Frequência-alvo (MHz):"
        )
        self.target_field = wx.TextCtrl(
            form_box_ctrl, name="Frequência-alvo da antena em MHz"
        )
        self.target_field.SetName("Frequência-alvo da antena em MHz")
        limit_label = wx.StaticText(form_box_ctrl, label="Limite de ROE:")
        self.limit_choice = wx.ComboBox(
            form_box_ctrl,
            choices=["1.5:1", "2.0:1", "2.5:1", "3.0:1"],
            value="2.0:1",
            style=wx.CB_DROPDOWN,
            name="Limite de ROE para largura de banda",
        )
        self.limit_choice.SetName("Limite de ROE para largura de banda")
        row.Add(target_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        row.Add(self.target_field, 0, wx.RIGHT, 12)
        row.Add(limit_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        row.Add(self.limit_choice, 0)
        form_box.Add(row, 0, wx.EXPAND | wx.ALL, 6)

        button_row = wx.BoxSizer(wx.HORIZONTAL)
        self.analyze_button = wx.Button(
            form_box_ctrl, label="Analisar medição atual", name="Analisar antena"
        )
        self.compare_button = wx.Button(
            form_box_ctrl,
            label="Comparar com arquivo...",
            name="Comparar com outra medição",
        )
        self.copy_button = wx.Button(
            form_box_ctrl, label="Copiar análise", name="Copiar análise"
        )
        button_row.Add(self.analyze_button, 0, wx.RIGHT, 8)
        button_row.Add(self.compare_button, 0, wx.RIGHT, 8)
        button_row.Add(self.copy_button, 0)
        form_box.Add(button_row, 0, wx.ALL, 6)
        main.Add(form_box, 0, wx.EXPAND | wx.ALL, 8)

        result_box_ctrl = wx.StaticBox(self, label="Resultado da análise")
        result_box = wx.StaticBoxSizer(result_box_ctrl, wx.VERTICAL)
        self.result_text = wx.TextCtrl(
            result_box_ctrl,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Resultado da análise de antena",
        )
        self.result_text.SetName("Resultado da análise de antena")
        result_box.Add(self.result_text, 1, wx.EXPAND | wx.ALL, 6)
        main.Add(result_box, 1, wx.EXPAND | wx.ALL, 8)

        note = wx.StaticText(
            self,
            label=(
                "A análise considera apenas os pontos medidos. Interpolações e "
                "estimativas são identificadas. O resultado depende da calibração, "
                "cabos, conectores, montagem e ambiente."
            ),
        )
        note.Wrap(760)
        main.Add(note, 0, wx.ALL, 12)

        self.SetSizer(main)
        self.analyze_button.Bind(wx.EVT_BUTTON, self._on_analyze)
        self.compare_button.Bind(wx.EVT_BUTTON, self._on_compare)
        self.copy_button.Bind(wx.EVT_BUTTON, self._on_copy)
        self.set_measurement(None)

    def set_measurement(self, measurement) -> None:
        enabled = measurement is not None
        self.analyze_button.Enable(enabled)
        self.compare_button.Enable(enabled)
        self.copy_button.Enable(enabled)
        if enabled:
            self.target_field.SetValue(
                f"{measurement.config.center_hz / 1e6:.6f}".rstrip("0").rstrip(".")
            )
        else:
            self.target_field.SetValue("")
            self.result_text.SetValue(
                "Faça ou carregue uma medição para analisar a antena."
            )

    def _parse_limit(self) -> float:
        text = self.limit_choice.GetValue().strip().replace(",", ".")
        if ":" in text:
            text = text.split(":", 1)[0]
        try:
            limit = float(text)
        except ValueError as exc:
            raise ValueError(
                "Limite de ROE inválido. Use um número maior que 1, por exemplo 2.0."
            ) from exc
        if not math.isfinite(limit) or limit <= 1.0:
            raise ValueError("O limite de ROE deve ser maior que 1:1.")
        return limit

    def _parse_target(self) -> int | None:
        text = self.target_field.GetValue().strip()
        if not text:
            return None
        return parse_mhz(text, "a frequência-alvo")

    def _on_analyze(self, event: wx.CommandEvent) -> None:
        try:
            target = self._parse_target()
            limit = self._parse_limit()
            result = self.frame.controller.analyze(target, limit)
        except Exception as exc:
            self.frame.show_error(str(exc))
            return
        text = format_analysis(result, self.frame.settings.decimal_places)
        self.result_text.SetValue(text)
        self.result_text.SetInsertionPoint(0)
        self.frame.log(
            f"Análise concluída. Menor ROE {result.min_swr:.3f}:1 em "
            f"{result.min_frequency_hz / 1e6:.6f} MHz.",
            "info",
        )

    def _on_compare(self, event: wx.CommandEvent) -> None:
        if self.frame.measurement is None:
            self.frame.show_error("Não há medição atual para comparar.")
            return
        try:
            limit = self._parse_limit()
            target = self._parse_target()
        except ValueError as exc:
            self.frame.show_error(str(exc))
            return
        path = self.frame.ask_open_measurement()
        if not path:
            return
        try:
            other, result = self.frame.controller.compare_with(path, target, limit)
        except Exception as exc:
            self.frame.show_error(str(exc))
            return
        text = "\n\n".join(
            [
                format_comparison(result, self.frame.settings.decimal_places),
                "Primeira medição",
                format_measurement_summary(
                    self.frame.measurement, self.frame.settings.decimal_places
                ),
                "Segunda medição",
                format_measurement_summary(
                    other, self.frame.settings.decimal_places
                ),
            ]
        )
        self.result_text.SetValue(text)
        self.result_text.SetInsertionPoint(0)
        self.frame.log("Comparação de medições concluída.", "info")

    def _on_copy(self, event: wx.CommandEvent) -> None:
        copy_text(self.result_text.GetValue())
        self.frame.log("Análise copiada para a área de transferência.", "info")
