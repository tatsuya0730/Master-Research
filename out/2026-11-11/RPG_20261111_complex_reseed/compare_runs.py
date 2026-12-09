"""Compare the original complex-RPG experiment with a disjoint-seed repetition."""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'archive'))
from _paths import output_path
from RPG_1013 import plotting_backend


def main():
    plt = plotting_backend()
    import numpy as np
    from matplotlib import font_manager
    font_manager.fontManager.addfont('C:/Windows/Fonts/meiryo.ttc')
    plt.rcParams.update({'font.family': 'Meiryo', 'font.size': 12,
                         'axes.unicode_minus': False, 'axes.spines.top': False,
                         'axes.spines.right': False})
    out = Path(__file__).resolve().parent
    old_dir = output_path('RPG_20261110')
    paths = [old_dir, out]
    manifests = [json.loads((p/'manifest.json').read_text(encoding='utf-8')) for p in paths]
    results = [json.loads((p/'results.json').read_text(encoding='utf-8')) for p in paths]
    assert manifests[0]['config'] == manifests[1]['config']
    assert manifests[0]['engine_sha256'] == manifests[1]['engine_sha256']
    for k in ['battles', 'states', 'repeats']:
        assert manifests[0]['arguments'][k] == manifests[1]['arguments'][k]
    source_sets, continuation_sets = [], []
    for p in paths:
        with (p/'source_battles.csv').open(encoding='utf-8-sig') as f:
            source_sets.append({int(r['seed']) for r in csv.DictReader(f)})
        with (p/'rollouts.csv').open(encoding='utf-8-sig') as f:
            continuation_sets.append({int(r['seed']) for r in csv.DictReader(f)})
    assert not source_sets[0] & source_sets[1]
    assert not continuation_sets[0] & continuation_sets[1]
    assert all(len(s) == 102400 for s in continuation_sets)
    states = list(csv.DictReader((out/'state_results.csv').open(encoding='utf-8-sig')))
    train_ids = {r['battle_id'] for r in states if r['split'] == 'train'}
    test_ids = {r['battle_id'] for r in states if r['split'] == 'test'}
    assert not train_ids & test_ids
    assert sum(int(r['truncated']) for r in states) == 0
    audit = {'date_jst': '2026-11-11', 'same_config': True, 'same_engine': True,
             'same_sample_sizes': True, 'source_seeds_disjoint': True,
             'continuation_seeds_disjoint': True, 'train_test_sources_disjoint': True,
             'truncated': 0, 'old_seed': manifests[0]['arguments']['seed'],
             'new_seed': manifests[1]['arguments']['seed']}
    (out/'reseed_audit.json').write_text(json.dumps(audit, indent=2), encoding='utf-8')
    manifests[1]['repetition_date_jst'] = '2026-11-11'
    manifests[1]['date_field_note'] = 'date_jst is the inherited original experiment protocol date; repetition_date_jst is this run date'
    (out/'manifest.json').write_text(json.dumps(manifests[1], ensure_ascii=False, indent=2), encoding='utf-8')
    names = ['HP比率差', 'LTD2', '撃破時間差']
    keys = ['hp', 'ltd2', 'time']
    colors, labels = ['#4878ad', '#008879'], ['元のシード', '別シード']
    fig, axes = plt.subplots(1, 2, figsize=(13, 7.7))
    fig.subplots_adjust(left=.13, right=.93, top=.76, bottom=.32, wspace=.55)
    y = np.arange(3)
    for run, result in enumerate(results):
        pos = y + (run-.5)*.30
        rho = [result['metrics'][k]['win_spearman'] for k in keys]
        brier = [result['metrics'][k]['brier'] for k in keys]
        ci = [result['metrics'][k]['brier_ci'] for k in keys]
        axes[0].barh(pos, rho, height=.26, color=colors[run], label=labels[run])
        axes[1].barh(pos, brier, height=.26, color=colors[run], label=labels[run],
                     xerr=[[v-lo for v, (lo, hi) in zip(brier, ci)],
                           [hi-v for v, (lo, hi) in zip(brier, ci)]],
                     capsize=3, error_kw={'ecolor': '#333333', 'linewidth': 1})
        for i in range(3):
            axes[0].text(rho[i]+.014, pos[i], f'{rho[i]:.3f}', va='center', fontsize=11)
            axes[1].text(ci[i][1]+.004, pos[i], f'{brier[i]:.4f}', va='center', fontsize=11)
    for ax in axes:
        ax.set_yticks(y, names)
        ax.set_ylim(2.5, -.5)
        ax.grid(axis='x', alpha=.18)
        ax.set_axisbelow(True)
    handles, run_labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, run_labels, loc='upper right', bbox_to_anchor=(.95, .995),
               ncol=2, fontsize=11, frameon=False)
    axes[0].set_xlim(0, 1.04)
    axes[1].set_xlim(0, .25)
    axes[0].set_title('勝率との順位相関 ↑', fontsize=16, pad=13)
    axes[1].set_title('勝率予測誤差（Brier）↓', fontsize=16, pad=13)
    axes[1].set_xlabel('誤差棒：元対戦単位の95%区間', fontsize=11)
    fig.text(.065, .94, '③ 複雑RPG：別シードでの再実験', fontsize=23, weight='bold')
    fig.text(.065, .89, '設定・AI・指標は同じ。元対戦の生成・状態抽出・学習/検証分割・継続対戦の乱数を変更。', fontsize=11)
    fig.text(.065, .845, '各400対戦 → 1,600状態 × 64反復＝102,400継続対戦／未使用120対戦・480状態で評価', fontsize=11)
    rows = []
    for k, name in zip(keys, names):
        a, b = [r['metrics'][k] for r in results]
        rows.append([name, f"{a['win_spearman']:.3f} → {b['win_spearman']:.3f}",
                     f"{a['brier']:.4f} → {b['brier']:.4f}"])
    table_ax = fig.add_axes([.12, .115, .80, .14])
    table_ax.axis('off')
    table = table_ax.table(cellText=rows, colLabels=['指標', '順位相関：元 → 別シード', 'Brier誤差：元 → 別シード'],
                           cellLoc='center', loc='center', colWidths=[.22, .39, .39])
    table.auto_set_font_size(False)
    table.set_fontsize(11)
    table.scale(1, 1.6)
    for (r, c), cell in table.get_celld().items():
        cell.set_facecolor('#e8edf3' if r == 0 else 'white')
        cell.set_edgecolor('#d5dce5')
    fig.text(.065, .055, '同じ方法で勝率変換を再学習。今回の設定内での再現性確認であり、別AI・別能力値への一般化ではない。', fontsize=10)
    fig.savefig(out/'RPG_20261111_complex_reseed_comparison.png', dpi=160, facecolor='white')
    plt.close(fig)
    summary = {'audit': audit, 'old_results': results[0], 'new_results': results[1]}
    (out/'comparison.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'audit': audit, 'comparison': rows,
                      'new_paired_improvements': results[1]['paired_brier_improvements']}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
