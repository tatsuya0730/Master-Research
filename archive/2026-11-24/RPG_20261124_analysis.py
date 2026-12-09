"""Frozen-model analysis of the predeclared November 24 experiment."""

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import csv
import json
from pathlib import Path
import numpy as np
from RPG_20261124 import ROOT, MODELS, KINDS, POLICIES

LABELS = {'hp': 'HP比率差', 'ltd2': 'LTD2', 'time': '撃破時間差',
          'hp_joint': 'HP差＋残量（2入力）', 'resource_time': 'MP・回復込み時間差'}


def read(path):
    with path.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def arr(rows, key):
    return np.array([float(r[key]) for r in rows])


def sigmoid(x):
    return 1/(1+np.exp(-np.clip(x, -40, 40)))


def fit(rows, keys, equal=False):
    x = np.column_stack([arr(rows, k) for k in keys])
    y, bid = arr(rows, 'win_rate'), arr(rows, 'battle_id')
    weights = np.ones(len(rows))
    if equal:
        for b in np.unique(bid):
            weights[bid == b] = 1/(bid == b).sum()
        weights *= len(rows)/weights.sum()
    center = np.average(x, axis=0, weights=weights)
    scale = np.sqrt(np.average((x-center)**2, axis=0, weights=weights))
    scale[scale < 1e-12] = 1.
    X = np.column_stack([np.ones(len(x)), (x-center)/scale])
    mean = float(np.average(y, weights=weights))
    if mean in (0., 1.):
        return {'keys': keys, 'center': center.tolist(), 'scale': scale.tolist(),
                'constant': mean, 'degenerate': True}
    beta = np.zeros(X.shape[1])
    beta[0] = np.log(mean/(1-mean))
    penalty = np.eye(len(beta))*1e-6
    penalty[0, 0] = 0.
    def objective(v):
        z = X@v
        return np.sum(weights*(np.logaddexp(0, z)-y*z)) + .5*v@penalty@v
    converged = False
    for _ in range(200):
        p = sigmoid(X@beta)
        grad = X.T@(weights*(p-y)) + penalty@beta
        if np.max(abs(grad))/weights.sum() < 1e-8:
            converged = True
            break
        hessian = X.T@((weights*np.maximum(p*(1-p), 1e-12))[:, None]*X) + penalty
        delta = np.linalg.solve(hessian, grad)
        step, before = 1., objective(beta)
        while step > 1e-9 and objective(beta-step*delta) > before:
            step *= .5
        beta -= step*delta
    assert converged, (keys, np.max(abs(grad)))
    return {'keys': keys, 'center': center.tolist(), 'scale': scale.tolist(),
            'beta': beta.tolist(), 'degenerate': False, 'ridge': 1e-6,
            'max_mean_gradient': float(np.max(abs(grad))/weights.sum())}


def predict(model, rows):
    if 'constant' in model:
        return np.full(len(rows), model['constant'])
    x = np.column_stack([arr(rows, k) for k in model['keys']])
    return sigmoid(np.column_stack([np.ones(len(x)), (x-model['center'])/model['scale']])@model['beta'])


def rank(x):
    order = np.argsort(x, kind='stable')
    values, first, counts = np.unique(x[order], return_index=True, return_counts=True)
    result = np.empty(len(x), dtype=float)
    result[order] = np.repeat(first+(counts-1)/2, counts)
    return result


