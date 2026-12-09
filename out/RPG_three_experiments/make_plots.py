"""Slide-sized Python figures focused on choosing a win-probability indicator."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'archive'))
from _paths import output_path
from RPG_1013 import plotting_backend

plt = plotting_backend()
from matplotlib import font_manager
from PIL import Image
font_manager.fontManager.addfont('C:/Windows/Fonts/YuGothM.ttc')
plt.rcParams.update({'font.family': 'Yu Gothic', 'font.size': 15,
                     'axes.unicode_minus': False, 'axes.spines.top': False,
                     'axes.spines.right': False})
OUT = Path(__file__).resolve().parent
cases = [('simple', output_path('RPG_20261111') / 'results.json'),
         ('intermediate', output_path('RPG_20261111_intermediate_balanced') / 'results.json'),
         ('complex', output_path('RPG_20261110') / 'results.json')]
keys = ['hp', 'ltd2', 'time']
names = ['HP比率差', 'LTD2', '撃破時間差']
colors = ['#3572b0', '#b07812', '#008878']
for tag, relative in cases:
    result = json.loads((ROOT / relative).read_text(encoding='utf-8'))
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2), dpi=100)
    fig.subplots_adjust(left=.15, right=.94, bottom=.19, top=.80, wspace=.56)
    rho = [result['metrics'][k]['win_spearman'] for k in keys]
    brier = [result['metrics'][k]['brier'] for k in keys]
    intervals = [result['metrics'][k]['brier_ci'] for k in keys]
    axes[0].barh(range(3), rho, color=colors, height=.48)
    axes[1].barh(range(3), brier, color=colors, height=.48,
                 xerr=[[v-lo for v, (lo, hi) in zip(brier, intervals)],
                       [hi-v for v, (lo, hi) in zip(brier, intervals)]],
                 capsize=4, error_kw={'ecolor': '#333333', 'linewidth': 1})
    for ax, values, limit, fmt in [(axes[0], rho, 1.1, '.3f'),
                                   (axes[1], brier, .24, '.4f')]:
        ax.set_yticks(range(3), names, fontsize=16)
        ax.invert_yaxis()
        ax.set_xlim(0, limit)
        ax.set_ylim(2.6, -.6)
        ax.grid(axis='x', alpha=.2)
        ax.set_axisbelow(True)
        ax.tick_params(axis='x', labelsize=12)
        for i, value in enumerate(values):
            offset = .02 if ax is axes[0] else .004
            if ax is axes[1]:
                offset += intervals[i][1] - value
            ax.text(value+offset, i, format(value, fmt), va='center', fontsize=16, weight='bold')
    axes[0].set_title('勝率との順位相関 ↑', fontsize=19, pad=16)
    axes[1].set_title('勝率予測誤差（Brier）↓', fontsize=19, pad=16)
    axes[0].set_xlabel('高いほど勝ちやすい順に並ぶ', fontsize=14)
    axes[1].set_xlabel('小さいほど良い／誤差棒は95%区間', fontsize=14)
    image_path = OUT / f'{tag}_selection.png'
    fig.savefig(image_path, dpi=100, facecolor='white')
    plt.close(fig)
    with Image.open(image_path) as image:
        image.convert('P', palette=Image.Palette.ADAPTIVE, colors=64).save(image_path, optimize=True)
    print(tag, image_path.stat().st_size)
