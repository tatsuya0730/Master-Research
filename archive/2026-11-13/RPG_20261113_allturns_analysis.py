"""Held-out Brier analysis, state-weighted primary and equal-battle sensitivity."""

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import csv
import json
from pathlib import Path
import numpy as np
from RPG_20261113_evaluation import read, array, brier, predict, sigmoid, KEYS, LABELS
from RPG_20261113_allturns import ROOT, OLD
from RPG_20261110 import write_csv

def fit(rows,key,equal_battle=False):
    x,y,bid=array(rows,key),array(rows,'win_rate'),array(rows,'battle_id')
    weights=np.ones(len(rows))
    if equal_battle:
        for b in np.unique(bid):weights[bid==b]=1/np.sum(bid==b)
        weights*=len(rows)/weights.sum()
    center=np.average(x,weights=weights); scale=np.sqrt(np.average((x-center)**2,weights=weights)) or 1.
    X=np.column_stack([np.ones(len(x)),(x-center)/scale]); mean=np.average(y,weights=weights)
    beta=np.array([np.log(mean/(1-mean)),0.])
    for _ in range(100):
        p=sigmoid(X@beta); grad=X.T@(weights*(p-y))
        step=np.linalg.solve(X.T@((weights*np.maximum(p*(1-p),1e-8))[:,None]*X)+np.eye(2)*1e-7,grad)
        beta-=step
        if abs(step).max()<1e-9:break
    assert abs(grad).max()<1e-5,'Logistic fit failed convergence'
    assert beta[1]>0,'Score direction changed'
    return float(center),float(scale),beta

