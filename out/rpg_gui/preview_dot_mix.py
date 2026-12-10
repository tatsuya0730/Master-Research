"""Preview fonts and battle without writing user preferences or battle logs."""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE / 'rpg_gui'))
from main import App
from tkinter import font
import tkinter as tk
from PIL import ImageGrab

root = tk.Tk()
app = App(root, record_logs=False)
root.attributes('-topmost', True)
for family in ('DotGothic16', 'Orbitron'):
    actual = font.Font(root=root, family=family, size=12).actual('family')
    expected = {'DotGothic16': ('DotGothic16', 'ドットゴシック16'),
                'Orbitron': ('Orbitron',)}
    assert actual in expected[family], (family, actual)
    print('Loaded:', actual, flush=True)

def capture():
    ImageGrab.grab(bbox=(root.winfo_rootx(), root.winfo_rooty(),
                        root.winfo_rootx() + root.winfo_width(),
                        root.winfo_rooty() + root.winfo_height())).save(
                            BASE / 'out/rpg_gui/dot_mix_battle.png')
    root.after(100, app.close)

root.after(600, capture)
root.mainloop()
