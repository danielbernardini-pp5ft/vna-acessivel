import os
import time

import pytest
import wx

from vna_acessivel.domain.models import SweepConfig
from vna_acessivel.ui.main_frame import MainFrame

NVDA_PATHS = [
    r"C:\Program Files\NVDA\nvda.exe",
    r"C:\Program Files (x86)\NVDA\nvda.exe",
]


def _nvda_path():
    for path in NVDA_PATHS:
        if os.path.exists(path):
            return path
    return None


@pytest.fixture(scope="module")
def wx_app():
    app = wx.App(False)
    yield app
    app.Destroy()


@pytest.fixture
def frame(wx_app, tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    window = MainFrame(start_simulated=True)
    yield window
    window._closing = True
    window.controller.disconnect()
    window.Destroy()
    wx.Yield()


def _wait_until(condition, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        wx.Yield()
        time.sleep(0.01)
        if condition():
            return True
    return False


def test_nvda_is_installed():
    path = _nvda_path()
    if path is None:
        pytest.skip("NVDA não encontrado neste computador; teste manual com NVDA ainda é necessário.")
    assert path


def test_nvda_accessibility_tree_has_names(frame):
    assert _wait_until(lambda: frame.controller.is_connected)

    missing = []

    def check(control):
        acc_name = ""
        for attr in ("GetAccName", "GetName"):
            if hasattr(control, attr):
                try:
                    acc_name = getattr(control, attr)()
                except Exception:
                    acc_name = ""
                break
        if not (acc_name or "").strip():
            missing.append(type(control).__name__)

    def walk(window):
        for child in window.GetChildren():
            check(child)
            walk(child)

    walk(frame)
    assert not missing, f"controles sem nome acessível para o NVDA: {missing[:20]}"


def test_main_menu_accelerators_are_defined(frame):
    menu_bar = frame.GetMenuBar()
    assert menu_bar is not None
    labels = [menu_bar.GetMenuLabel(index).replace("&", "") for index in range(menu_bar.GetMenuCount())]
    assert "Arquivo" in labels
    assert "Medição" in labels
    assert "Marcadores" in labels
    assert "Ferramentas" in labels
    assert "Ajuda" in labels

    file_menu = None
    for index in range(menu_bar.GetMenuCount()):
        if menu_bar.GetMenuLabel(index).replace("&", "") == "Arquivo":
            file_menu = menu_bar.GetMenu(index)
            break
    assert file_menu is not None

    for item_id in (
        frame.ID_CONNECT,
        frame.ID_DISCONNECT,
        frame.ID_EXPORT_CSV,
        frame.ID_EXPORT_TXT,
        frame.ID_EXPORT_S1P,
    ):
        item = file_menu.FindItem(item_id)
        if isinstance(item, tuple):
            item = item[0]
        assert item is not None, f"item de menu {item_id} não encontrado"
        assert item.GetItemLabel(), f"item de menu {item_id} sem texto ou atalho"


def test_results_table_headers_are_explicit_for_nvda(frame):
    assert _wait_until(lambda: frame.controller.is_connected)
    frame.start_scan(SweepConfig(76_000_000, 108_000_000, 51))
    assert _wait_until(lambda: frame.measurement is not None)

    headers = [
        frame.results_panel.list_ctrl.GetColumn(index).GetText()
        for index in range(frame.results_panel.list_ctrl.GetColumnCount())
    ]
    for expected in (
        "Frequência (MHz)",
        "ROE",
        "S11 (dB)",
        "Fase S11 (graus)",
        "Ângulo Z (graus)",
        "RL (dB)",
    ):
        assert expected in headers, f"cabeçalho de tabela ausente para leitura por tela: {expected}"
