from __future__ import annotations

import math

import wx

from ..domain.calculations import (
    group_delay_seconds_at_point,
    min_swr_point,
    sort_points,
    swr_from_gamma,
)
from ..domain.formatting import format_swr
from ..domain.result_fields import FIELD_ORDER
from ..domain.results_accessibility import build_results_view
from .util import contrasting_background, resolve_display_colors

_HOVER_UNITS = {
    "megahertz": "MHz",
    "quilohertz": "kHz",
    "hertz": "Hz",
    "ohms": "ohms",
    "graus": "graus",
    "decibéis": "decibéis",
    "para 1": "para 1",
    "adimensional": "adimensional",
    "nanossegundos": "ns",
    "microssegundos": "µs",
    "milissegundos": "ms",
    "segundos": "s",
}


def resolve_graph_style(settings) -> tuple[wx.Colour, wx.Colour, int]:
    """Cores e tamanho usados no desenho, sem alterar as preferências."""
    fg, bg = resolve_display_colors(settings.font_color, settings.auto_contrast)
    if fg is None:
        fg = wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOWTEXT)
        bg = wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOW)
    elif bg is None:
        bg = contrasting_background(fg)
    assert bg is not None
    return fg, bg, max(11, int(settings.font_size))


class AnalysisGraphPanel(wx.Panel):
    """Gráfico simples de ROE por frequência, com alto contraste e traços grossos."""

    def __init__(self, parent: wx.Window, frame) -> None:
        super().__init__(
            parent,
            name="Gráfico de ROE por frequência",
            style=wx.FULL_REPAINT_ON_RESIZE,
        )
        self.frame = frame
        self.measurement = None
        self.result = None
        self.limit = 2.0
        self.target_hz: int | None = None
        self._hover_index: int | None = None
        self._plot_snapshot: dict | None = None
        self.hover_text = ""
        self.SetName("Gráfico de ROE por frequência")
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetMinSize((-1, 210))
        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_SIZE, self._on_size)
        self.Bind(wx.EVT_MOTION, self._on_motion)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave_window)

    def set_data(
        self,
        measurement,
        result=None,
        limit: float = 2.0,
        target_hz: int | None = None,
    ) -> None:
        self.measurement = measurement
        self.result = result
        self.limit = max(1.05, float(limit))
        self.target_hz = target_hz
        self._hover_index = None
        self._plot_snapshot = None
        self.hover_text = ""
        self.Refresh()

    def _on_size(self, event: wx.SizeEvent) -> None:
        self._plot_snapshot = None
        self.Refresh()
        event.Skip()

    @staticmethod
    def _nearest_point_index(xs: list[int], x: int) -> int:
        return min(range(len(xs)), key=lambda index: abs(xs[index] - x))

    @staticmethod
    def _hover_unit(unit: str) -> str:
        return _HOVER_UNITS.get(unit, unit)

    def hover_lines_for_point(
        self, point, group_delay_seconds: float | None = None
    ) -> tuple[str, ...]:
        """Linhas do ponto medido, filtradas pelos campos selecionados."""
        settings = self.frame.settings
        measurement = self.measurement
        z0 = measurement.z0 if measurement is not None else settings.z0
        view = build_results_view(
            point,
            z0,
            settings.decimal_places,
            group_delay_seconds,
            settings.displayed_result_fields,
        )
        items_by_key = {}
        for category in view.categories:
            for item in category.items:
                items_by_key[item.key] = item
        for item in view.summary:
            items_by_key.setdefault(item.key, item)
        lines = []
        for key in FIELD_ORDER:
            item = items_by_key.get(key)
            if item is None or not item.available:
                continue
            unit = self._hover_unit(item.unit)
            text = f"{item.label}: {item.value}"
            if unit:
                text += f" {unit}"
            lines.append(text + ".")
        return tuple(lines)

    def _set_hover_index(self, index: int | None) -> None:
        snapshot = self._plot_snapshot
        if index is not None and snapshot is not None:
            if not 0 <= index < len(snapshot["points"]):
                index = None
        if index == self._hover_index:
            return
        self._hover_index = index
        if index is None or snapshot is None:
            self.hover_text = ""
        else:
            delays = snapshot.get("group_delays") or []
            delay = delays[index] if index < len(delays) else None
            self.hover_text = "\n".join(
                self.hover_lines_for_point(
                    snapshot["points"][index], delay
                )
            )
        self.Refresh()

    def _on_motion(self, event: wx.MouseEvent) -> None:
        snapshot = self._plot_snapshot
        if snapshot is None:
            event.Skip()
            return
        x, y = event.GetPosition()
        plot_left, plot_top, plot_right, plot_bottom = snapshot["plot"]
        if not (
            plot_left <= x <= plot_right and plot_top <= y <= plot_bottom
        ):
            self._set_hover_index(None)
            event.Skip()
            return
        index = self._nearest_point_index(snapshot["xs"], x)
        self._set_hover_index(index)
        event.Skip()

    def _on_leave_window(self, event: wx.MouseEvent) -> None:
        self._set_hover_index(None)
        event.Skip()

    def _on_paint(self, event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        self._plot_snapshot = None
        settings = self.frame.settings
        fg, bg, point_size = resolve_graph_style(settings)
        dark = bg.Red() < 128
        curve_color = (
            wx.Colour(255, 230, 0) if dark else wx.Colour(0, 0, 0)
        )
        threshold_color = (
            wx.Colour(255, 140, 0) if dark else wx.Colour(200, 0, 0)
        )
        band_color = (
            wx.Colour(0, 70, 0) if dark else wx.Colour(205, 255, 205)
        )
        target_color = (
            wx.Colour(0, 255, 255) if dark else wx.Colour(0, 80, 200)
        )

        dc.SetBackground(wx.Brush(bg))
        dc.Clear()
        dc.SetTextForeground(fg)

        base_font = wx.Font(
            point_size,
            wx.FONTFAMILY_DEFAULT,
            wx.FONTSTYLE_NORMAL,
            wx.FONTWEIGHT_BOLD,
        )
        dc.SetFont(base_font)

        width, height = self.GetClientSize()
        left_margin = 36 + point_size * 4
        right_margin = 24
        top_margin = 22
        bottom_margin = 26 + point_size * 2
        plot_left = left_margin
        plot_top = top_margin
        plot_right = width - right_margin
        plot_bottom = height - bottom_margin
        plot_width = plot_right - plot_left
        plot_height = plot_bottom - plot_top

        if self.measurement is None or not self.measurement.points:
            self._draw_centered(
                dc, "Sem medição para exibir no gráfico.", fg
            )
            return
        if plot_width < 140 or plot_height < 100:
            self._draw_centered(
                dc, "Aumente a janela para ver o gráfico.", fg
            )
            return

        ordered_points = sort_points(list(self.measurement.points))
        points = []
        values = []
        group_delays = []
        for point_index, point in enumerate(ordered_points):
            swr = swr_from_gamma(point.s11)
            if not math.isfinite(swr):
                continue
            points.append(point)
            values.append(swr)
            group_delays.append(
                group_delay_seconds_at_point(ordered_points, point_index)
                if point.s21 is not None
                else None
            )
        if not points:
            self._draw_centered(dc, "Sem pontos válidos para o gráfico.", fg)
            return

        start_hz = points[0].frequency_hz
        stop_hz = points[-1].frequency_hz
        if stop_hz <= start_hz:
            stop_hz = start_hz + 1
        max_swr = max(values)
        y_max = max(self.limit * 1.5, min(10.0, max_swr))
        if y_max <= 1.0:
            y_max = 2.0

        def x_of(hz: int) -> int:
            fraction = (hz - start_hz) / (stop_hz - start_hz)
            fraction = max(0.0, min(1.0, fraction))
            return int(plot_left + fraction * plot_width)

        def y_of(swr: float) -> int:
            clamped = max(1.0, min(y_max, swr))
            fraction = (clamped - 1.0) / (y_max - 1.0)
            return int(plot_bottom - fraction * plot_height)

        # Faixa dentro do limite de ROE, quando houver resultado de análise.
        if self.result is not None:
            band_start = getattr(self.result, "band_start_hz", None)
            band_end = getattr(self.result, "band_end_hz", None)
            if (
                band_start is not None
                and band_end is not None
                and band_end > band_start
            ):
                x1 = x_of(max(start_hz, band_start))
                x2 = x_of(min(stop_hz, band_end))
                if x2 > x1:
                    dc.SetPen(wx.TRANSPARENT_PEN)
                    dc.SetBrush(wx.Brush(band_color))
                    dc.DrawRectangle(
                        x1, plot_top, x2 - x1, plot_bottom - plot_top
                    )
                    dc.SetBrush(wx.TRANSPARENT_BRUSH)

        # Eixos simples.
        axis_pen = wx.Pen(fg, 2, wx.PENSTYLE_SOLID)
        dc.SetPen(axis_pen)
        dc.DrawLine(plot_left, plot_top, plot_left, plot_bottom)
        dc.DrawLine(plot_left, plot_bottom, plot_right, plot_bottom)

        # Linha do limite de ROE.
        limit_y = y_of(self.limit)
        dc.SetPen(
            wx.Pen(threshold_color, 3, wx.PENSTYLE_SHORT_DASH)
        )
        dc.DrawLine(plot_left, limit_y, plot_right, limit_y)
        limit_label = f"Limite {format_swr(self.limit)}"
        tw, th = dc.GetTextExtent(limit_label)
        label_x = max(plot_left + 4, plot_right - tw - 4)
        label_y = limit_y - th - 3
        if label_y < plot_top:
            label_y = limit_y + 3
        self._draw_label_with_background(
            dc, limit_label, label_x, label_y, fg, bg
        )

        # Linha da frequência-alvo, se estiver dentro da faixa.
        if self.target_hz is not None and start_hz <= self.target_hz <= stop_hz:
            target_x = x_of(self.target_hz)
            dc.SetPen(
                wx.Pen(target_color, 2, wx.PENSTYLE_LONG_DASH)
            )
            dc.DrawLine(target_x, plot_top, target_x, plot_bottom)

        # Curva de ROE, com traço grosso.
        pen_width = max(4, point_size // 3)
        dc.SetPen(wx.Pen(curve_color, pen_width, wx.PENSTYLE_SOLID))
        screen_points = [
            (x_of(point.frequency_hz), y_of(swr))
            for point, swr in zip(points, values)
        ]
        self._plot_snapshot = {
            "points": points,
            "values": values,
            "group_delays": group_delays,
            "screen_points": screen_points,
            "xs": [position[0] for position in screen_points],
            "plot": (plot_left, plot_top, plot_right, plot_bottom),
        }
        if self._hover_index is not None and not (
            0 <= self._hover_index < len(points)
        ):
            self._hover_index = None
            self.hover_text = ""
        if len(screen_points) >= 2:
            dc.DrawLines(screen_points)
        else:
            dc.SetBrush(wx.Brush(curve_color))
            dc.DrawCircle(screen_points[0][0], screen_points[0][1], 6)
            dc.SetBrush(wx.TRANSPARENT_BRUSH)

        # Ponto de menor ROE.
        best = min_swr_point(points)
        if best is not None:
            best_point, best_swr = best
            best_x = x_of(best_point.frequency_hz)
            best_y = y_of(best_swr)
            radius = max(6, point_size // 2)
            dc.SetPen(wx.Pen(bg, 2, wx.PENSTYLE_SOLID))
            dc.SetBrush(wx.Brush(curve_color))
            dc.DrawCircle(best_x, best_y, radius)
            dc.SetBrush(wx.TRANSPARENT_BRUSH)
            min_label = (
                f"Menor ROE: {format_swr(best_swr)} em "
                f"{best_point.frequency_hz / 1e6:.2f} MHz"
            )
            tw, th = dc.GetTextExtent(min_label)
            if tw < plot_width - 12:
                self._draw_label_with_background(
                    dc, min_label, plot_left + 6, plot_top + 6, fg, bg
                )

        # Rótulos dos eixos, sem excesso de informação.
        y_top_label = format_swr(y_max, 1)
        tw, th = dc.GetTextExtent(y_top_label)
        dc.DrawText(y_top_label, plot_left - tw - 8, plot_top)
        y_bottom_label = "1.0:1"
        tw, th = dc.GetTextExtent(y_bottom_label)
        dc.DrawText(
            y_bottom_label, plot_left - tw - 8, plot_bottom - th
        )
        start_label = f"{start_hz / 1e6:.2f} MHz"
        stop_label = f"{stop_hz / 1e6:.2f} MHz"
        dc.DrawText(start_label, plot_left, plot_bottom + 8)
        stop_width, _ = dc.GetTextExtent(stop_label)
        dc.DrawText(stop_label, plot_right - stop_width, plot_bottom + 8)
        if plot_width > 360:
            middle_label = f"{(start_hz + stop_hz) / 2e6:.2f} MHz"
            middle_width, _ = dc.GetTextExtent(middle_label)
            dc.DrawText(
                middle_label,
                int(plot_left + (plot_width - middle_width) / 2),
                plot_bottom + 8,
            )

        if self._hover_index is not None:
            self._draw_hover_callout(
                dc,
                point_size,
                fg,
                bg,
                target_color,
                plot_left,
                plot_top,
                plot_right,
                plot_bottom,
            )

    def _draw_hover_callout(
        self,
        dc: wx.DC,
        point_size: int,
        fg: wx.Colour,
        bg: wx.Colour,
        marker_color: wx.Colour,
        plot_left: int,
        plot_top: int,
        plot_right: int,
        plot_bottom: int,
    ) -> None:
        snapshot = self._plot_snapshot
        if snapshot is None or self._hover_index is None:
            return
        index = self._hover_index
        point = snapshot["points"][index]
        swr = snapshot["values"][index]
        hx, hy = snapshot["screen_points"][index]
        radius = max(6, point_size // 2)
        dc.SetPen(wx.Pen(bg, 2, wx.PENSTYLE_SOLID))
        dc.SetBrush(wx.Brush(marker_color))
        dc.DrawCircle(hx, hy, radius)
        dc.SetBrush(wx.TRANSPARENT_BRUSH)

        delays = snapshot.get("group_delays") or []
        delay = delays[index] if index < len(delays) else None
        lines = self.hover_lines_for_point(point, delay)
        self.hover_text = "\n".join(lines)
        if not lines:
            return
        extents = [dc.GetTextExtent(line) for line in lines]
        line_gap = max(4, point_size // 4)
        col_gap = max(10, line_gap * 2)
        panel_width, panel_height = self.GetClientSize()
        max_width = max(80, panel_width - 8)
        max_height = max(60, panel_height - 8)
        count = len(lines)
        best = None
        for columns in range(1, count + 1):
            rows = math.ceil(count / columns)
            column_lines = [
                list(range(column * rows, min(count, (column + 1) * rows)))
                for column in range(columns)
                if column * rows < count
            ]
            widths = [
                max(extents[line_index][0] for line_index in column)
                for column in column_lines
            ]
            heights = [
                sum(extents[line_index][1] for line_index in column)
                + line_gap * (len(column) - 1)
                for column in column_lines
            ]
            box_width = sum(widths) + col_gap * (len(widths) - 1) + 12
            box_height = max(heights) + 10
            overflow = max(0, box_width - max_width) + max(
                0, box_height - max_height
            )
            candidate = (
                overflow,
                column_lines,
                widths,
                box_width,
                box_height,
            )
            if best is None or overflow < best[0]:
                best = candidate
            if overflow == 0:
                break
        assert best is not None
        _overflow, column_lines, widths, box_width, box_height = best
        box_x = hx + radius + 10
        if box_x + box_width > panel_width - 4:
            box_x = hx - radius - 10 - box_width
        box_x = max(4, min(box_x, max(4, panel_width - box_width - 4)))
        box_y = hy - box_height - 8
        if box_y < 4:
            box_y = hy + radius + 8
        box_y = max(4, min(box_y, max(4, panel_height - box_height - 4)))
        dc.SetPen(wx.Pen(fg, 2, wx.PENSTYLE_SOLID))
        dc.SetBrush(wx.Brush(bg))
        dc.DrawRectangle(box_x, box_y, box_width, box_height)
        dc.SetBrush(wx.TRANSPARENT_BRUSH)
        dc.SetTextForeground(fg)
        column_x = box_x + 6
        for column, column_width in zip(column_lines, widths):
            text_y = box_y + 5
            for line_index in column:
                line = lines[line_index]
                text_height = extents[line_index][1]
                dc.DrawText(line, column_x, text_y)
                text_y += text_height + line_gap
            column_x += column_width + col_gap

    def _draw_centered(
        self, dc: wx.DC, text: str, color: wx.Colour
    ) -> None:
        width, height = self.GetClientSize()
        tw, th = dc.GetTextExtent(text)
        dc.SetTextForeground(color)
        dc.DrawText(text, max(4, (width - tw) // 2), max(4, (height - th) // 2))

    def _draw_label_with_background(
        self,
        dc: wx.DC,
        text: str,
        x: int,
        y: int,
        color: wx.Colour,
        background: wx.Colour,
    ) -> None:
        tw, th = dc.GetTextExtent(text)
        dc.SetPen(wx.TRANSPARENT_PEN)
        dc.SetBrush(wx.Brush(background))
        dc.DrawRectangle(x - 3, y - 2, tw + 6, th + 4)
        dc.SetBrush(wx.TRANSPARENT_BRUSH)
        dc.SetTextForeground(color)
        dc.DrawText(text, x, y)
