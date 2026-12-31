from __future__ import annotations

import math
from typing import TYPE_CHECKING

import wx

from ...application.analysis import format_analysis, format_comparison
from ...domain.calculations import min_swr_point, sort_points, swr_from_gamma
from ...domain.formatting import format_measurement_summary, format_swr
from ..analysis_graph import AnalysisGraphPanel
from ..util import (
    apply_display_to_window,
    copy_text,
    parse_mhz,
    wrap_text_for_control,
)

if TYPE_CHECKING:
    from ..main_frame import MainFrame


class AntennaPanel(wx.ScrolledWindow):
    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent, style=wx.VSCROLL | wx.HSCROLL)
        self.SetName("Painel de análise de antena")
        self.SetScrollRate(0, 12)
        self.frame = frame
        self._analysis_result = None
        self._build()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)
        self.main_sizer = main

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

        # A seção gráfica só é criada quando o usuário habilita os gráficos.
        self.graph_section: wx.Panel | None = None
        self.graph_description: wx.StaticText | None = None
        self.graph: AnalysisGraphPanel | None = None
        self._graph_description_text = ""
        self._graph_wrap_key = None

        result_box_ctrl = wx.StaticBox(self, label="Resultado da análise")
        result_box = wx.StaticBoxSizer(result_box_ctrl, wx.VERTICAL)
        self.result_text = wx.TextCtrl(
            result_box_ctrl,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Resultado da análise de antena",
        )
        self.result_text.SetName("Resultado da análise de antena")
        self.result_text.SetMinSize((-1, 70))
        result_box.Add(self.result_text, 1, wx.EXPAND | wx.ALL, 6)
        main.Add(result_box, 1, wx.EXPAND | wx.ALL, 8)

        self._note_raw_text = (
            "A análise considera apenas os pontos medidos. Interpolações e "
            "estimativas são identificadas. O resultado depende da calibração, "
            "cabos, conectores, montagem e ambiente."
        )
        self.note_text = wx.StaticText(self, label=self._note_raw_text)
        main.Add(self.note_text, 0, wx.ALL, 12)

        self.SetSizer(main)
        self.analyze_button.Bind(wx.EVT_BUTTON, self._on_analyze)
        self.compare_button.Bind(wx.EVT_BUTTON, self._on_compare)
        self.copy_button.Bind(wx.EVT_BUTTON, self._on_copy)
        self.set_measurement(None)

    def set_measurement(self, measurement) -> None:
        self._analysis_result = None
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
        self.refresh_graph_visibility()

    def _on_graph_size(self, event: wx.SizeEvent) -> None:
        event.Skip()
        self.rewrap_text()

    def _graph_min_height(self) -> int:
        point_size = max(11, int(self.frame.settings.font_size))
        return max(210, int(point_size * 11.5 + 20))

    def _ensure_graph_section(self) -> None:
        if self.graph_section is not None:
            return
        section = wx.Panel(self, name="Seção do gráfico da análise")
        graph_box_ctrl = wx.StaticBox(
            section, label="Gráfico da análise (ROE × frequência)"
        )
        graph_box = wx.StaticBoxSizer(graph_box_ctrl, wx.VERTICAL)
        self.graph_description = wx.StaticText(
            graph_box_ctrl,
            label="",
            name="Descrição do gráfico da análise",
        )
        self.graph_description.SetName("Descrição do gráfico da análise")
        graph_box.Add(
            self.graph_description,
            0,
            wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP,
            6,
        )
        self.graph = AnalysisGraphPanel(graph_box_ctrl, self.frame)
        self.graph.SetMinSize((-1, self._graph_min_height()))
        graph_box.Add(self.graph, 1, wx.EXPAND | wx.ALL, 6)
        graph_section_sizer = wx.BoxSizer(wx.VERTICAL)
        graph_section_sizer.Add(graph_box, 1, wx.EXPAND | wx.ALL, 2)
        section.SetSizer(graph_section_sizer)
        apply_display_to_window(section, self.frame.settings)
        self.graph_section = section
        self.main_sizer.Insert(
            1, section, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8
        )
        section.Bind(wx.EVT_SIZE, self._on_graph_size)
        self._graph_wrap_key = None

    def _destroy_graph_section(self) -> None:
        if self.graph_section is None:
            return
        if self.graph is not None:
            self.graph.set_data(None)
        self.main_sizer.Detach(self.graph_section)
        self.graph_section.Destroy()
        self.graph_section = None
        self.graph_description = None
        self.graph = None
        self._graph_description_text = ""
        self._graph_wrap_key = None

    def rewrap_text(self) -> None:
        note_width = max(240, self.GetClientSize().width - 40)
        if self.graph_section is not None and self.graph_description is not None:
            width = max(240, self.GetClientSize().width - 64)
            key = (
                width,
                note_width,
                self.graph_description.GetFont().GetPointSize(),
                self._graph_description_text,
                self.note_text.GetFont().GetPointSize(),
            )
        else:
            width = None
            key = (
                None,
                note_width,
                self.note_text.GetFont().GetPointSize(),
            )
        if getattr(self, "_graph_wrap_key", None) == key:
            return
        self._graph_wrap_key = key
        if self.graph_description is not None and width is not None:
            self.graph_description.SetLabel(
                wrap_text_for_control(
                    self.graph_description, self._graph_description_text, width
                )
            )
        self.note_text.SetLabel(
            wrap_text_for_control(
                self.note_text, self._note_raw_text, note_width
            )
        )
        self.Layout()
        self.FitInside()

    def refresh_graph_visibility(self) -> None:
        show = bool(self.frame.settings.show_analysis_graph)
        if show:
            self._ensure_graph_section()
            if self.graph is not None:
                self.graph.SetMinSize((-1, self._graph_min_height()))
            self._refresh_graph()
            if self.graph_section is not None:
                self.graph_section.Layout()
        else:
            self._destroy_graph_section()
        self.Layout()
        self.FitInside()

    def _refresh_graph(self) -> None:
        if self.graph is None:
            return
        measurement = self.frame.measurement
        if measurement is None or not measurement.points:
            self._graph_description_text = (
                "Gráfico de ROE por frequência sem medição. Faça ou carregue "
                "uma medição para exibir o gráfico."
            )
            self._graph_wrap_key = None
            self.rewrap_text()
            self.graph.set_data(None)
            return
        try:
            limit = self._parse_limit()
        except ValueError:
            limit = 2.0
        try:
            target = self._parse_target()
        except ValueError:
            target = None
        result = self._analysis_result
        self.graph.set_data(measurement, result, limit, target)
        self._graph_description_text = self._build_graph_description(
            measurement, result, limit, target
        )
        self._graph_wrap_key = None
        self.rewrap_text()

    def _build_graph_description(
        self, measurement, result, limit: float, target: int | None
    ) -> str:
        points = sort_points(list(measurement.points))
        if not points:
            return "Gráfico sem pontos de medição."
        start_hz = points[0].frequency_hz
        stop_hz = points[-1].frequency_hz
        parts = [
            "Gráfico de ROE por frequência, "
            f"de {start_hz / 1e6:.2f} a {stop_hz / 1e6:.2f} MHz.",
            "Linha grossa: ROE medida.",
            f"Linha tracejada: limite {format_swr(limit)}.",
        ]
        if result is not None:
            parts.append(
                "Menor ROE: "
                f"{format_swr(result.min_swr)} em "
                f"{result.min_frequency_hz / 1e6:.2f} MHz."
            )
            band_start = getattr(result, "band_start_hz", None)
            band_end = getattr(result, "band_end_hz", None)
            if band_start is not None and band_end is not None:
                parts.append(
                    "Faixa dentro do limite (área destacada): "
                    f"{band_start / 1e6:.2f} a {band_end / 1e6:.2f} MHz."
                )
        else:
            best = min_swr_point(points)
            if best is not None:
                best_point, best_swr = best
                parts.append(
                    "Menor ROE: "
                    f"{format_swr(best_swr)} em "
                    f"{best_point.frequency_hz / 1e6:.2f} MHz."
                )
        if target is not None:
            parts.append(f"Frequência-alvo: {target / 1e6:.2f} MHz.")
        finite_values = [
            value
            for value in (swr_from_gamma(point.s11) for point in points)
            if math.isfinite(value)
        ]
        if finite_values and max(finite_values) > 10.0:
            parts.append(
                "No desenho, valores de ROE acima de 10.0:1 ficam no topo."
            )
        return " ".join(parts)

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
        self._analysis_result = result
        text = format_analysis(result, self.frame.settings.decimal_places)
        self.result_text.SetValue(text)
        self.result_text.SetInsertionPoint(0)
        self.refresh_graph_visibility()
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
