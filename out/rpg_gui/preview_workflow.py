"""Preview all workflow screens using a disposable environment library."""
from pathlib import Path
import sys
import tempfile
import tkinter as tk
import faulthandler
from unittest.mock import patch
from PIL import ImageGrab

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE / 'rpg_gui'))
from experiment_launcher import ExperimentLauncher

faulthandler.dump_traceback_later(20)
with tempfile.TemporaryDirectory() as folder:
    confirmation = patch('workflow_screens.messagebox.askyesno', return_value=True)
    confirmation.start()
    root = tk.Tk()
    app = ExperimentLauncher(root, Path(folder) / 'prefs.json',
                             overrides=dict(output_dir=str(Path(folder) / 'results')))
    root.attributes('-topmost', True)

    def capture(name):
        root.update_idletasks()
        ImageGrab.grab(bbox=(root.winfo_rootx(), root.winfo_rooty(),
                            root.winfo_rootx() + root.winfo_width(),
                            root.winfo_rooty() + root.winfo_height())).save(BASE / 'out' / 'rpg_gui' / name)
        print(name, flush=True)

    def title():
        capture('workflow_title.png')
        app.show_settings()
        root.after(250, balance)

    def balance():
        capture('workflow_balance.png')
        app.finish_settings()
        app.confirm_environment()
        root.after(250, learning_title)

    def learning_title():
        capture('workflow_learning_title.png')
        app.show_settings()
        root.after(250, learning)

    def learning():
        capture('workflow_learning.png')
        app.finish_settings()
        app.switch_mode('participant')
        root.after(250, participant)

    def participant():
        capture('workflow_participant.png')
        app.switch_mode('learning')
        app.preferences['training'].update(boss_episodes=1000, validation_battles=1, checkpoint_every=100, eval_battles=1)
        app.start_training('boss')
        root.after(350, progress)

    def progress():
        capture('workflow_progress.png')
        app.cancel_auto()
        root.after(150, cancelled)

    def cancelled():
        if app.worker is not None:
            root.after(100, cancelled)
            return
        if not hasattr(app, 'preview_finished'):
            app.preview_finished = True
            app.preferences['training']['boss_episodes'] = 2
            app.preferences['training']['checkpoint_every'] = 1
            app.start_training('boss')
            root.after(150, cancelled)
            return
        capture('workflow_results.png')
        app.close()

    root.after(500, title)
    root.after(18000, app.close)
    root.mainloop()
    confirmation.stop()
faulthandler.cancel_dump_traceback_later()
