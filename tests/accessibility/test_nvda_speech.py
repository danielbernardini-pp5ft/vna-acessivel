"""Testes de fala real do NVDA usando o Visualizador de Fala.

Os testes leem o texto que o NVDA efetivamente fala no controle RichEdit do
Visualizador de Fala. Por isso é necessário que a janela
"Visualizador da Fala do NVDA" esteja aberta (NVDA+N > Ferramentas >
Visualizador de Fala). Sem ela, os testes são pulados.
"""

import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

import pytest
from pywinauto import Application, Desktop, keyboard

TITLE = "VNA Acessível — NanoVNA acessível"
PROJECT_ROOT = str(Path(__file__).resolve().parents[2])
SRC_ROOT = str(Path(__file__).resolve().parents[2] / "src")

_user32 = ctypes.windll.user32
_EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
_user32.SendMessageW.restype = ctypes.c_ssize_t
_user32.SendMessageW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]


def _speech_edit_hwnd():
    found = {}

    def top_cb(hwnd, _lparam):
        buf = ctypes.create_unicode_buffer(256)
        _user32.GetWindowTextW(hwnd, buf, 256)
        if "Visualizador da Fala" in buf.value and _user32.IsWindowVisible(hwnd):
            found["top"] = hwnd
        return True

    _user32.EnumWindows(_EnumProc(top_cb), 0)
    top = found.get("top")
    if not top:
        return None

    def child_cb(hwnd, _lparam):
        cls = ctypes.create_unicode_buffer(128)
        _user32.GetClassNameW(hwnd, cls, 128)
        if cls.value.startswith("RICHEDIT"):
            found["edit"] = hwnd
        return True

    _user32.EnumChildWindows(top, _EnumProc(child_cb), 0)
    return found.get("edit")


def speech_text():
    hwnd = _speech_edit_hwnd()
    if not hwnd:
        return None
    length = _user32.SendMessageW(hwnd, 0x000E, 0, 0)  # WM_GETTEXTLENGTH
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 10)
    _user32.SendMessageW(hwnd, 0x000D, len(buf), ctypes.addressof(buf))  # WM_GETTEXT
    return buf.value


def speech_delta(before, after):
    anchor = before[-300:]
    if not anchor:
        return after
    idx = after.rfind(anchor)
    if idx < 0:
        return after
    return after[idx + len(anchor):]


def _visible_titles():
    titles = []

    def cb(hwnd, _lparam):
        if _user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            _user32.GetWindowTextW(hwnd, buf, 256)
            if buf.value:
                titles.append(buf.value)
        return True

    _user32.EnumWindows(_EnumProc(cb), 0)
    return titles


def _window_handle(title):
    found = {}

    def cb(hwnd, _lparam):
        buf = ctypes.create_unicode_buffer(256)
        _user32.GetWindowTextW(hwnd, buf, 256)
        if buf.value == title and _user32.IsWindowVisible(hwnd):
            found["hwnd"] = hwnd
        return True

    _user32.EnumWindows(_EnumProc(cb), 0)
    return found.get("hwnd")


def _child_handle_by_text(parent_hwnd, text):
    found = {}

    def cb(hwnd, _lparam):
        buf = ctypes.create_unicode_buffer(256)
        _user32.GetWindowTextW(hwnd, buf, 256)
        if buf.value == text:
            found["hwnd"] = hwnd
        return True

    _user32.EnumChildWindows(parent_hwnd, _EnumProc(cb), 0)
    return found.get("hwnd")


def _click_button(parent_hwnd, text):
    """Aciona um botão nativo por BM_CLICK, sem depender do foco da janela."""
    hwnd = _child_handle_by_text(parent_hwnd, text)
    if hwnd is None:
        raise RuntimeError(f"Botão '{text}' não encontrado")
    _user32.PostMessageW(hwnd, 0x00F5, 0, 0)  # BM_CLICK


def _wait_speech(before, expected, timeout=5.0):
    spoken = ""
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(0.3)
        spoken = speech_delta(before, speech_text() or "")
        if expected in spoken:
            break
    return spoken


@pytest.fixture(scope="module")
def nvda_speech():
    if _speech_edit_hwnd() is None:
        pytest.skip(
            "Visualizador da Fala do NVDA não está aberto. "
            "Abra NVDA+N > Ferramentas > Visualizador de Fala e repita."
        )
    baseline = speech_text() or ""
    env = dict(os.environ)
    env["PYTHONPATH"] = SRC_ROOT
    proc = subprocess.Popen(
        [sys.executable, "-m", "vna_acessivel.main", "--sim"],
        cwd=PROJECT_ROOT,
        env=env,
    )
    try:
        app = Application(backend="uia").connect(process=proc.pid, timeout=20)
        window = app.window(title=TITLE)
        window.wait("visible", timeout=15)
        # Aguarda a conexão ao simulador (firmware na barra de status).
        for _ in range(40):
            time.sleep(0.5)
            status = []
            for c in window.descendants():
                if c.friendly_class_name() == "StatusBar":
                    status.extend(ch.window_text() for ch in c.children())
            if any("firmware" in t.lower() for t in status):
                break
        time.sleep(1.5)
        startup_speech = speech_delta(baseline, speech_text() or "")
        yield window, startup_speech
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