def spearman(x, y):
    x, y = rank(x), rank(y)
    if x.std() < 1e-12 or y.std() < 1e-12:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def comparisons(rows, predictions):
    q, bid, hp = arr(rows, 'win_rate'), arr(rows, 'battle_id'), arr(rows, 'hp')
    # All pairs, in bounded blocks; no pair subsampling.
    scores = {k: arr(rows, k) for k in ['hp', 'ltd2', 'time', 'resource_time']}
    scores['hp_joint_calibrated'] = predictions['hp_joint']
    totals = {g: 0 for g in ['all', 'matched', 'change']}
    credits = {g: {k: 0. for k in scores} for g in totals}
    for start in range(0, len(rows), 64):
        i = np.arange(start, min(start+64, len(rows)))[:, None]
        j = np.arange(len(rows))[None, :]
        diff = q[i]-q[j]
        valid = (j > i) & (bid[i] != bid[j]) & (abs(diff) >= .20)
        for group, mask in [('all', valid), ('matched', valid & (abs(hp[i]-hp[j]) <= .05))]:
            totals[group] += int(mask.sum())
            for key, x in scores.items():
                d = x[i]-x[j]
                credits[group][key] += float(np.where(abs(d) < 1e-10, .5, d*diff > 0)[mask].sum())
    left, right = [], []
    for b in np.unique(bid):
        ids = np.flatnonzero(bid == b)
        ids = ids[np.argsort(arr([rows[i] for i in ids], 'elapsed_turns'))]
        for i, j in zip(ids[:-1], ids[1:]):
            if abs(q[i]-q[j]) >= .20:
                left.append(i)
                right.append(j)
    left, right = np.array(left, dtype=int), np.array(right, dtype=int)
    totals['change'] = len(left)
    for key, x in scores.items():
        d = x[left]-x[right]
        credits['change'][key] = float(np.where(abs(d) < 1e-10, .5, d*(q[left]-q[right]) > 0).sum())
    return {g: {'pairs': totals[g], 'accuracy': {k: v/totals[g] if totals[g] else None
                                               for k, v in credits[g].items()}} for g in totals}