def main():
    kinds=list(OLD); datasets=[]; rng=np.random.default_rng(2026111303)
    for kind in kinds:
        rows=read(str((ROOT/kind).relative_to('out')),'state_results.csv')
        assert all(r.get('truncated_count',r.get('truncated',0))==0 for r in rows)
        datasets.append(([r for r in rows if r['split']=='train'],[r for r in rows if r['split']=='test']))
    summaries=[]; transfers=np.zeros((3,3,3)); sensitivity=[]
    for i,(train,test) in enumerate(datasets):
        q=array(test,'win_rate'); bid=array(test,'battle_id'); ids=np.unique(bid)
        boot=rng.integers(0,len(ids),(1000,len(ids)))
        def summary(values):
            sums=np.array([values[bid==b].sum() for b in ids]);counts=np.array([(bid==b).sum() for b in ids])
            boots=sums[boot].sum(axis=1)/counts[boot].sum(axis=1)
            return {'mean':float(values.mean()),'ci':np.quantile(boots,[.025,.975]).tolist(),
                    'equal_battle_mean':float((sums/counts).mean())}
        row={'setting':LABELS[i],'train_states':len(train),'test_states':len(test),'test_battles':len(ids),
             'brier':[],'brier_ci':[],'calibrations':{},'paired_improvements':{}}
        losses={}; eq={}
        for k,key in enumerate(KEYS):
            model=fit(train,key); p=predict(model,test,key); losses[key]=brier(p,q); stat=summary(losses[key])
            row['brier'].append(stat['mean']);row['brier_ci'].append(stat['ci'])
            row['calibrations'][key]={'center':model[0],'scale':model[1],'intercept':float(model[2][0]),'slope':float(model[2][1])}
            for r,prob in zip(test,p):r['predicted_win_'+key]=float(prob)
            # Actual per-trial identity, verify directly on all saved continuation outcomes below.
            for dest,(_,target) in enumerate(datasets):
                transfers[k,i,dest]=brier(predict(model,target,key),array(target,'win_rate')).mean()
            weighted_model=fit(train,key,True); eq[key]=summary(brier(predict(weighted_model,test,key),q))['equal_battle_mean']
        for a,b in [('hp','time'),('ltd2','time'),('hp','ltd2')]:
            row['paired_improvements'][a+'_minus_'+b]=summary(losses[a]-losses[b])
        row['constant_brier']=float(brier(np.full(len(q),array(train,'win_rate').mean()),q).mean())
        row['mean_win_rate']=float(q.mean())
        write_csv(ROOT/kinds[i]/'heldout_predictions.csv',test)
        # Check aggregate Brier formula against raw binary continuation labels.
        pred_by_id={int(r['state_id']):[r['predicted_win_'+key] for key in KEYS] for r in test}
        raw_sum=np.zeros(3);count=0
        with (ROOT/kinds[i]/'rollouts.csv').open(encoding='utf-8-sig') as f:
            for trial in csv.DictReader(f):
                p=pred_by_id.get(int(trial['state_id']))
                if p is not None:
                    y=float(trial['outcome'] in ['win','heroes_win'])
                    raw_sum+=(np.array(p)-y)**2;count+=1
        assert count==64*len(test)
        assert np.allclose(raw_sum/count,row['brier'],atol=1e-10)
        summaries.append(row);sensitivity.append(eq)
    output={'date_jst':'2026-11-13','settings':summaries,'transfer_brier_train_by_test':transfers.tolist(),
            'equal_battle_weighted_fit_and_evaluation':sensitivity,
            'protocol':'Every completed nonterminal turn after start. Same 400 source trajectories/splits. 64 continuations per state. No truncations. Raw binary Brier independently verified. State-weighted primary, equal-battle fitting/evaluation sensitivity. Bootstrap by source battle with fixed fitted model.'}
    (ROOT/'results.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
    import RPG_20261113_brier as graphs
    graphs.SOURCES=[str((ROOT/kind).relative_to('out')) for kind in kinds]
    graphs.OUT=ROOT/'graphs';graphs.SUMMARY=ROOT/'results.json'
    graphs.main()
    details=json.loads((graphs.OUT/'results.json').read_text(encoding='utf-8'))
    report=['# 全ターンによるRPG指標の再実験（2026-11-13）','',
        '3つの設定の元戦闘400件・シード・初期状態・AIルール・学習280/評価120戦闘の分離を維持。初期状態と決着後を除く全ターン終了時を保存し、各状態から乱数を変えて64回、決着まで継続した。以前の4ターン抽出データは上書きしていない。',
        '', '全元戦闘の結果・長さ・分割が旧データと完全一致すること、各戦闘の保存ターンが1から決着ターン−1まで連続していることを検証。打ち切り0。Brier値を生の各回の勝敗から独立再計算し、一致を確認。',
        '', '## 設定別結果','', '|設定|全保存ターン|変換式作成用|評価用|継続実験回数|HP比率差|LTD2|撃破時間差|',
        '|---|---:|---:|---:|---:|---:|---:|---:|']
    for i,r in enumerate(summaries):
        total=r['train_states']+r['test_states']; values='|'.join(f'{v:.6f}' for v in r['brier'])
        report.append(f'|{LABELS[i]}|{total}|{r["train_states"]}|{r["test_states"]}|{total*64:,}|{values}|')
    report+=['','## 集計と解釈','',
        '- 主集計は各保存ターンを等重みとする。長い戦闘ほど多くのターンを含む。元戦闘ごとに等重みで式の作成と評価を両方行った感度分析もresults.jsonに保存。',
        '- 勝率変換は指標ごとの単変量ロジスティック回帰。学習側のみで標準化し、評価側・別設定移行先に再調整せず適用。',
        '- Brierは予測確率と勝利1/非勝利0の平均二乗誤差。①相打ちは非勝利として扱う。各ターン64回なので、ターン単位と反復単位の平均は一致する。',
        '- 誤差棒は元戦闘単位1,000回のブートストラップ95%区間。変換式は固定しており、式作成の不確実性全体を含まない。主集計のCIと指標間の対応ある差のCIを保存。',
        '- 状況別も変換式は固定。同じターンが複数条件に該当する。条件内で指標を比較し、条件間のBrierの大小から状況の因果効果を解釈しない。',
        '- 低HPは生存者のHP/最大HP<0.55、魔法MP不足は生存魔法使いMP<10、回復MP不足は生存僧侶MP<8。',
        '- 全ターンを対象にしても稀な状況が十分なデータ数になるとは限らない。20ターン未満または元戦闘20件未満の群は、少数群を見落とさないための表示上の目安としてグラフで参考値と明記（統計的保証の閾値ではない）。独立した元戦闘数もJSONに保存。',
        '- 元戦闘を増やした実験ではなく、同じ400戦闘内の観測範囲を拡大した再実験。共有状態でも継続乱数は状態IDの変化により以前と異なる場合がある。結果差を抽出方法だけの因果効果とはしない。',
        '- 戦闘方策は固定であり、人間プレイヤー、異なる能力値や全てのRPGへの一般化は未検証。',
        '', '## 状況別の対象数','', '|設定|条件|保存ターン数|元戦闘数|','|---|---|---:|---:|']
    for i,groups in enumerate(details['groups']):
        for g in groups:report.append(f'|{i+1}|{g["group"]}|{g["n"]}|{g["battles"]}|')
    report+=['','## 戦闘ごと等重みで式作成・評価した感度分析','', '|設定|HP比率差|LTD2|撃破時間差|','|---|---:|---:|---:|']
    for i,r in enumerate(sensitivity):report.append('|'+str(i+1)+'|'+'|'.join(f'{r[key]:.6f}' for key in KEYS)+'|')
    (ROOT/'README.md').write_text('\n'.join(report)+'\n',encoding='utf-8')
    print('MAIN SUMMARY',json.dumps(output,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