def test_window_title_and_initial_tabs_spoken(nvda_speech):
    _window, startup = nvda_speech
    assert "VNA Acessível" in startup, f"título não falado: {startup[:500]}"
    assert "Equipamento" in startup, f"aba Equipamento não falada: {startup[:500]}"
    assert "Medição" in startup, f"aba Medição não falada: {startup[:500]}"


def test_tab_navigation_control_names_spoken(nvda_speech):
    window, _startup = nvda_speech
    tab = window.child_window(title="Medição", control_type="TabItem")
    tab.select()
    time.sleep(0.8)
    start_field = window.child_window(title="Início (MHz):", control_type="Edit")
    before = speech_text() or ""
    start_field.set_focus()
    time.sleep(0.6)
    keyboard.send_keys("{TAB}")
    spoken = _wait_speech(before, "Fim (MHz):", timeout=3.0)
    assert "Início (MHz):" in spoken, f"campo Início não falado: {spoken[:600]}"
    assert "Fim (MHz):" in spoken, f"campo Fim não falado: {spoken[:600]}"


def test_help_dialog_contents_spoken(nvda_speech):
    window, _startup = nvda_speech
    before = speech_text() or ""
    window.set_focus()
    time.sleep(0.4)
    keyboard.send_keys("{F1}")
    spoken = _wait_speech(before, "Ajuda rápida do VNA Acessível", timeout=5.0)
    assert "Ajuda e atalhos" in spoken, f"diálogo não falado: {spoken[:600]}"
    assert "Ajuda rápida do VNA Acessível" in spoken, f"título não falado: {spoken[:600]}"
    assert "Atalhos:" in spoken, f"conteúdo de atalhos não falado: {spoken[:600]}"
    keyboard.send_keys("{ESC}")
    time.sleep(0.8)


@pytest.mark.parametrize(
    "button_label, dialog_title, expected_text",
    [
        (
            "Coletar padrão OPEN",
            "Calibração - OPEN",
            "Conecte o padrão OPEN na porta CH0.",
        ),
        (
            "Coletar padrão SHORT",
            "Calibração - SHORT",
            "Conecte o padrão SHORT na porta CH0.",
        ),
        (
            "Coletar padrão LOAD",
            "Calibração - LOAD",
            "Conecte a carga LOAD de 50 ohms na porta CH0.",
        ),
        (
            "Coletar padrão THRU",
            "Calibração - THRU",
            "Conecte um cabo coaxial entre as portas CH0 e CH1.",
        ),
        (
            "Coletar padrão ISOLN",
            "Calibração - ISOLN",
            "Conecte a carga LOAD de 50 ohms na porta CH1.",
        ),
        (
            "Redefinir calibração",
            "Calibração - Redefinir",
            "apagará qualquer calibração existente",
        ),
        (
            "Finalizar calibração (DONE)",
            "Calibração - Finalizar",
            "Pressione Confirmar para finalizar a calibração (DONE).",
        ),
        (
            "Salvar calibração",
            "Calibração - Salvar",
            "Isto salvará a calibração atual na memória 0 do equipamento.",
        ),
        (
            "Recuperar calibração",
            "Calibração - Recuperar",
            "Isto recuperará a calibração salva na memória 0 do equipamento.",
        ),
    ],
)
def test_calibration_dialog_spoken_by_nvda(
    nvda_speech, button_label, dialog_title, expected_text
):
    window, _startup = nvda_speech
    tab = window.child_window(title="Calibração", control_type="TabItem")
    tab.select()
    time.sleep(0.8)
    button = window.child_window(title=button_label, control_type="Button")
    assert button.exists() and button.is_enabled()

    before = speech_text() or ""
    opened = False
    for _ in range(6):
        try:
            _click_button(window.handle, button_label)
        except Exception:
            pass
        time.sleep(0.8)
        if dialog_title in _visible_titles():
            opened = True
            break
    assert opened, f"diálogo '{dialog_title}' não abriu"
    try:
        spoken = _wait_speech(before, expected_text, timeout=4.0)
        assert dialog_title in spoken, f"título do diálogo não falado: {spoken[:600]}"
        assert expected_text in spoken, f"instrução não falada: {spoken[:600]}"
        assert "Confirmar" in spoken, f"botão Confirmar não falado: {spoken[:600]}"

        hwnd = _window_handle(dialog_title)
        dialog = Desktop(backend="uia").window(handle=hwnd)
        names = [
            (c.window_text() or "").strip()
            for c in dialog.descendants()
        ]
        assert "Confirmar" in names, f"botão Confirmar ausente: {names}"
        assert "Cancelar" in names, f"botão Cancelar ausente: {names}"
    finally:
        keyboard.send_keys("{ESC}")
        deadline = time.time() + 4.0
        while dialog_title in _visible_titles() and time.time() < deadline:
            time.sleep(0.2)
        assert dialog_title not in _visible_titles(), f"diálogo '{dialog_title}' não fechou"
