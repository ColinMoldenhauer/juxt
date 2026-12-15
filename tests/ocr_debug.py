"""Temporary: what does tesseract read from the rendered plots on this platform?"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtGui import QFont, QFontInfo
from PySide6.QtWidgets import QApplication

app = QApplication([])
from juxt import graph_ocr
from juxt.config import Config, _auto_keys
from juxt.viewer import ImageView
from test_graph_autorange import BOX, render_plot, ticks

f = QFont()
f.setPixelSize(18)
print("font used:", QFontInfo(f).family(), QFontInfo(f).pixelSize(), "px")
print("tesseract:", graph_ocr.find_tesseract())
pm = render_plot(ticks(0, 2, 4, 6, 8, 10), ticks(100, 150, 200, 250, 300))
pm.save("dbg_plot.png")

orig, n = graph_ocr.ocr_words, [0]


def spy(exe, png, x0, y0, scale, psm=6):
    n[0] += 1
    open(f"dbg_strip{n[0]}_psm{psm}.png", "wb").write(png)
    words = orig(exe, png, x0, y0, scale, psm)
    print(f"strip {n[0]} psm {psm} from ({x0},{y0}):",
          [(w.text, round(w.conf), round(w.cx), round(w.cy)) for w in words])
    return words


graph_ocr.ocr_words = spy
axes = {"sensor": ["A"], "date": ["d1"]}
v = ImageView(Config(template="x/{sensor}_{date}.png", axes=axes, keys=_auto_keys(axes)), {(0, 0): pm})
v.resize(1000, 700)
v.show()
l, t, r, b = BOX
v._graph_set(create=True).add((l + 0.5, b + 0.5), (r + 0.5, t + 0.5))
v._cmd_execute("graph-autorange")
print("flash:", v._flash_msg)
