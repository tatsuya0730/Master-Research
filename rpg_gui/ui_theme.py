"""Shared classic command-window palette for battle and experiment screens."""
BG = '#090e21'
PANEL = '#102764'
WHITE = '#eef3ff'
MUTED = '#a1b4d4'
GOLD = '#f2cf79'
CYAN = '#78dbdb'
RED = '#ff6262'
BORDER = '#91a8cf'
INPUT = '#0c1b3a'
BUTTON = '#193872'
ACTIVE = '#31579b'
BODY_FONT = 'Yu Gothic'
TITLE_FONT = 'DotGothic16'
BUTTON_FONT = TITLE_FONT
NUMBER_FONT = 'Orbitron'


def load_bundled_fonts():
    """Register bundled fonts for this process only; no OS installation needed."""
    import sys
    if sys.platform != 'win32':
        return
    import ctypes
    from pathlib import Path
    register = ctypes.windll.gdi32.AddFontResourceExW
    register.argtypes = [ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]
    register.restype = ctypes.c_int
    folder = Path(__file__).resolve().parent / 'assets' / 'fonts'
    for filename in ('DotGothic16-Regular.ttf', 'Orbitron-Regular.ttf'):
        if not register(str(folder / filename), 0x10, None):
            import warnings
            warnings.warn('同梱フォントを読み込めませんでした：' + filename)


load_bundled_fonts()


def centered_geometry(width, height, work_width, work_height, left=0, top=0):
    width = min(width, max(320, work_width - 32))
    height = min(height, max(360, work_height - 60))
    x = left + max(0, (work_width - width) // 2)
    y = top + max(0, (work_height - height - 30) // 2)
    return width, height, f'{width}x{height}+{x}+{y}'


def center_window(root, width, height):
    left, top = 0, 0
    work_width, work_height = root.winfo_screenwidth(), root.winfo_screenheight()
    try:
        import ctypes
        from ctypes import wintypes
        rect = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0):
            left, top = rect.left, rect.top
            work_width, work_height = rect.right - rect.left, rect.bottom - rect.top
    except (AttributeError, OSError):
        pass
    width, height, geometry = centered_geometry(width, height, work_width, work_height, left, top)
    minimum = root.minsize()
    root.minsize(min(minimum[0], width), min(minimum[1], height))
    root.geometry(geometry)
