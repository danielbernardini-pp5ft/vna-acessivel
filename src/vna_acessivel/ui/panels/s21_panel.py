from __future__ import annotations

import math
import threading
from typing import TYPE_CHECKING

import wx

from ...domain.calculations import group_delay_seconds_at_point
from ...domain.formatting import format_group_delay
from ...domain.models import SweepConfig
from ..util import copy_text, parse_mhz

if TYPE_CHECKING:
    from ..main_frame import MainFrame


def _s21_db(value: complex) -> float:
    mag = abs(value)
    if mag <= 0:
        return -240.0
    return 20.0 * math.log10(mag)


def format_s21_result(measurement) -> str:
    lines = [
        "Medição S21 (transmissão entre porta 1 e porta 2)",
        "Faixa: "
        f"{measurement.config.start_hz / 1e6:.6f} MHz a "
        f"{measurement.config.stop_hz / 1e6:.6f} MHz, "
        f"{len(measurement.points)} pontos.",
        "",
    ]
    rows = []
    for index, point in enumerate(measurement.points):
        if point.s21 is None:
            continue
        mag = abs(point.s21)
        db = _s21_db(point.s21)
        phase = math.degrees(math.atan2(point.s21.imag, point.s21.real))
        delay = group_delay_seconds_at_point(measurement.points, index)
        rows.append((point.frequency_hz, mag, db, phase, delay))
    if not rows:
        lines.append("O equipamento não retornou dados de transmissão S21.")
        return "\n".join(lines)
    best = max(rows, key=lambda r: r[2])
    worst = min(rows, key=lambda r: r[2])
    lines.append(
        "Maior transmissão (menor perda): "
        f"{best[2]:+.2f} dB em {best[0] / 1e6:.3f} MHz."
    )
    lines.append(
        "Menor transmissão (maior perda): "
        f"{worst[2]:+.2f} dB em {worst[0] / 1e6:.3f} MHz."
    )
    lines.append("")
    lines.append(
        "Frequência (MHz) ; |S21| ; S21 (dB) ; Fase S21 (graus) ; Atraso de grupo"
    )
    for frequency, mag, db, phase, delay in rows:
        lines.append(
            f"{frequency / 1e6:.4f} ; {mag:.4f} ; {db:+.2f} ; {phase:+.1f}"
            f" ; {format_group_delay(delay)}"
        )
    lines.append("")
    lines.append(
        "Observação: S21, atraso de grupo e largura de banda de S21 só são "
        "válidos com calibração de 2 portas (THRU + ISOLN) na faixa medida."
    )
    return "\n".join(lines)


