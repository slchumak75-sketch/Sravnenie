"""Entry point and packaged-EXE smoke test used by GitHub Actions."""
from __future__ import annotations

import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys

from PySide6.QtCore import QStandardPaths, QTimer
from PySide6.QtWidgets import QApplication

from . import __version__
from .ui.window import MainWindow


def main() -> int:
    parser = argparse.ArgumentParser(description="Сравнение двух прайс-листов Excel")
    parser.add_argument("files", nargs="*", help="Первый файл сверху, второй снизу")
    parser.add_argument("--examples", action="store_true", help="Открыть встроенные прайсы")
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--smoke-output", default="smoke-result.json", help=argparse.SUPPRESS)
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Сравнение прайсов")
    app.setOrganizationName("Sravnenie")
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    log_dir = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_dir / "sravnenie.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    window = MainWindow(use_settings=not args.smoke_test)
    window.show()
    if args.smoke_test:
        output = Path(args.smoke_output).resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        done = False

        def finish(result=None, error=None):
            nonlocal done
            if done:
                return
            done = True
            payload = {"ok": error is None, "version": __version__}
            if error:
                payload["error"] = error
            else:
                payload.update({
                    "threshold": result.threshold, "pairs": len(result.pairs),
                    "products": [len(book.products) for book in window.books],
                    "sheets": [len(book.sheets) for book in window.books],
                    "pictures": [sum(len(sheet.pictures) for sheet in book.sheets) for book in window.books],
                })
                if not result.pairs:
                    payload.update(ok=False, error="Нет пар на встроенных прайсах")
                else:
                    first = result.pairs[0]
                    window.activate_match(0, first.left)
                    if window.panes[1].canvas.selected is None:
                        payload.update(ok=False, error="Не работает переход сверху вниз")
                    window.activate_match(1, first.right)
                    if window.panes[0].canvas.selected is None:
                        payload.update(ok=False, error="Не работает обратный переход")
            def save_and_close():
                window.grab().save(str(output.with_suffix(".png")))
                output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                app.exit(0 if payload["ok"] else 1)
            QTimer.singleShot(400, save_and_close)

        window.comparisonReady.connect(lambda result: finish(result))
        QTimer.singleShot(90_000, lambda: finish(error=window.last_error or "Тайм-аут проверки EXE"))
        QTimer.singleShot(0, window.load_examples)
    elif args.examples:
        QTimer.singleShot(0, window.load_examples)
    else:
        for side, filename in enumerate(args.files[:2]):
            QTimer.singleShot(0, lambda side=side, filename=filename: window.load_file(side, filename))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
