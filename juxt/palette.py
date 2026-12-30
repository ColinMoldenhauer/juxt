"""The command palette: the list that drops down from the top after `:`.

The widget only shows what it is given.  Typing, matching and running stay in
`ImageView`'s command mode.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHeaderView, QLabel, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout,
)

from . import theme as _theme

# Every command belongs to one group; the empty prompt lists them this way.
COMMAND_GROUPS: dict[str, tuple[str, ...]] = {
    "View": ("fit", "fit-height", "fit-width", "fit-off", "zoom", "fullscreen",
             "crosshair", "background", "theme", "info", "keys"),
    "Navigation": ("mode", "switch-last", "axis-h", "axis-v", "axis-auto",
                   "swap-axes", "change-key", "skip-missing", "dim-missing"),
    "Axes and values": ("pattern", "values", "subset", "subset-interactive",
                        "remove-axis", "remove-value"),
    "Grid": ("grid", "grid-dialog", "grid-layout", "grid-pane", "grid-sharex",
             "grid-sharey", "grid-off", "ungrid"),
    "Graphs": ("graph-detect", "graph-add", "graph-autorange", "graph-range",
               "graph-select", "graph-share", "graph-outline", "graph-labels",
               "graph-coord-loc", "graph-loupe", "graph-copy", "graph-save",
               "graph-load", "graph-persist", "graph-clear", "remove-graph"),
    "Session": ("reload", "watch", "write", "settings", "copy-path",
                "copy-image", "copy-cli-command", "reveal", "version", "quit"),
}

RECENT_GROUP = "Recently used"
MAX_RECENT = 5


def grouped(recent: list[str]) -> list[tuple[str, list[str]]]:
    """The groups as listed for an empty prompt: the recent commands first,
    and only there."""
    groups = [(RECENT_GROUP, list(recent))] if recent else []
    for title, names in COMMAND_GROUPS.items():
        rest = [n for n in names if n not in recent]
        if rest:
            groups.append((title, rest))
    return groups


@dataclass(frozen=True)
class Row:
    name: str
    description: str = ""
    key: str = ""
    group: str = ""      # a header is drawn where this changes


class _PromptLabel(QLabel):
    """The line being typed; reports where in its text it was clicked."""

    clicked = Signal(float)   # x of a left click, from the start of the text

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(event.position().x() - self.contentsRect().left())


class CommandPalette(QFrame):
    row_clicked = Signal(int)
    prompt_clicked = Signal(float)

    WIDTH = 760
    HEIGHT_SHARE = 0.6   # of the image area, at most
    PAD = 10             # left and right of the prompt and the hint

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("palette")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.prompt = _PromptLabel()
        self.prompt.clicked.connect(self.prompt_clicked)
        self.prompt_text = ""   # the prompt without its markup
        self.hint = QLabel()
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        self.hint.setWordWrap(True)

        self.list = QTreeWidget()
        self.list.setColumnCount(3)
        self.list.setHeaderHidden(True)
        self.list.setRootIsDecorated(False)
        self.list.setUniformRowHeights(True)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        header = self.list.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.list.itemClicked.connect(self._on_clicked)

        # Margins rather than style-sheet padding: clicks are measured from
        # the contents rectangle.
        for label in (self.prompt, self.hint):
            label.setContentsMargins(self.PAD, 6, self.PAD, 6)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        layout.addWidget(self.prompt)
        layout.addWidget(self.list)
        layout.addWidget(self.hint)

        self._shown: tuple | None = None   # what the list was last built from
        self._items: list[QTreeWidgetItem] = []
        self._area = QRect()
        self._theme_name = ""
        self.hide()

    def width_for(self, area: QRect) -> int:
        return min(self.WIDTH, max(area.width() - 40, 200))

    def text_width(self, area: QRect) -> int:
        """The room for one line of prompt text."""
        return self.width_for(area) - 2 * self.PAD - 4

    def prompt_metrics(self):
        self._restyle()
        self.prompt.ensurePolished()
        return self.prompt.fontMetrics()

    def show_rows(self, prompt: str, rows: list[Row], cursor: int,
                  hint: str, area: QRect, prompt_html: str | None = None) -> None:
        """Show *rows* with the one at *cursor* highlighted (-1: none) at the
        top of *area*, in the parent's coordinates."""
        self._restyle()
        self.prompt_text = prompt
        # A line too long for the box (a sentence, not a path: those are
        # scrolled by the caller) wraps.
        self.prompt.setWordWrap(
            self.prompt_metrics().horizontalAdvance(prompt) > self.text_width(area))
        if prompt_html is None:
            self.prompt.setTextFormat(Qt.TextFormat.PlainText)
            self.prompt.setText(prompt)
        else:
            self.prompt.setTextFormat(Qt.TextFormat.RichText)
            self.prompt.setText(prompt_html)
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))
        key = (tuple(rows), _theme.current().name)
        if key != self._shown:
            self._shown = key
            self._rebuild(rows)
        self.list.setVisible(bool(rows))
        self._area = area
        self.place()
        self.show()
        self.raise_()
        if 0 <= cursor < len(self._items):
            item = self._items[cursor]
            self.list.setCurrentItem(item)
            if cursor == 0:
                self.list.scrollToTop()   # keeps the first group header visible
            else:
                self.list.scrollToItem(item)
        else:
            self.list.setCurrentItem(None)
            self.list.clearSelection()
            self.list.scrollToTop()

    def selected_name(self) -> str | None:
        items = self.list.selectedItems()
        return items[0].text(0) if items else None

    def names(self) -> list[str]:
        return [item.text(0) for item in self._items]

    def place(self) -> None:
        area = self._area
        width = self.width_for(area)
        limit = int(area.height() * self.HEIGHT_SHARE)
        fixed = (self.prompt.heightForWidth(width) if self.prompt.wordWrap()
                 else self.prompt.sizeHint().height()) + 2
        if not self.hint.isHidden():
            fixed += self.hint.heightForWidth(width)
        height = fixed
        if not self.list.isHidden():
            rows = self.list.topLevelItemCount()
            row = self.list.sizeHintForRow(0) if rows else 0
            height += max(min(rows * row + 4, limit - fixed), 3 * row)
        self.setGeometry(area.x() + (area.width() - width) // 2, area.y(),
                         width, height)

    def _rebuild(self, rows: list[Row]) -> None:
        t = _theme.current()
        self.list.clear()
        self._items = []
        group = ""
        bold = QFont(self.list.font())
        bold.setBold(True)
        for row in rows:
            if row.group != group:
                group = row.group
                head = QTreeWidgetItem([group])
                head.setFlags(Qt.ItemFlag.NoItemFlags)
                head.setFont(0, bold)
                head.setForeground(0, QColor(t.header))
                self.list.addTopLevelItem(head)
                head.setFirstColumnSpanned(True)
            item = QTreeWidgetItem([row.name, row.description, row.key])
            item.setForeground(1, QColor(t.muted))
            item.setForeground(2, QColor(t.accent))
            item.setToolTip(1, row.description)
            self.list.addTopLevelItem(item)
            self._items.append(item)

    def _restyle(self) -> None:
        t = _theme.current()
        if t.name == self._theme_name:
            return
        self._theme_name = t.name
        self.setStyleSheet(
            f"#palette {{ background: {t.surface}; border: 1px solid {t.border_strong}; }}"
            f"QLabel, QTreeWidget {{ color: {t.text}; background: {t.surface}; "
            "font-family: 'Courier New', monospace; font-size: 10pt; border: none; }"
            f"QTreeWidget::item {{ padding: 3px 8px; }}"
            f"QTreeWidget::item:selected {{ background: {t.selection}; "
            f"color: {t.selection_text}; }}"
        )

    def _on_clicked(self, item: QTreeWidgetItem) -> None:
        if item in self._items:
            self.row_clicked.emit(self._items.index(item))
