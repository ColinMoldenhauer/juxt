"""Render the command palette for the docs, into docs/assets/screenshots:

    command-palette.png            the list right after ":", with callouts
    command-palette-argument.png   a `:pattern` argument being typed

Runs offscreen at 2x (like the other screenshots), in the dark theme, on the
example data in examples/sample_plots.

    python scripts/screenshot_palette.py [OUT_DIR]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "2")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QKeyEvent, QPainter, QPen  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from juxt.config import Config, _auto_keys  # noqa: E402
from juxt.detect import _axes_from_local_template  # noqa: E402
from juxt.loader import preload  # noqa: E402
from juxt.viewer import MainWindow  # noqa: E402

# Relative, so the pictures do not show where the repository happens to be.
TEMPLATE = "sample_plots/{sensor}_{date}_{overpass}_{source}.png"
KEYS = {"Ctrl+Shift+X": "crosshair", "Ctrl+Shift+I": "toggle-info",
        "Ctrl+Shift+K": "toggle-keys"}


def main() -> None:
    out = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else (
        ROOT / "docs" / "assets" / "screenshots")
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    os.chdir(ROOT / "examples")
    _template, axes = _axes_from_local_template(TEMPLATE)
    config = Config(template=TEMPLATE, axes=axes, keys=_auto_keys(axes))
    window = MainWindow(config, preload(config, config.axes), watch=False,
                        theme="dark", keybindings=KEYS)
    window.resize(1000, 620)
    window.show()
    app.processEvents()
    window.view.fit_image()

    # the list, with the second command highlighted
    _type(window, ":")
    _key(window, Qt.Key.Key_Down)
    _key(window, Qt.Key.Key_Down)
    _settle(app)
    palette = window._palette
    shot = window.grab()

    def inside(widget, rect: QRect) -> QRect:
        return QRect(widget.mapTo(window, rect.topLeft()), rect.size())

    items = palette.list
    keyed = next(i for i in (items.topLevelItem(n) for n in range(items.topLevelItemCount()))
                 if i.text(2))
    key_rect = items.visualItemRect(keyed)
    key_rect.setLeft(key_rect.right() - items.columnWidth(2))
    boxes = [
        inside(palette.prompt, palette.prompt.rect()),
        inside(items.viewport(), items.viewport().rect()),
        inside(items.viewport(), key_rect),
        inside(palette.hint, palette.hint.rect()),
    ]
    _annotate(shot, boxes)
    _save(shot, out / "command-palette.png")

    _key(window, Qt.Key.Key_Escape)
    _type(window, ":pattern ")
    _settle(app)
    area = window._palette.geometry()
    _save(window.grab(QRect(QPoint(area.left() - 20, 0),
                            QPoint(area.right() + 20, area.bottom() + 20))),
          out / "command-palette-argument.png")


def _annotate(shot, boxes: list[QRect]) -> None:
    """A red frame around each box and a numbered circle left of it."""
    painter = QPainter(shot)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    font = QFont()
    font.setPointSize(14)
    painter.setFont(font)
    for number, box in enumerate(boxes, 1):
        painter.setPen(QPen(QColor("#e01010"), 1.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(box.adjusted(1, 1, -1, -1))
        centre = QPointF(box.left() - 22, box.center().y() if box.height() < 60 else box.top() + 40)
        if number == 3:     # a narrow column on the right: mark it from outside
            centre = QPointF(box.right() + 26, box.center().y())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#f9ae80"))
        painter.drawEllipse(centre, 15, 15)
        painter.setPen(QColor("#000000"))
        painter.drawText(QRect(int(centre.x()) - 15, int(centre.y()) - 15, 30, 30),
                         Qt.AlignmentFlag.AlignCenter, str(number))
    painter.end()


def _key(window, key, text: str = "") -> None:
    window.view.keyPressEvent(QKeyEvent(
        QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier, text))


def _type(window, text: str) -> None:
    for ch in text:
        _key(window, 0, ch)


def _settle(app: QApplication) -> None:
    for _ in range(5):
        app.processEvents()


def _save(pixmap, path: Path) -> None:
    if not pixmap.save(str(path)):
        sys.exit(f"could not write {path}")
    print(path)


if __name__ == "__main__":
    main()
