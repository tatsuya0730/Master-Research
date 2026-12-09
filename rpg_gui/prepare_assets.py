"""Pack source art into native display PNGs; game loads these at 1:1."""
from pathlib import Path
import tkinter as tk


def prepare():
    root = tk.Tk()
    root.withdraw()
    folder = Path(__file__).resolve().parents[1] / 'image/rpg'
    output = folder / 'display'
    output.mkdir(exist_ok=True)
    for name, source in [('warrior', 'warrior_red_v2.png'),
                         ('mage', 'mage_purple_v2.png'),
                         ('priest', 'priest_white_v2.png')]:
        original = tk.PhotoImage(master=root, file=str(folder / source))
        packed = original.subsample(15, 15)
        packed.write(str(output / (name + '.png')), format='png')
        print(name, packed.width(), packed.height())
    root.destroy()


if __name__ == '__main__':
    prepare()
