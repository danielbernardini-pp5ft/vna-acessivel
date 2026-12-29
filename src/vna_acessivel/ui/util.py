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


FONT_COLOR_OPTIONS: tuple[tuple[str, str], ...] = (
    ("auto", "Automática do sistema"),
    ("black", "Preta"),
    ("white", "Branca"),
    ("yellow", "Amarela"),
    ("cyan", "Ciano"),
)

_FONT_COLORS = {
    "black": wx.Colour(0, 0, 0),
    "white": wx.Colour(255, 255, 255),
    "yellow": wx.Colour(255, 230, 0),
    "cyan": wx.Colour(0, 255, 255),
}


def _color_luminance(color: wx.Colour) -> float:
    return (
        0.299 * color.Red() + 0.587 * color.Green() + 0.114 * color.Blue()
    ) / 255.0


def resolve_display_colors(
    font_color: str, auto_contrast: bool
) -> tuple[wx.Colour | None, wx.Colour | None]:
    """Retorna (cor_da_fonte, cor_do_fundo); None significa padrão do sistema."""
    foreground = _FONT_COLORS.get(font_color)
    if foreground is None:
        return None, None
    if not auto_contrast:
        return foreground, None
    background = (
        wx.Colour(0, 0, 0)
        if _color_luminance(foreground) >= 0.5
        else wx.Colour(255, 255, 255)
    )
    return foreground, background


def contrasting_background(color: wx.Colour) -> wx.Colour:
    return (
        wx.Colour(0, 0, 0)
        if _color_luminance(color) >= 0.5
        else wx.Colour(255, 255, 255)
    )


def wrap_text_for_control(
    control: wx.Window, text: str, width: int
) -> str:
    """Quebra o texto em linhas que cabem em `width` pixels na fonte atual."""
    width = max(80, int(width))
    lines: list[str] = []
    for paragraph in text.split("\n"):
        if not paragraph.strip():
            lines.append("")
            continue
        current = ""
        for word in paragraph.split():
            trial = f"{current} {word}".strip()
            if current and control.GetTextExtent(trial).width > width:
                lines.append(current)
                current = word
            else:
                current = trial
        if current:
            lines.append(current)
    return "\n".join(lines)


def apply_display_to_window(window: wx.Window, settings) -> None:
    """Aplica fonte e cores de exibição a uma janela e todos os seus filhos."""
    font = wx.Font(
        settings.font_size,
        wx.FONTFAMILY_DEFAULT,
        wx.FONTSTYLE_NORMAL,
        wx.FONTWEIGHT_NORMAL,
    )
    foreground, background = resolve_display_colors(
        settings.font_color, settings.auto_contrast
    )

    def walk(current: wx.Window) -> None:
        current.SetFont(font)
        if foreground is None:
            current.SetForegroundColour(
                wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOWTEXT)
            )
        else:
            current.SetForegroundColour(foreground)
        if background is None:
            current.SetBackgroundColour(
                wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOW)
            )
        else:
            current.SetBackgroundColour(background)
        for child in current.GetChildren():
            walk(child)

    walk(window)