def analyze(out, manifest):
    rows = read(out/'state_results.csv')
    train = [r for r in rows if r['split'] == 'train']
    test = [r for r in rows if r['split'] == 'test']
    initial = [r for r in rows if r['split'] == 'initial'][0]
    assert len({r['battle_id'] for r in train}) == 280
    assert len({r['battle_id'] for r in test}) == 120
    assert not ({r['battle_id'] for r in train} & {r['battle_id'] for r in test})
    bid, q = arr(test, 'battle_id'), arr(test, 'win_rate')
    ids = np.unique(bid)
    rng = np.random.default_rng(20261124)
    boot = rng.integers(0, len(ids), (1000, len(ids)))
    counts = np.array([(bid == b).sum() for b in ids])
    def summary(values):
        sums = np.array([values[bid == b].sum() for b in ids])
        resampled = sums[boot].sum(axis=1)/counts[boot].sum(axis=1)
        return {'mean': float(values.mean()), 'ci95': np.quantile(resampled, [.025, .975]).tolist(),
                'equal_battle_mean': float((sums/counts).mean())}
    truncated = manifest['rollout_truncated'] > 0 or manifest['source_truncated'] > 0
    result = {k: v for k, v in manifest.items() if k != 'configuration'}
    result.update(train_states=len(train), test_states=len(test), test_battles=len(ids),
                  eligible_for_final_ranking=not truncated,
                  test_mean_win_rate=float(q.mean()),
                  test_win_rate_range=[float(q.min()), float(q.max())],
                  saturated=bool(np.ptp(q) == 0), initial_probe=initial, metrics={}, models={})
    if truncated:
        result['status'] = 'censored at original100-turn cap; no final Brier/ranking issued'
        return result, None, test
    predictions, losses = {}, {}
    for key, features in MODELS.items():
        model = fit(train, features)
        p = predict(model, test)
        loss = (p-q)**2 + q*(1-q)
        predictions[key], losses[key] = p, loss
        result['models'][key] = model
        metric = summary(loss)
        metric['equal_battle_fit_and_evaluation'] = summary(
            (predict(fit(train, features, True), test)-q)**2+q*(1-q))['equal_battle_mean']
        metric['spearman_raw'] = None if key == 'hp_joint' else spearman(arr(test, key), q)
        metric['spearman_calibrated'] = spearman(p, q)
        result['metrics'][key] = metric
    base = arr(train, 'win_rate').mean()
    result['constant_brier'] = summary((base-q)**2 + q*(1-q))
    result['paired_improvements'] = {a+'_minus_'+b: summary(losses[a]-losses[b])
                                       for a, b in [('hp', 'hp_joint'), ('time', 'resource_time'),
                                                    ('hp', 'resource_time'), ('ltd2', 'resource_time')]}
    result['comparisons'] = comparisons(test, predictions)
    masks = {'both_high_hp': (arr(test, 'party_hp_ratio') >= .8) & (arr(test, 'enemy_hp_ratio') >= .8),
             'both_low_hp': (arr(test, 'party_hp_ratio') <= .2) & (arr(test, 'enemy_hp_ratio') <= .2),
             'priest_dead': arr(test, 'priest_alive') == 0,
             'priest_mp_insufficient': (arr(test, 'priest_alive') == 1) & (arr(test, 'priest_mp') < 8),
             'enemy_eliminated': arr(test, 'enemy_alive') < manifest['enemies']}
    result['groups'] = {}
    for group, mask in masks.items():
        result['groups'][group] = {'states': int(mask.sum()), 'battles': len(np.unique(bid[mask])),
                                  'brier': {k: float(v[mask].mean()) if mask.any() else None for k, v in losses.items()}}
    # Direct raw binary recomputation, independent from the binomial aggregate formula.
    by_sid = {int(r['state_id']): [predictions[k][i] for k in MODELS] for i, r in enumerate(test)}
    raw, n, seen = np.zeros(len(MODELS)), 0, set()
    with (out/'rollouts.csv').open(encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for r in reader:
            p = by_sid.get(int(r['state_id']))
            if p is not None:
                y = float(r['outcome'] == 'win')
                raw += (np.array(p)-y)**2
                n += 1
    assert n == len(test)*64
    assert np.allclose(raw/n, [result['metrics'][k]['mean'] for k in MODELS], atol=1e-10)
    result['raw_brier_verified'] = True
    for i, r in enumerate(test):
        r.update({f'predicted_win_{key}': float(p[i]) for key, p in predictions.items()})
    from RPG_20261110 import write_csv
    write_csv(out/'heldout_predictions.csv', test)
    return result, result['models'], test


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--partial', action='store_true')
    args = parser.parse_args()
    summaries, datasets = [], []
    manifest = json.loads((ROOT/'manifest.json').read_text(encoding='utf-8'))
    for kind, party, enemies, policy in manifest['conditions']:
        tag = f'{kind}_p{party}_e{enemies}_{policy}'
        out = ROOT/tag
        if args.partial and not (out/'complete.json').exists():
            continue
        complete = json.loads((out/'complete.json').read_text(encoding='utf-8'))
        result, models, test = analyze(out, complete)
        (out/'analysis.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        summaries.append(result)
        datasets.append((models, test))
        print('ANALYZED', tag, 'censored' if not result['eligible_for_final_ranking'] else
              {k: round(v['mean'], 4) for k, v in result['metrics'].items()}, flush=True)
    transfers = []
    for i, (models, _) in enumerate(datasets):
        if models is None:
            continue
        for j, (_, rows) in enumerate(datasets):
            if not summaries[j]['eligible_for_final_ranking']:
                continue
            # Same party size, enemy count, and policy across the three environments.
            if any(summaries[i][k] != summaries[j][k] for k in ['party', 'enemies', 'policy']):
                continue
            q = arr(rows, 'win_rate')
            transfers.append({'from': summaries[i]['tag'], 'to': summaries[j]['tag'],
                              'brier': {k: float(((predict(m, rows)-q)**2+q*(1-q)).mean()) for k, m in models.items()}})
    result = {'date_jst': '2026-11-24', 'analysis_date_jst': '2026-11-25', 'conditions': summaries, 'transfer': transfers,
              'notes': ['HP joint is a two-input calibrated predictor, not a scalar advantage score.',
                        'No rankings for censored or constant-outcome conditions.',
                        'Finite resource score is an approximate budget, no future resurrection or enemy elimination model.',
                        'Intervals condition on frozen calibration; exploration across many conditions, no multiple-test claim.']}
    (ROOT/('partial_results.json' if args.partial else 'results.json')).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    if args.partial:
        return
    report(summaries)
    findings(summaries)
    plot(summaries)
    diagnostic_plot()


def diagnostic_plot():
    from RPG_1013 import plotting_backend
    plt = plotting_backend()
    plt.rcParams['font.family'] = 'Meiryo'
    rows = read(ROOT/'diagnostic_probes.csv')
    fig, axes = plt.subplots(2, 3, figsize=(15, 8))
    for col, (kind, party) in enumerate([('simple', 3), ('intermediate', 3), ('complex', 4)]):
        group = [r for r in rows if r['kind'] == kind and r['party'] == str(party)
                 and r['enemies'] == '1' and r['policy'] == 'rule']
        q = arr(group, 'win_rate')
        axes[0, col].bar(range(3), q, color=['#477bb5', '#328866', '#ca6355'])
        # Wilson intervals make finite-sample uncertainty visible, even at 0/64 or64/64.
        center = (q+1.96**2/(2*64))/(1+1.96**2/64)
        half = 1.96*np.sqrt(q*(1-q)/64+1.96**2/(4*64**2))/(1+1.96**2/64)
        axes[0, col].errorbar(range(3), center, yerr=half, fmt='none', color='#222', capsize=4)
        axes[0, col].set_ylim(0, 1.12)
        for x, value in enumerate(q):
            axes[0, col].text(x, min(value+.07, 1.06), f'{value:.1%}', ha='center')
        axes[0, col].set_title(f'{kind}・味方{party}人対敵1体')
        axes[0, col].set_ylabel('64継続の勝率・Wilson95%区間')
        axes[1, col].bar(range(3), arr(group, 'mean_turns'), color=['#477bb5', '#328866', '#ca6355'])
        axes[1, col].set_ylabel('決着までの平均ターン数')
        for row in range(2):
            axes[row, col].set_xticks(range(3), ['双方HP100%\nMP満タン', '双方HP10%\nMP満タン', '双方HP10%\nMPゼロ'])
            axes[row, col].grid(axis='y', alpha=.2)
    fig.suptitle('HP比率差がすべて0でも、戦況は異なる', fontsize=20)
    fig.text(.04, .025, 'HP残量水準：左から1.0、0.1、0.1。rule方策。人工状態の診断であり、主評価の学習・評価には使用していない。\n同じHPでもMPの有無で勝率が変わる。単純環境はMPなし。64反復の推定誤差と、人工状態の限界に注意。', fontsize=11)
    fig.tight_layout(rect=[0, .09, 1, .94])
    fig.savefig(ROOT/'diagnostic_comparison.png', dpi=160)
    plt.close(fig)


def report(rows):
    lines = ['# RPG戦況指標の拡張実験（開始2026-11-24・集計2026-11-25）', '',
             '旧HP比率差・LTD2・撃破時間差を維持し、HP差＋HP残量の2入力モデルとMP・回復込み時間差を追加。', '',
             '- 3環境×味方3/4人×敵1/3体×勇者3方策＝36条件。各400戦闘、全非終端ターン、各64継続。',
             '- 能力値・命中率・元シード・70/30の戦闘単位分離・100ターン上限を継承。再バランス調整なし。',
             '- 100ターン打ち切りのある条件は最終順位を出さない。全勝・全敗に近い条件では指標の識別性能を判断しない。',
             '- HP残量水準＝（味方HP比率＋敵HP比率）/2。HP比率差と合わせた2入力で評価。単一指標よりパラメータが1つ多い。',
             '- MP・回復込み時間差：有限の魔法回数、僧侶MP、想定生存期間、回復による攻撃手番消費を近似。将来の蘇生・補助・敵撃破による火力低下は未対応。',
             '- 敵3体は元ボスの総HP・基礎攻撃力を整数配分。防御力・素早さ・行動方式は継承するため、実効火力や難度が等しいという意味ではない。',
             '- 複雑環境のruleは旧ルールの12%代替行動も維持。optimalではない。grieferは防御優先、他では回復せず通常攻撃。',
             '- 単純環境は攻撃しかなく、敵1体でruleとgrieferは同一。randomは行動選択の乱数消費が異なる。強さ3段階とは解釈しない。',
             '- 初期状態は条件ごとに1状態64継続を別保存し、学習・評価から除外。双方高HP/低HPの実測群数もanalysis.jsonに保存。',
             '- Brierは個別勝敗から再計算して確認。区間は戦闘単位1000回ブートストラップ、変換式固定。相打ちは非勝利として扱い別保存。',
             '- HPの2入力モデルの見分け率は勝率変換後。他4指標は変換前。両者を同じ生指標の順位として扱わない。', '',
             '|環境|味方|敵|方策|元戦闘勝率|評価状態|HP差|LTD2|時間差|HP差＋残量|MP・回復時間差|状態|',
             '|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|']
    for r in rows:
        numbers = [f'{r["metrics"][k]["mean"]:.4f}' if r['metrics'] else '—' for k in MODELS]
        status = ('打ち切りあり' if not r['eligible_for_final_ranking'] else
                  '勝率一定' if r['saturated'] else '探索的評価')
        lines.append('|'+ '|'.join([r['kind'], str(r['party']), str(r['enemies']), r['policy'],
                                    f'{r["source_wins"]/400:.1%}', str(r['test_states']), *numbers, status])+'|')
    total = sum(r['continuations'] for r in rows)
    censored = sum(r['rollout_truncated'] for r in rows)
    lines += ['', f'合計：14,400元戦闘、{sum(r["states"] for r in rows):,}非終端状態、初期状態36件、{total:,}継続。打ち切り継続{censored:,}件。', '',
              '数値の小さいBrierが良い。ただし条件間で勝率分布が異なるため、絶対値で環境の予測しやすさを比較しない。', '',
              '再現：RPG_20261124.py --verify → --protocol → --workers 6 → RPG_20261124_analysis.py。完了済み条件は再実行時にスキップする。',
              'manifest.jsonに事前設定・元コードのSHA256。条件別に全状態・全継続・元戦闘・予測・評価を保存。旧出力の上書きなし。']
    (ROOT/'README.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')


def findings(rows):
    by_tag = {r['tag']: r for r in rows}
    lines = ['# 実験結果の読み取り', '',
             '実験開始2026-11-24、集計2026-11-25。旧出力は保持。詳細設定はSETTINGS.md。', '',
             '## 以前と同じ人数・敵数・方策での比較', '',
             '下表の各行は同じ新規継続結果に対して比較している。旧実験のBrier値との差を指標変更の効果とは扱わない。', '',
             '|環境|HP比率差|HP差＋残量|LTD2|撃破時間差|MP・回復込み時間差|',
             '|---|---:|---:|---:|---:|---:|']
    native = [('単純・3人対1体', 'simple_p3_e1_rule'),
              ('中間・3人対1体', 'intermediate_p3_e1_rule'),
              ('複雑・4人対1体', 'complex_p4_e1_rule')]
    for label, tag in native:
        r = by_tag[tag]
        lines.append('|'+label+'|'+'|'.join(f'{r["metrics"][k]["mean"]:.6f}' if r['metrics'] else '打ち切り' for k in ['hp', 'hp_joint', 'ltd2', 'time', 'resource_time'])+'|')
    lines += ['', 'Brierは小さいほど良い。HP差＋残量は2入力、他は1入力である。', '',
              '## 対応のある誤差差', '',
              '改善量＝旧候補の誤差−追加候補の誤差。正なら追加候補が良い。区間は元戦闘単位1000回の再抽出、変換式固定。', '',
              '|環境|HP差→HP差＋残量の改善量 [95%区間]|時間差→MP・回復込みの改善量 [95%区間]|',
              '|---|---|---|']
    for label, tag in native:
        r = by_tag[tag]
        cells = []
        for key in ['hp_minus_hp_joint', 'time_minus_resource_time']:
            if not r['metrics']:
                cells.append('打ち切り')
            else:
                s = r['paired_improvements'][key]
                cells.append(f'{s["mean"]:+.6f} [{s["ci95"][0]:+.6f}, {s["ci95"][1]:+.6f}]')
        lines.append('|'+label+'|'+'|'.join(cells)+'|')
    eligible = [r for r in rows if r['eligible_for_final_ranking'] and not r['saturated']]
    constant = sum(r['saturated'] for r in rows)
    censored = sum(not r['eligible_for_final_ranking'] for r in rows)
    lines += ['', '## 判断の範囲', '',
              f'- 36条件中、評価側の推定勝率が完全に一定の条件は{constant}件、打ち切りがある条件は{censored}件。これらの低いBrierを高い識別性能と解釈しない。',
              '- 全勝・全敗に近い条件は、完全に一定でなくても評価材料が少ない。条件別の勝率範囲・定数予測の誤差をresults.jsonに保存。',
              '- HP残量は双方100%と双方10%を区別できるが、その追加がすべての環境で勝率予測を改善するとは限らない。',
              '- MP・回復指標は有限資源と回復手番の近似。実際の方策の無駄な行動や将来の蘇生・敵撃破順を完全に表現しない。',
              '- 36条件の探索的比較であり、複数比較を補正した有意性や別シード・人間プレイヤーへの一般化は主張しない。',
              '- 敵3体は総基礎攻撃力を配分しても、防御減算・撃破による手数減少・全体攻撃の回数が変わる。純粋な敵人数だけの因果効果とはしない。',
              '- griefer相当は意図的な妨害規則であり、初心者のモデルではない。複雑環境では防御し続けるため勝利が起きない。', '',
              '## HPとMPの人工状態による診断', '',
              '主実験から分離した人工状態で、各64回継続した。主評価の学習・評価・指標の定義選択には使用していない。', '',
              '|環境|双方HP100%・MP満タンの勝率|双方HP10%・MP満タンの勝率|双方HP10%・MPゼロの勝率|',
              '|---|---:|---:|---:|']
    diagnostic = read(ROOT/'diagnostic_probes.csv')
    for label, kind, party in [('単純', 'simple', 3), ('中間', 'intermediate', 3), ('複雑', 'complex', 4)]:
        group = [r for r in diagnostic if r['kind'] == kind and int(r['party']) == party
                 and r['policy'] == 'rule' and r['enemies'] == '1']
        lines.append('|'+label+'|'+'|'.join(f'{float(r["win_rate"]):.1%}' for r in group)+'|')
    lines += ['', 'いずれもHP比率差は0。HP残量水準は順に1.0、0.1、0.1。人工状態は自然な戦闘から到達できるとは限らず、64回推定には誤差がある。', '',
              '## 検証', '',
              '- 元人数・敵1体の3環境で各12戦闘の全ターン・乱数が旧エンジンと一致。',
              '- 保存済み400元戦闘の結果・長さ・分割・全ターン収集の一致を独立監査。',
              '- 全継続の件数・シード・勝敗カウントと、保存状態のHP/MP範囲を監査。',
              '- Brierは元の各継続の二値勝敗から独立再計算して照合。',
              '- 詳細はaudit.json、条件別analysis.json。']
    (ROOT/'FINDINGS.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')


def plot(rows):
    from RPG_1013 import plotting_backend
    plt = plotting_backend()
    plt.rcParams['font.family'] = 'Meiryo'
    fig, axes = plt.subplots(3, 2, figsize=(18, 15))
    colors = ['#477bb5', '#d59b32', '#328866', '#9a63b0', '#ca6355']
    for i, kind in enumerate(KINDS):
        for j, party in enumerate([3, 4]):
            ax = axes[i, j]
            subset = [r for r in rows if r['kind'] == kind and r['party'] == party]
            for k, (key, color) in enumerate(zip(MODELS, colors)):
                values = [r['metrics'][key]['mean'] if r['metrics'] else np.nan for r in subset]
                lo = [max(0., v-r['metrics'][key]['ci95'][0]) if r['metrics'] else 0.
                      for r, v in zip(subset, values)]
                hi = [max(0., r['metrics'][key]['ci95'][1]-v) if r['metrics'] else 0.
                      for r, v in zip(subset, values)]
                ax.bar(np.arange(6)+(k-2)*.14, values, width=.14, color=color, label=LABELS[key],
                       yerr=np.array([lo, hi]), capsize=2, error_kw={'linewidth': .7})
            ax.set_xticks(np.arange(6), [f'敵{r["enemies"]}\n{r["policy"]}'+ ('\n打ち切り' if not r['metrics'] else '\n勝率一定' if r['saturated'] else '') for r in subset])
            ax.set_title(f'{kind}・味方{party}人')
            ax.set_ylabel('Brier（小さいほど良い）')
            ax.grid(axis='y', alpha=.2)
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc='upper center', ncol=5, bbox_to_anchor=(.5, .96))
    fig.suptitle('従来3指標とHP残量・MP回復を考慮した候補の比較', fontsize=20, y=.99)
    fig.text(.04, .015, '各条件400元戦闘・未使用120戦闘で評価／各状態64継続。誤差棒：戦闘単位1000回再抽出の95%区間（変換式固定）。\n打ち切り条件は表示なし。勝率一定では識別性能を判断できない。HP差＋残量は2入力。他は単一入力。条件間のBrier絶対値を直接順位づけしない。', fontsize=10)
    fig.tight_layout(rect=[0, .055, 1, .93])
    fig.savefig(ROOT/'comparison.png', dpi=160)
    plt.close(fig)


if __name__ == '__main__':
    main()