class S21Panel(wx.Panel):
    def __init__(self, parent: wx.Window, frame: "MainFrame") -> None:
        super().__init__(parent)
        self.frame = frame
        self._busy = False
        self._connected = False
        self._last_text = ""
        self._build()

    def _build(self) -> None:
        main = wx.BoxSizer(wx.VERTICAL)

        form_ctrl = wx.StaticBox(self, label="Parâmetros da medição S21")
        form = wx.StaticBoxSizer(form_ctrl, wx.VERTICAL)
        row = wx.BoxSizer(wx.HORIZONTAL)

        start_label = wx.StaticText(form_ctrl, label="Início (MHz):", name="Rótulo início S21")
        self.field_start = wx.TextCtrl(form_ctrl, value="3", name="Início S21 em MHz")
        stop_label = wx.StaticText(form_ctrl, label="Fim (MHz):", name="Rótulo fim S21")
        self.field_stop = wx.TextCtrl(form_ctrl, value="30", name="Fim S21 em MHz")
        points_label = wx.StaticText(form_ctrl, label="Pontos:", name="Rótulo pontos S21")
        self.field_points = wx.TextCtrl(form_ctrl, value="101", name="Pontos da medição S21")

        row.Add(start_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        row.Add(self.field_start, 0, wx.RIGHT, 10)
        row.Add(stop_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        row.Add(self.field_stop, 0, wx.RIGHT, 10)
        row.Add(points_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        row.Add(self.field_points, 0)
        form.Add(row, 0, wx.EXPAND | wx.ALL, 6)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.measure_button = wx.Button(
            form_ctrl, label="Medir transmissão S21", name="Medir transmissão S21"
        )
        self.copy_button = wx.Button(
            form_ctrl, label="Copiar resultado S21", name="Copiar resultado S21"
        )
        buttons.Add(self.measure_button, 0, wx.RIGHT, 8)
        buttons.Add(self.copy_button, 0)
        form.Add(buttons, 0, wx.ALL, 6)
        main.Add(form, 0, wx.EXPAND | wx.ALL, 8)

        self.status_text = wx.StaticText(
            self, label="Conecte o equipamento para medir S21.", name="Estado da medição S21"
        )
        main.Add(self.status_text, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)

        result_ctrl = wx.StaticBox(self, label="Resultado S21")
        result_box = wx.StaticBoxSizer(result_ctrl, wx.VERTICAL)
        self.result_text = wx.TextCtrl(
            result_ctrl,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            name="Resultado da medição S21",
        )
        self.result_text.SetName("Resultado da medição S21")
        self.result_text.SetValue(
            "Conecte o equipamento, ligue o dispositivo entre as portas 1 e 2 e "
            "pressione Medir transmissão S21.\n"
        )
        result_box.Add(self.result_text, 1, wx.EXPAND | wx.ALL, 6)
        main.Add(result_box, 1, wx.EXPAND | wx.ALL, 8)

        note = wx.StaticText(
            self,
            label=(
                "A medição S21 usa a porta 2 como saída e a porta 1 como entrada. "
                "Ela mostra quanto sinal passa pelo dispositivo: perto de 0 dB é "
                "pouca perda. A precisão depende da calibração e dos cabos."
            ),
        )
        note.Wrap(760)
        main.Add(note, 0, wx.ALL, 12)

        self.SetSizer(main)
        self.measure_button.Bind(wx.EVT_BUTTON, self._on_measure)
        self.copy_button.Bind(wx.EVT_BUTTON, self._on_copy)
        self.set_connected(False)

    def set_connected(self, connected: bool) -> None:
        self._connected = connected
        enabled = connected and not self._busy
        for control in (
            self.field_start,
            self.field_stop,
            self.field_points,
            self.measure_button,
        ):
            control.Enable(enabled)
        self.copy_button.Enable(bool(self._last_text) and not self._busy)
        if not connected:
            self.status_text.SetLabel("Conecte o equipamento para medir S21.")
        elif not self._busy:
            self.status_text.SetLabel("Pronto para medir S21.")

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.set_connected(self._connected)

    def _on_copy(self, event: wx.CommandEvent) -> None:
        if self._last_text:
            copy_text(self._last_text)
            self.frame.log("Resultado S21 copiado para a área de transferência.", "info")

    def _on_measure(self, event: wx.CommandEvent) -> None:
        if not self.frame.controller.is_connected:
            self.frame.show_error("Conecte o equipamento antes de medir S21.")
            return
        if self._busy:
            return
        try:
            start_hz = parse_mhz(self.field_start.GetValue().strip(), "a frequência inicial")
            stop_hz = parse_mhz(self.field_stop.GetValue().strip(), "a frequência final")
            points = int(self.field_points.GetValue().strip())
        except ValueError as exc:
            self.frame.show_error(str(exc))
            return
        if points < 2:
            self.frame.show_error("A quantidade de pontos deve ser pelo menos 2.")
            return
        config = SweepConfig(start_hz=start_hz, stop_hz=stop_hz, points=points)

        self._set_busy(True)
        self.status_text.SetLabel("Medindo transmissão S21...")
        self.result_text.SetValue("Medindo transmissão S21...\n")
        self.frame.log(
            "Medição S21 solicitada: "
            f"{start_hz / 1e6:.6f} a {stop_hz / 1e6:.6f} MHz, {points} pontos.",
            "info",
        )

        def work() -> None:
            try:
                measurement = self.frame.controller.scan_s21(
                    config,
                    progress=lambda message: wx.CallAfter(
                        self.status_text.SetLabel, message
                    ),
                )
            except Exception as exc:
                wx.CallAfter(self._measure_failed, str(exc))
            else:
                text = format_s21_result(measurement)
                wx.CallAfter(self._measure_done, text)

        threading.Thread(target=work, daemon=True, name="vna-s21").start()

    def _measure_done(self, text: str) -> None:
        self._last_text = text
        self.result_text.SetValue(text)
        self.status_text.SetLabel("Medição S21 concluída.")
        self._set_busy(False)
        self.frame.log("Medição S21 concluída.", "info")

    def _measure_failed(self, message: str) -> None:
        self.status_text.SetLabel("A medição S21 falhou.")
        self.result_text.SetValue(f"Erro: {message}\n")
        self._set_busy(False)
        self.frame.show_error(message)
        self.frame.log(f"Erro na medição S21: {message}", "erro")
