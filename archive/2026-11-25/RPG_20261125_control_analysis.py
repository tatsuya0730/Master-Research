"""Audit, paired comparisons, plots and Japanese report for enemy-action control."""

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import csv
import gzip
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import numpy as np
from RPG_20261125_control import ROOT, KINDS, ARMS, MODES, METRICS, GOALS, target, ControlBattle, config_for, seed, saved, MAX_TURNS

ENV = {'simple':'単純', 'intermediate':'中間', 'complex':'複雑'}
ARM = {'base':'敵1・基本', 'enemy2':'敵2・基本', 'enemy3':'敵3・基本',
       'actions2':'敵1・中程度', 'actions3':'敵1・豊富'}
MODE = {'hp':'HP比率差','ltd2':'LTD2','time':'撃破時間差','rule':'通常AI','random':'ランダムAI'}
GOAL = {'level':'拮抗維持','comeback':'劣勢から逆転'}


def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def write(path, rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader();w.writerows(rows)


def mean_ci(x, rng):
    x=np.array(x,dtype=float)
    bs=x[rng.integers(0,len(x),(2000,len(x)))].mean(axis=1)
    return {'mean':float(x.mean()), 'ci95':np.quantile(bs,[.025,.975]).tolist(), 'n':len(x)}


def replay(job):
    kind,arm,n,tier,mode,goal=job
    cond=ROOT/f'{kind}_{arm}';dest=cond/f'{mode}_{goal}'
    info=json.loads((dest/'summary.json').read_text())
    models=json.loads((cond/'models.json').read_text())['models']
    battles=read(dest/'battles.csv');points=read(dest/'checkpoints.csv')
    pointmap={(int(p['battle_id']),int(p['turn'])):p for p in points}
    records=[]
    for bid in range(40):
        b=ControlBattle(config_for(kind,n,tier),seed('main',kind,bid),mode,models,goal,info['horizon'],4)
        captured=set()
        while not b.outcome() and b.turn<MAX_TURNS:
            if b.turn in info['checkpoints']:
                p=pointmap[bid,b.turn]
                assert p['terminal']=='0'
                for m in METRICS:
                    assert abs(b.probability(m,models)-float(p['predicted_'+m]))<1e-12
                records.append({'battle_id':bid,'turn':b.turn,'state':saved(b)})
                captured.add(b.turn)
            b.step()
        assert (b.outcome() or 'truncated')==battles[bid]['outcome'] and b.turn==int(battles[bid]['turns'])
        for t in info['checkpoints']:
            if t not in captured:
                assert pointmap[bid,t]['terminal']=='1'
                records.append({'battle_id':bid,'turn':t,'absorbing_outcome':b.outcome() or 'truncated'})
    with gzip.open(dest/'audited_states.jsonl.gz','wt',encoding='utf-8') as f:
        for row in records:
            f.write(json.dumps(row,ensure_ascii=False)+'\n')
    return len(records)


def replay_all():
    jobs=[(k,a,n,t,m,g) for k in KINDS for a,n,t in ARMS for m in MODES for g in GOALS]
    total=0
    with ProcessPoolExecutor(max_workers=4) as pool:
        for future in as_completed([pool.submit(replay,j) for j in jobs]):
            total+=future.result()
    print('REPLAY verified and saved checkpoint states:',total,flush=True)
    return total


def analyze():
    rng=np.random.default_rng(2026112519)
    groups={};summaries=[];auditpoints=[];models={}
    for kind in KINDS:
        for arm,n,tier in ARMS:
            cond=ROOT/f'{kind}_{arm}'
            models[kind,arm]=json.loads((cond/'models.json').read_text())
            assert models[kind,arm]['source_battles']==400
            for mode in MODES:
                for goal in GOALS:
                    dest=cond/f'{mode}_{goal}'
                    info=json.loads((dest/'summary.json').read_text())
                    battles=read(dest/'battles.csv');points=read(dest/'checkpoints.csv')
                    assert len(battles)==400 and len(points)==200
                    assert [int(r['battle_id']) for r in battles]==list(range(400))
                    bybattle={i:[] for i in range(40)}
                    for p in points:
                        bid=int(p['battle_id']);bybattle[bid].append(p)
                        q=float(p['q']);reps=int(p['rollouts'])
                        assert 0<=q<=1 and reps in (0,64)
                        assert abs(q*64-round(q*64))<1e-9
                        assert float(p['target'])==target(goal,int(p['turn']),info['horizon'])
                        if p['terminal']=='1':assert q in (0,1)
                        auditpoints.append({'kind':kind,'arm':arm,'mode':mode,'goal':goal,**p})
                    for i in range(40):
                        ps=bybattle[i]
                        recompute=np.mean([(float(p['q'])-float(p['target']))**2 for p in ps])
                        assert abs(recompute-float(battles[i]['external_mse']))<1e-12
                    assert sum(r['outcome']=='truncated' for r in battles)==info['truncated']
                    assert sum(int(p['truncated_rollouts']) for p in points)==info['truncated_rollouts']
                    ci=mean_ci([r['external_mse'] for r in battles[:40]],rng)
                    summary={k:info[k] for k in ['kind','arm','enemies','tier','mode','goal','n','audit_n','horizon','win_rate','mean_turns','early_end_rate','truncated','external_mse','corrected_mse','comeback_success','total_rollouts','truncated_rollouts']}
                    summary.update(mse_ci_low=ci['ci95'][0],mse_ci_high=ci['ci95'][1],
                                   degenerate=int(any(m['degenerate'] for m in models[kind,arm]['models'].values())),
                                   source_win_rate=models[kind,arm]['source_win_rate'])
                    summaries.append(summary)
                    groups[kind,arm,mode,goal]=(info,battles,points)
    comparisons=[]
    for kind in KINDS:
        for arm,_,_ in ARMS:
            for goal in GOALS:
                for mode in METRICS:
                    a=groups[kind,arm,mode,goal][1]
                    for baseline in ['rule','random']:
                        b=groups[kind,arm,baseline,goal][1]
                        delta=[float(x['external_mse'])-float(y['external_mse']) for x,y in zip(a[:40],b[:40])]
                        ci=mean_ci(delta,rng)
                        comparisons.append({'kind':kind,'arm':arm,'goal':goal,'mode':mode,'baseline':baseline,
                                            'delta_mse':ci['mean'],'ci_low':ci['ci95'][0],'ci_high':ci['ci95'][1],
                                            'n':40,'degenerate':int(models[kind,arm]['models'][mode]['degenerate'])})
    # One-factor arm contrasts. Negative delta = lower error after adding enemies/actions.
    contrasts=[]
    for kind in KINDS:
        for arm,_,_ in ARMS[1:]:
            for goal in GOALS:
                for mode in MODES:
                    a=groups[kind,arm,mode,goal][1]
                    b=groups[kind,'base',mode,goal][1]
                    ci=mean_ci([float(x['external_mse'])-float(y['external_mse']) for x,y in zip(a[:40],b[:40])],rng)
                    # Change in advantage over random baseline controls some native difficulty shift.
                    ra=groups[kind,arm,'random',goal][1]
                    rb=groups[kind,'base','random',goal][1]
                    relative=mean_ci([(float(x['external_mse'])-float(rx['external_mse']))-(float(y['external_mse'])-float(ry['external_mse']))
                                      for x,rx,y,ry in zip(a[:40],ra[:40],b[:40],rb[:40])],rng)
                    contrasts.append({'kind':kind,'arm':arm,'goal':goal,'mode':mode,'delta_mse':ci['mean'],
                                      'ci_low':ci['ci95'][0],'ci_high':ci['ci95'][1],
                                      'delta_relative_to_random':relative['mean'],'relative_ci_low':relative['ci95'][0],
                                      'relative_ci_high':relative['ci95'][1]})
    write(ROOT/'summary.csv',summaries);write(ROOT/'paired_comparisons.csv',comparisons)
    write(ROOT/'factor_contrasts.csv',contrasts);write(ROOT/'all_checkpoints.csv',auditpoints)
    # Descriptive equal-condition averages. No claim of a universal winner.
    overview={}
    for goal in GOALS:
        overview[goal]={}
        for mode in MODES:
            selected=[r for r in summaries if r['goal']==goal and r['mode']==mode and not r['degenerate']]
            overview[goal][mode]={'conditions':len(selected),
                                 'mean_external_mse':float(np.mean([r['external_mse'] for r in selected])),
                                 'mean_comeback_success':float(np.mean([r['comeback_success'] for r in selected]))}
    (ROOT/'overview.json').write_text(json.dumps(overview,ensure_ascii=False,indent=2),encoding='utf-8')
    # Same fixed baseline policy gives identical actual battle outcomes for both goals.
    for kind in KINDS:
        for arm,_,_ in ARMS:
            for mode in ['rule','random']:
                x=groups[kind,arm,mode,'level'][1];y=groups[kind,arm,mode,'comeback'][1]
                assert all(a['outcome']==b['outcome'] and a['turns']==b['turns'] for a,b in zip(x,y))
                px=groups[kind,arm,mode,'level'][2];py=groups[kind,arm,mode,'comeback'][2]
                assert all(a['q']==b['q'] for a,b in zip(px,py)), 'Reference seeds differ between fixed-policy goals'
            # All modes start with identical states and common evaluation seeds.
            initial=[[p['q'] for p in groups[kind,arm,m,g][2] if p['turn']=='0'] for m in MODES for g in GOALS]
            assert all(x==initial[0] for x in initial)
    audit={'groups':len(summaries),'main_battles':sum(r['n'] for r in summaries),
           'unique_baseline_battles_note':'baseline same seed repeated for two goal scores; not independent extra samples',
           'calibration_battles':6000,'audit_battles':sum(r['audit_n'] for r in summaries),
           'checkpoints_saved_and_replayed':sum(len(read(ROOT/f'{k}_{a}'/f'{m}_{g}'/'checkpoints.csv')) for k in KINDS for a,_,_ in ARMS for m in MODES for g in GOALS),
           'rollouts':sum(r['total_rollouts'] for r in summaries),
           'main_truncations':sum(r['truncated'] for r in summaries),
           'rollout_truncations':sum(r['truncated_rollouts'] for r in summaries),
           'degenerate_conditions':[f'{k}_{a}' for (k,a),v in models.items() if any(m['degenerate'] for m in v['models'].values())],
           'verified':'150 groups; 400 ordered battle IDs each; 40x5 checkpoint records; MSE recomputed; target/terminal/binomial-grid checked; baseline replay matches between goals',
           'source_sha256':{f:hashlib.sha256(source_path(f).read_bytes()).hexdigest() for f in ['RPG_20261125_control.py','RPG_20261125_control_analysis.py','RPG_1013.py','RPG_20261110.py','RPG_20261124.py','RPG_20261124_analysis.py']}}
    (ROOT/'audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
    return groups,summaries,comparisons,contrasts,models,audit


def plots(groups):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams['font.family']='Meiryo'
    plt.rcParams['axes.unicode_minus']=False
    colors={'hp':'#0072B2','ltd2':'#D55E00','time':'#009E73','rule':'#777777','random':'#AA79A8'}
    for goal in GOALS:
        fig,axes=plt.subplots(3,5,figsize=(20,10),sharey=True)
        for i,k in enumerate(KINDS):
            for j,(arm,_,_) in enumerate(ARMS):
                ax=axes[i,j]
                for mode in MODES:
                    info,_,points=groups[k,arm,mode,goal]
                    ts=info['checkpoints']
                    qs=[np.mean([float(p['q']) for p in points if int(p['turn'])==t]) for t in ts]
                    ax.plot(np.array(ts)/info['horizon'],qs,label=MODE[mode],color=colors[mode],marker='o',ms=3,lw=1.3)
                xs=np.linspace(0,1,101)
                ax.plot(xs,[target(goal,x,1) for x in xs],color='black',ls='--',label='目標',lw=2)
                ax.set_title(ENV[k]+'／'+ARM[arm],fontsize=11);ax.set_ylim(-.03,1.03);ax.grid(alpha=.2)
                if j==0:ax.set_ylabel('共通AIで継続した推定勝率')
                if i==2:ax.set_xlabel('経過ターン／固定目標ターン数')
        handles,labels=axes[0,0].get_legend_handles_labels()
        fig.legend(handles,labels,loc='lower center',ncol=6,bbox_to_anchor=(.5,.01))
        fig.suptitle(GOAL[goal]+'：敵行動制御後の戦況（各群40戦、各非終端状態64継続）',fontsize=17)
        fig.tight_layout(rect=(0,.05,1,.96))
        fig.savefig(ROOT/f'curves_{goal}.png',dpi=150);plt.close(fig)
    # Scatter only nonterminal checkpoints: terminal points would inflate apparent fit.
    fig,axes=plt.subplots(3,3,figsize=(13,12),sharex=True,sharey=True)
    for i,k in enumerate(KINDS):
        for j,m in enumerate(METRICS):
            ax=axes[i,j]
            for arm,_,_ in ARMS:
                ps=[p for mode in MODES for goal in GOALS for p in groups[k,arm,mode,goal][2] if p['terminal']=='0']
                ax.scatter([float(p[f'predicted_{m}']) for p in ps],[float(p['q']) for p in ps],s=4,alpha=.12,label=ARM[arm])
            ax.plot([0,1],[0,1],'k--',lw=1)
            ax.set_title(ENV[k]+'／'+MODE[m]);ax.grid(alpha=.2)
            if j==0:ax.set_ylabel('64回継続による推定勝率')
            if i==2:ax.set_xlabel('指標からの勝率予測値')
    handles,labels=axes[0,0].get_legend_handles_labels()
    fig.legend(handles,labels,loc='lower center',ncol=5)
    fig.suptitle('制御後の状態：予測勝率と継続実験の勝率（非終端のみ）\n両目標・全方針を含む記述図。同一初期状態の重複あり',fontsize=14)
    fig.tight_layout(rect=(0,.04,1,.94));fig.savefig(ROOT/'prediction_scatter.png',dpi=150);plt.close(fig)


def report(groups,summaries,comparisons,contrasts,models,audit):
    lines=['# 敵の行動選択だけによる戦闘展開制御：15条件の実験','',
           '## 実験の位置づけ','',
           '3つのRPG設定それぞれで、敵1体・基本行動を基準に、人数だけを2/3体に変える比較と、行動候補だけを中程度/豊富へ増やす比較を実施した。15条件の主効果比較であり、人数×行動候補の交互作用は評価しない。HP・MP・能力値の外部変更は行わず、合法な敵行動のみを選択する。',
           '', '## 再現用ファイル','',
           '- protocol.json：実行前に固定した設定と全キャラクターの能力値。',
           '- 各条件/models.json、calibration_states.csv、calibration_battles.csv：勝率変換と学習/検証データ。',
           '- 各条件/方針_目標/battles.csv、checkpoints.csv、predicted_trajectories.csv：全戦闘結果、共通基準勝率、予測推移。',
           '- 各条件/方針_目標/audited_states.jsonl.gz：各40戦をシードから再現し、記録値と一致確認した評価時点の完全な状態。',
           '- summary.csv、paired_comparisons.csv、factor_contrasts.csv：全条件の集計・対応差・要因比較。',
           '- curves_level.png、curves_comeback.png、prediction_scatter.png：目標との比較と散布図。',
           '', '## 設定','',
           '|項目|内容|','|---|---|',
           '|味方|3人、既存rule。複雑設定では12%の代替ランダム行動あり|',
           '|環境|単純：同時攻撃／中間：味方→敵の固定順・MP回復あり／複雑：素早さ順・味方の蘇生等あり|',
           '|敵基本|通常攻撃。対象選択可能|',
           '|敵中程度|基本＋防御（次の自分の行動まで被ダメージ半減）＋強攻撃（攻撃1.5倍、MP6）|',
           '|敵豊富|中程度＋敵側単体回復（最大HP8%、MP8）＋自己強化（攻撃1.35倍、使用ターン含む3ターン、MP6）|',
           '|人数比較|元の合計最大HP・基礎攻撃力・MP60を整数分割。敵の1体当たり防御・素早さは元と同じ|',
           '|制御|各敵の手番に合法行動を1手仮実行。4乱数サンプルの平均勝率予測を現在ターン目標へ近づける。HP比率差・LTD2・撃破時間差を比較|',
           '|通常AI|敵側HP50%未満なら回復→自己強化→強攻撃→通常攻撃。攻撃対象は最小現在HP。防御は選ばない|',
           '|ランダムAI|合法な行動種類を一様選択、その後に対象を一様選択|',
           '|勝率変換|各条件でランダムAI400戦。280戦から単変量ロジスティック回帰、120戦で検証。各状態のラベルはその元戦闘の最終勝敗1回。元戦闘ごと等重み|',
           '|固定目標ターン数|基準条件の学習280戦の中央値：単純9、中間31、複雑21|',
           '|目標|拮抗：50%固定／逆転：開始50%→中央25%→目標ターン75%。区間は線形、以後75%|',
           '|本試行|15条件×5方針×2目標×400戦。初期乱数シードを対応付け。行動が変わると乱数消費も分岐する|',
           '|共通評価|事前指定の各群先頭40戦、開始/25%/50%/75%/100%の5時点。非終端状態から64回、追加制御を止め、共通ランダム敵AIで継続|',
           '|主評価|5時点の推定勝率と目標との差の二乗平均。各戦闘を等重み。早期終了後は勝利1・非勝利0で補完し除外しない|',
           '|逆転達成|中央時点で未決着・推定勝率35%以下、かつ実際の制御戦闘で最終勝利。全曲線の達成とは区別|',
           '|CI|固定した学習済みモデルのもとで戦闘単位2000回のブートストラップ。比較は対応差。学習の不確実性は含まず、多重比較補正なし、探索的評価|',
           '|既存との差|敵の行動集合を全環境で統一。従来の複雑敵の全体攻撃/溜めは使用しない。単純では非攻撃効果を先に解決し攻撃ダメージは同時適用。複雑では行動時点で選択|',
           '', '## 事前校正での難易度','',
           '|環境|条件|味方勝率（400戦）|勝率変換の定数化|','|---|---|---:|---|']
    for k in KINDS:
        for a,_,_ in ARMS:
            info=models[k,a];degen=any(m['degenerate'] for m in info['models'].values())
            lines.append(f'|{ENV[k]}|{ARM[a]}|{info["source_win_rate"]:.1%}|{"あり：指標比較に不適" if degen else "なし"}|')
    lines+=['','## 補助評価：勝率予測の校正検証','',
            '学習に使わなかった120元戦闘の各状態と、その元戦闘の最終勝敗から算出したBrier誤差。主実験の曲線追従MSEとは別物。定数化条件のBrier 0は識別能力の証明ではない。',
            '', '|環境|条件|HP比率差|LTD2|撃破時間差|','|---|---|---:|---:|---:|']
    for k in KINDS:
        for a,_,_ in ARMS:
            vals='|'.join(f'{models[k,a]["heldout_binary_brier"][m]:.4f}' for m in METRICS)
            lines.append(f'|{ENV[k]}|{ARM[a]}|{vals}|')
    lines+=['','## 結果：目標曲線への追従誤差','',
            'これは目標曲線への追従MSEであり、予測と実際の勝敗を比べるBrier誤差ではない。',
            '小さいほど目標曲線に近い。各値は40戦×5時点から算出した外部勝率基準のMSE。定数化した4条件は掲載するが指標の優劣判定から除外する。初期状態の誤差も含むため、条件間の絶対値には初期難易度の差も入る。',
            '']
    for goal in GOALS:
        lines += [f'### {GOAL[goal]}','', '|環境|条件|HP比率差|LTD2|撃破時間差|通常AI|ランダムAI|','|---|---|---:|---:|---:|---:|---:|']
        for k in KINDS:
            for a,_,_ in ARMS:
                vals='|'.join(f'{groups[k,a,m,goal][0]["external_mse"]:.4f}' for m in MODES)
                lines.append(f'|{ENV[k]}|{ARM[a]}|{vals}|')
    lines+=['','## 結果：逆転目標での最終勝率と逆転達成率','',
            '最終勝率は各400戦。逆転達成率は共通評価を行った各40戦のみ。括弧内が逆転達成率。',
            '', '|環境|条件|HP比率差|LTD2|撃破時間差|通常AI|ランダムAI|','|---|---|---:|---:|---:|---:|---:|']
    for k in KINDS:
        for a,_,_ in ARMS:
            vals='|'.join(f'{groups[k,a,m,"comeback"][0]["win_rate"]:.1%}（{groups[k,a,m,"comeback"][0]["comeback_success"]:.1%}）' for m in MODES)
            lines.append(f'|{ENV[k]}|{ARM[a]}|{vals}|')
    lines+=['','## 結果：逆転目標での100ターン未決着数','',
            '各400戦。曲線への誤差が小さくても、未決着が多ければ逆転勝利への誘導が成立したとはいえない。',
            '', '|環境|条件|HP比率差|LTD2|撃破時間差|通常AI|ランダムAI|','|---|---|---:|---:|---:|---:|---:|']
    for k in KINDS:
        for a,_,_ in ARMS:
            vals='|'.join(str(groups[k,a,m,'comeback'][0]['truncated']) for m in MODES)
            lines.append(f'|{ENV[k]}|{ARM[a]}|{vals}|')
    lines+=['','## 人数・行動追加の対応比較','',
            '基準（敵1体・基本）に対するMSE差。負なら追加後の誤差が小さい。ただし難易度や共通評価方針も変わるため、人数/候補数そのものの純粋な制御能力とは断定しない。ランダムAIからの改善幅の変化とCIはfactor_contrasts.csvに併記。',
            '', '|環境|追加条件|HP比率差 ΔMSE|LTD2 ΔMSE|撃破時間差 ΔMSE|','|---|---|---:|---:|---:|']
    for k in KINDS:
        for a,_,_ in ARMS[1:]:
            cs=[next(r for r in contrasts if r['kind']==k and r['arm']==a and r['mode']==m and r['goal']=='comeback') for m in METRICS]
            vals='|'.join(f'{r["delta_mse"]:+.4f}' for r in cs)
            lines.append(f'|{ENV[k]}|{ARM[a]}|{vals}|')
    lines+=['','## 重要な限界','',
            '- 敵人数追加で元の合計HP・攻撃力は維持したが、集中的に1体を倒すと敵攻撃力が段階的に失われる。中間/複雑の敵2・3体は校正400戦すべて味方勝利で、勝率変換が定数1となった。高精度や制御成功を意味しない。',
            '- 行動集合を増やすとランダムAIも変わるため、共通評価勝率の意味は条件内で共通であり、条件間では完全に同一ではない。指標比較は条件内を優先する。',
            '- 1手先だけの制御は、防御・強化・敵撃破による将来効果を十分評価しない。とくにHP指標は即時HP変化のない行動を評価しにくい。',
            '- 目標曲線が敵の合法行動で到達可能かの保証はない。失敗を指標の問題だけには帰せない。',
            '- 目標50%開始は初期勝率に合わせていない。初期状態から目標との差が大きい条件がある。',
            '- 主評価40戦には不確実性がある。64回継続によるqの標本誤差もある。MSEの有限反復による上方バイアスを除いた補助値も保存。補正値は小標本で負になり得る。',
            '- 逆転達成率は中央時点の閾値と最終勝利の組み合わせであり、自然さ・人間の劣勢感・イベント誘導は未検証。',
            '- 校正の教師値は1元戦闘の勝敗であり、以前の各状態64回ラベルとは異なる。将来の固定ランダム敵方針の勝率を学習する。',
            '- 打ち切りは非勝利として集計し、件数を明記。目標時点以降も戦闘は最大100ターンまで続行する。',
            '', '## 件数・監査','', '```json',json.dumps(audit,ensure_ascii=False,indent=2),'```','']
    (ROOT/'REPORT.md').write_text('\n'.join(lines),encoding='utf-8')


if __name__=='__main__':
    replay_all()
    result=analyze()
    plots(result[0])
    report(*result)
    print(json.dumps(result[-1],ensure_ascii=False,indent=2))
