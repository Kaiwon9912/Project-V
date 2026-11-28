"""Desktop entry point. Shows the UI before importing speech/model runtimes.

Double-click Launch.cmd, or run env/Scripts/python launch.py.
Only startup/fatal diagnostics are logged; normal conversation stdout is not copied.
"""
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
LOG_PATH = ROOT/'data/logs/launcher.log'

class _QuietStream:
    encoding = 'utf-8'
    def write(self, value): return len(value)
    def flush(self): pass
    def isatty(self): return False


def configure_logging():
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger('linh.launcher')
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(LOG_PATH, maxBytes=1024*1024, backupCount=2, encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
        logger.addHandler(handler)
    return logger


def make_engine(ui, logger):
    def engine(cancel, shutdown):
        # This import happens in VoiceUI's worker. Tk has already displayed startup.
        try:
            import main as assistant
            assistant.UI = ui
            assistant.main(cancel, shutdown)
        except Exception:
            logger.exception('Engine stopped unexpectedly')
            raise
    return engine


def launch():
    os.chdir(ROOT)
    logger = configure_logging()
    # pythonw does not supply console streams. Avoid print failures without writing
    # a second copy of every user/assistant utterance into launcher diagnostics.
    if sys.stdout is None: sys.stdout = _QuietStream()
    if sys.stderr is None: sys.stderr = _QuietStream()
    logger.info('Desktop launcher opened')
    try:
        from desktop_ui import VoiceUI
        ui = VoiceUI()
        ui.run(make_engine(ui, logger))
    except Exception as error:
        logger.exception('Desktop could not start')
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror('Linh chưa mở được', f'{error}\n\nChi tiết: {LOG_PATH}', parent=root)
        root.destroy()
        return 1
    logger.info('Desktop launcher closed')
    return 0


if __name__ == '__main__':
    raise SystemExit(launch())
