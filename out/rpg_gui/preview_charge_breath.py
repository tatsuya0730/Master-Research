"""Capture the charge cue and heavy attack for visual inspection."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'rpg_gui'))
import tkinter as tk
from PIL import ImageGrab
from main import App
from battle import Intent, BOSS_DAMAGE

root = tk.Tk()
app = App(root)
root.geometry('1120x820+120+80')
root.attributes('-topmost', True)
app.battle.boss_charging = True
app.battle.intent = Intent('heavy', 2, BOSS_DAMAGE['heavy'])
app.refresh()
app.append_log('紅翼竜が力をためている……！')

def capture(name):
    ImageGrab.grab(bbox=(root.winfo_rootx(), root.winfo_rooty(),
                        root.winfo_rootx()+root.winfo_width(),
                        root.winfo_rooty()+root.winfo_height())).save(Path(__file__).parent / name)

def breath():
    for i in range(3):
        app.battle.plan(i, 'guard')
    app.execute()
    if app.timer:
        root.after_cancel(app.timer)
        app.timer = None
    index = next(i for i, e in enumerate(app.last_events) if e.get('action') == 'heavy')
    app.play_event(index)

root.after(800, lambda: capture('dragon_charge.png'))
root.after(1200, breath)
root.after(1630, lambda: capture('dragon_heavy_breath.png'))
root.after(2600, root.destroy)
root.mainloop()
