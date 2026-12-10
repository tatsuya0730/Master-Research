"""Render actual Tk launcher screens without touching saved user preferences."""
from pathlib import Path
import sys
import tempfile
import time
import faulthandler
faulthandler.dump_traceback_later(12, repeat=True)
import tkinter as tk

from PIL import ImageGrab

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE / 'rpg_gui'))
from experiment_launcher import ExperimentLauncher


with tempfile.TemporaryDirectory() as folder:
    root = tk.Tk()
    app = ExperimentLauncher(root, Path(folder) / 'prefs.json',
                             overrides=dict(output_dir=str(Path(folder) / 'results')))
    root.geometry('1040x820+50+30')
    root.attributes('-topmost', True)

    def capture(name):
        root.update_idletasks()
        ImageGrab.grab(bbox=(root.winfo_rootx(), root.winfo_rooty(),
                            root.winfo_rootx() + root.winfo_width(),
                            root.winfo_rooty() + root.winfo_height())).save(BASE / 'out' / 'rpg_gui' / name)
        print(name, flush=True)

    def title():
        capture('launcher_title.png')
        app.switch_mode('auto')
        app.show_settings()
        root.after(250, settings)

    def settings():
        capture('launcher_settings.png')
        print("before finish", flush=True)
        app.finish_settings()
        print("after finish", flush=True)
        app.preferences['battles'] = 10000
        print("before start", flush=True)
        app.start()
        print("after start", flush=True)
        root.after(350, progress)

    def progress():
        if app.page != 'progress' or app.completed < 5:
            root.after(100, progress)
            return
        capture('launcher_progress.png')
        app.cancel_auto()
        root.after(150, cancelled)

    def cancelled():
        if app.worker is not None:
            root.after(100, cancelled)
            return
        app.preferences['battles'] = 3
        print("before start", flush=True)
        app.start()
        print("after start", flush=True)
        root.after(150, result)

    def result():
        if app.worker is not None:
            root.after(100, result)
            return
        capture('launcher_results.png')
        app.close()

    root.after(250, title)
    root.after(20000, lambda: root.destroy())
    root.mainloop()
