from __future__ import annotations

import math

import wx


def copy_text(text: str) -> None:
    if not text:
        return
    if wx.TheClipboard.Open():
        try:
            wx.TheClipboard.SetData(wx.TextDataObject(text))
        finally:
            wx.TheClipboard.Close()


def parse_mhz(text: str, field_name: str) -> int:
    cleaned = text.strip().replace(" ", "").replace(",", ".")
    if not cleaned:
        raise ValueError(f"Informe {field_name} em MHz.")
    try:
        value = float(cleaned)
    except ValueError as exc:
        raise ValueError(
            f"Valor inválido para {field_name}: use um número em MHz."
        ) from exc
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{field_name} deve ser um número finito maior que zero.")
    try:
        frequency_hz = int(round(value * 1_000_000))
    except (OverflowError, ValueError) as exc:
        raise ValueError(f"{field_name} está fora da faixa suportada.") from exc
    if frequency_hz <= 0:
        raise ValueError(f"{field_name} deve ser maior que zero.")
    return frequency_hz


def format_mhz(frequency_hz: int) -> str:
    text = f"{frequency_hz / 1_000_000:.6f}"
    return text.rstrip("0").rstrip(".")


def set_text(control: wx.TextCtrl, text: str) -> None:
    control.SetValue(text)
    control.SetInsertionPoint(0)
