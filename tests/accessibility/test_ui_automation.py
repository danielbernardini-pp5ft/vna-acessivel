import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from pywinauto import Application
from pywinauto import keyboard

TITLE = "VNA Acessível — NanoVNA acessível"
PROJECT_ROOT = str(Path(__file__).resolve().parents[2])
SRC_ROOT = str(Path(__file__).resolve().parents[2] / "src")

# Controles estruturais do Windows/wxPython que não exigem nome acessível próprio.
STRUCTURAL_CLASSES = (
    "StatusBar",
    "TabControl",
    "TitleBar",
    "UpDown",
    "Thumb",
)


@pytest.fixture(scope="module")
def uia_app():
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
        # Aguarda conexão ao simulador (barra de status menciona firmware).
        for _ in range(40):
            time.sleep(0.5)
            texts = _status_texts(window)
            if any("firmware" in t.lower() for t in texts):
                break
        yield app, window
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


def _focus(window):
    try:
        window.click_input()
    except Exception:
        pass
    time.sleep(0.3)


def _send(key):
    keyboard.send_keys(key)
    time.sleep(0.5)


def _status_texts(window):
    out = []
    for c in window.descendants():
        if c.friendly_class_name() == "StatusBar":
            for ch in c.children():
                t = ch.window_text()
                if t.strip():
                    out.append(t)
    return out


def _descendants(window):
    try:
        return window.descendants()
    except Exception:
        return window.children()


def test_main_window_identified(uia_app):
    app, window = uia_app
    assert window.window_text() == TITLE
    assert window.is_visible()
    assert window.is_enabled()


def test_status_bar_present(uia_app):
    app, window = uia_app
    status_bars = [
        c
        for c in _descendants(window)
        if c.friendly_class_name() == "StatusBar"
    ]
    assert len(status_bars) >= 1, "barra de status não encontrada na árvore UIA"
    status = status_bars[0]
    assert status.is_visible()
    assert status.is_enabled()


def test_status_bar_has_sections(uia_app):
    app, window = uia_app
    status_bars = [
        c
        for c in _descendants(window)
        if c.friendly_class_name() == "StatusBar"
    ]
    assert len(status_bars) >= 1
    parts = [c for c in status_bars[0].children() if c.window_text().strip()]
    assert len(parts) >= 2, "barra de status deve exibir pelo menos duas seções de informação"


def test_menu_bar_labels(uia_app):
    app, window = uia_app
    menus = [c for c in _descendants(window) if c.friendly_class_name() == "MenuItem"]
    labels = [m.window_text().replace("&", "") for m in menus if m.window_text().strip()]
    for expected in ("Arquivo", "Medição", "Marcadores", "Ferramentas", "Ajuda"):
        assert expected in labels, f"menu '{expected}' ausente da barra de menus"


def test_measurement_panel_key_controls(uia_app):
    app, window = uia_app
    window.child_window(title="Medição", control_type="TabItem").select()
    time.sleep(0.5)
    start = window.child_window(title="Iniciar varredura (F5)", control_type="Button")
    cancel = window.child_window(title="Cancelar (Esc)", control_type="Button")
    assert start.is_visible()
    assert start.is_enabled()
    assert cancel.is_visible()
    assert not cancel.is_enabled(), "Cancelar deve estar desabilitado antes de iniciar a varredura"

    inicio = window.child_window(title="Início (MHz):", control_type="Edit")
    fim = window.child_window(title="Fim (MHz):", control_type="Edit")
    pontos = window.child_window(title="Pontos:", control_type="Edit")
    assert inicio.is_enabled()
    assert fim.is_enabled()
    assert pontos.is_enabled()


def test_shortcut_f5_starts_scan(uia_app):
    app, window = uia_app
    _focus(window)
    initial = "; ".join(_status_texts(window))
    _send("{F5}")
    # O scan simulado é rápido; aguarda até que o status reflita a execução/conclusão.
    observed = False
    for _ in range(10):
        time.sleep(0.5)
        current = "; ".join(_status_texts(window))
        if "varredura" in current.lower() and current != initial:
            observed = True
            break
    assert observed, f"atalho F5 não iniciou a varredura. Status: {initial}"


def test_cancel_button_disabled_when_idle(uia_app):
    app, window = uia_app
    window.child_window(title="Medição", control_type="TabItem").select()
    time.sleep(0.5)
    cancel = window.child_window(title="Cancelar (Esc)", control_type="Button")
    assert cancel.is_visible()
    assert not cancel.is_enabled()


def test_shortcut_f1_opens_help_without_crash(uia_app):
    app, window = uia_app
    _focus(window)
    _send("{F1}")
    time.sleep(1.0)
    assert window.is_visible()


def test_shortcut_ctrl_l_history(uia_app):
    app, window = uia_app
    _focus(window)
    _send("^l")
    time.sleep(1.0)
    assert window.is_visible()


def test_tab_navigation_does_not_crash(uia_app):
    app, window = uia_app
    _focus(window)
    _send("{TAB}")
    _send("{TAB}")
    _send("+{TAB}")
    assert window.is_visible()


def test_shortcut_ctrl_shift_c_does_not_crash(uia_app):
    app, window = uia_app
    _focus(window)
    _send("^+c")
    time.sleep(1.0)
    assert window.is_visible()


def test_accessible_tree_has_named_interactive_controls(uia_app):
    app, window = uia_app
    unnamed = []
    for c in _descendants(window):
        cls = c.friendly_class_name()
        if cls in STRUCTURAL_CLASSES:
            continue
        text = (c.window_text() or "").strip()
        if not text:
            unnamed.append(f"{cls} ({c.class_name()})")
    assert not unnamed, f"controles interativos sem nome acessível: {unnamed[:30]}"


def test_tree_depth_is_reasonable(uia_app):
    app, window = uia_app
    max_depth = 0

    def walk(ctrl, depth):
        nonlocal max_depth
        max_depth = max(max_depth, depth)
        try:
            for child in ctrl.children():
                walk(child, depth + 1)
        except Exception:
            pass

    walk(window, 0)
    assert max_depth <= 12, f"árvore UIA muito profunda ({max_depth})"
