from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import traceback
from pathlib import Path

import wx

from . import APP_NAME
from .ui.main_frame import MainFrame

LOG_FILENAME = "vna_acessivel.log"


def log_path() -> Path:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return Path(base) / "VNAAcessivel" / LOG_FILENAME


def configure_logging() -> Path | None:
    try:
        path = log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            filename=str(path),
            level=logging.INFO,
            encoding="utf-8",
            format="%(asctime)s %(levelname)s %(message)s",
        )
        logging.info("Aplicativo iniciado.")
        return path
    except OSError:
        return None


def log_exception(exc_type, exc_value, exc_tb) -> None:
    detail = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    logging.error("Erro não tratado:\n%s", detail)
    try:
        from .persistence.storage import load_settings
        from .remote_diagnostics import get_shared_diagnostics

        diagnostics = get_shared_diagnostics()
        diagnostics.event(
            "unhandled_exception",
            "app",
            f"Erro não tratado: {getattr(exc_type, '__name__', exc_type)}: {exc_value}",
        )
        diagnostics.submit_error(
            "crash",
            "app.main",
            f"Erro não tratado: {getattr(exc_type, '__name__', exc_type)}: {exc_value}",
            detail,
            auto_upload=bool(load_settings().send_diagnostics),
        )
    except Exception:
        pass
    if sys.__stderr__ is not None:
        traceback.print_exception(exc_type, exc_value, exc_tb)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="vna-acessivel",
        description="Aplicação acessível para operação de NanoVNA.",
    )
    parser.add_argument(
        "--sim",
        action="store_true",
        help="Inicia conectado ao simulador, sem hardware.",
    )
    parser.add_argument(
        "--port",
        help="Conecta automaticamente à porta serial informada.",
    )
    args = parser.parse_args(argv)

    configure_logging()
    sys.excepthook = log_exception
    threading.excepthook = lambda info: log_exception(
        info.exc_type, info.exc_value, info.exc_traceback
    )

    try:
        app = wx.App(False)
        app.SetAppName(APP_NAME)
        frame = MainFrame(start_simulated=args.sim)
        frame.Show()
        if args.port and not args.sim:
            wx.CallAfter(frame.connect_device, args.port, False)
        app.MainLoop()
    except Exception:
        logging.exception("Falha ao iniciar ou executar o aplicativo.")
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
