"""PNG assets with native Tk nearest-neighbor sampling and integer scaling."""
from pathlib import Path
import tkinter as tk


ASSET_DIR = Path(__file__).resolve().parents[1] / 'image' / 'rpg'


class PixelAssets:
    # Transparent pixels below the visible soles, after native subsampling.
    foot_padding = {'warrior': 2, 'mage': 2, 'priest': 2}

    def __init__(self, master):
        self.base = {}
        self.cache = {}
        self.gray_base = {}
        # Party PNGs are already at display resolution; load them at exactly 1:1.
        files = {'background': ('background_ruins_v1.png', 4, 1),
                 'dragon': ('dragon_face_short_v8.png', 5, 1),
                 'warrior': ('display/warrior.png', 1, 1),
                 'mage': ('display/mage.png', 1, 1),
                 'priest': ('display/priest.png', 1, 1)}
        for name, (filename, sample, display_zoom) in files.items():
            original = tk.PhotoImage(master=master, file=str(ASSET_DIR / filename))
            logical = original.subsample(sample, sample)
            self.base[name] = logical.zoom(display_zoom, display_zoom)
            if name in self.foot_padding:
                gray = logical.copy()
                for y in range(logical.height()):
                    for x in range(logical.width()):
                        if not logical.transparency_get(x, y):
                            r, g, b = logical.get(x, y)
                            value = round(.2126*r + .7152*g + .0722*b)
                            gray.put(f'#{value:02x}{value:02x}{value:02x}', (x, y))
                self.gray_base[name] = gray.zoom(display_zoom, display_zoom)

    def image(self, name, zoom=1, grayscale=False):
        key = name, max(1, int(zoom)), grayscale
        if key not in self.cache:
            source = self.gray_base[name] if grayscale else self.base[name]
            self.cache[key] = source.zoom(key[1], key[1])
        return self.cache[key]
