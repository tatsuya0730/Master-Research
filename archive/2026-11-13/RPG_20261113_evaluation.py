"""Reanalyse saved RPG continuations; never changes combat rules."""

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import csv
import json
from pathlib import Path
import numpy as np
from RPG_1013 import plotting_backend

OUT = (PROJECT_ROOT / 'out/2026-11-13/RPG_20261113_evaluation')
SOURCES = ['RPG_20261111', 'RPG_20261111_intermediate_balanced', 'RPG_20261110']
LABELS = ['① 通常攻撃のみ', '② MP・魔法・回復', '③ 素早さ・補助・蘇生']
KEYS = ['hp', 'ltd2', 'time']
NAMES = ['HP比率差', 'LTD2', '撃破時間差']
COLORS = ['#477BB5', '#D59B32', '#328866']

def read(folder, name):
    with (output_path(folder)/name).open(encoding='utf-8-sig') as f:
        return [{k: float(v) if v != '' else float('nan') for k,v in r.items() if k != 'split'} | {'split':r['split']} for r in csv.DictReader(f)]

def array(rows, key):
    return np.array([r[key] for r in rows])

def sigmoid(x):
    return 1/(1+np.exp(-np.clip(x,-35,35)))

def fit(rows, key):
    x,y = array(rows,key),array(rows,'win_rate')
    c,s = x.mean(), x.std() or 1
    X=np.column_stack([np.ones(len(x)),(x-c)/s])
    b=np.array([np.log(y.mean()/(1-y.mean())),0.])
    for _ in range(100):
        p=sigmoid(X@b)
        step=np.linalg.solve(X.T@(np.maximum(p*(1-p),1e-8)[:,None]*X)+np.eye(2)*1e-7,X.T@(p-y))
        b-=step
        if abs(step).max()<1e-9: break
    return c,s,b

def predict(model, rows, key):
    c,s,b=model
    return sigmoid(b[0]+b[1]*(array(rows,key)-c)/s)

def brier(p,q):
    return (p-q)**2+q*(1-q)

def compare(rows, mask_kind, gap=.20):
    q=array(rows,'win_rate'); hp=array(rows,'hp'); bid=array(rows,'battle_id')
    i,j=np.triu_indices(len(rows),1)
    valid=(bid[i]!=bid[j]) & (abs(q[i]-q[j])>=gap)
    if mask_kind=='matched': valid &= abs(hp[i]-hp[j])<=.05
    i,j=i[valid],j[valid]
    if mask_kind=='change':
        pairs=[]
        for b in np.unique(bid):
            ids=sorted(np.flatnonzero(bid==b),key=lambda k:rows[k]['elapsed_turns'])
            pairs.extend((a,z) for a,z in zip(ids[:-1],ids[1:]) if abs(q[a]-q[z])>=gap)
        i=np.array([p[0] for p in pairs],dtype=int); j=np.array([p[1] for p in pairs],dtype=int)
    result=[]
    for key in KEYS:
        x=array(rows,key); d=x[i]-x[j]
        credit=np.where(abs(d)<1e-10,.5,(d*(q[i]-q[j])>0).astype(float))
        result.append(float(credit.mean()) if len(i) else None)
    return {'n':len(i),'values':result}

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    train=[]; test=[]
    for src in SOURCES:
        allrows=read(src,'state_results.csv')
        train.append([r for r in allrows if r['split']=='train'])
        test.append(read(src,'heldout_predictions.csv'))
    results=[]; transfers=np.zeros((3,3,3)); rng=np.random.default_rng(20261113)
    for e,rows in enumerate(test):
        q=array(rows,'win_rate'); bids=array(rows,'battle_id'); unique=np.unique(bids)
        r={'setting':LABELS[e],'test_states':len(rows),'test_battles':len(unique),'mean_win_rate':float(q.mean()),'brier':[],'brier_ci':[]}
        for key in KEYS:
            p=array(rows,'predicted_win_'+key); losses=brier(p,q)
            group=np.array([losses[bids==b].mean() for b in unique])
            boots=group[rng.integers(0,len(group),(1000,len(group)))].mean(axis=1)
            r['brier'].append(float(losses.mean())); r['brier_ci'].append(np.quantile(boots,[.025,.975]).tolist())
        for kind in ['all','matched','change']: r[kind]=compare(rows,kind)
        r['gap_sensitivity']={str(g):compare(rows,'all',g) for g in [.1,.3]}
        base=array(train[e],'win_rate').mean()
        r['constant_brier']=float(brier(np.full(len(q),base),q).mean())
        for k,key in enumerate(KEYS):
            model=fit(train[e],key)
            assert np.max(abs(predict(model,rows,key)-array(rows,'predicted_win_'+key)))<1e-6
            for dest in range(3):
                transfers[k,e,dest]=brier(predict(model,test[dest],key),array(test[dest],'win_rate')).mean()
        results.append(r)
    # Independent complex seed: same evaluation, no model selection using its outcomes.
    reseed=read('RPG_20261111_complex_reseed','heldout_predictions.csv')
    robustness={kind:compare(reseed,kind) for kind in ['all','matched','change']}
    payload={'settings':results,'transfer_brier_train_by_test':transfers.tolist(),'complex_reseed':robustness,
             'protocol':{'gap':.2,'hp_matching_tolerance':.05,'ties_credit':.5,'draws':'non-win','date':'2026-11-13'}}
    (OUT/'results.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    plt=plotting_backend(); plt.rcParams['font.family']='Meiryo'; plt.rcParams['font.size']=11
    fig,axes=plt.subplots(2,3,figsize=(19,11))
    fig.subplots_adjust(top=.86,bottom=.19,left=.055,right=.98,hspace=.52,wspace=.27)
    fig.suptitle('3つのRPGで、戦況を判断する指標を比較',fontsize=24,fontweight='bold',y=.97)
    fig.text(.5,.925,'青：HP比率差　黄：LTD2　緑：撃破時間差 ｜ 学習に未使用の120戦闘・480状態／設定、各状態64回の継続実験',ha='center',fontsize=13)
    fig.text(.5,.89,'① 通常攻撃のみ（同時行動）　② MP・魔法・回復（固定行動順）　③ さらに素早さ・補助・蘇生など（4人）',ha='center',fontsize=12)
    metrics=[('all','有利な状況の見分け率 ↑'),('matched','HPが近い状況の見分け率 ↑'),('change','好転・悪化の検出率 ↑')]
    x=np.arange(3); width=.24
    for ax,(key,title) in zip(axes[0],metrics):
        for k in range(3):
            vals=[r[key]['values'][k]*100 for r in results]
            bars=ax.bar(x+(k-1)*width,vals,width,color=COLORS[k],label=NAMES[k])
            ax.bar_label(bars,fmt='%.1f',fontsize=10,padding=3)
        ax.set_title(title,fontweight='bold'); ax.set_ylim(0,110); ax.set_yticks([0,25,50,75,100]); ax.set_ylabel('一致率（%）')
        ax.set_xticks(x,['①','②','③']); ax.axhline(50,color='gray',ls=':',lw=1)
        ax.text(.5,-.22,'比較組数：'+ ' / '.join(f'{r[key]["n"]:,}' for r in results),transform=ax.transAxes,ha='center',fontsize=10)
    ax=axes[1,0]
    for k in range(3):
        vals=np.array([r['brier'][k] for r in results]); ci=np.array([r['brier_ci'][k] for r in results])
        bars=ax.bar(x+(k-1)*width,vals,width,color=COLORS[k],yerr=np.array([vals-ci[:,0],ci[:,1]-vals]),capsize=3)
        ax.bar_label(bars,fmt='%.3f',padding=7,fontsize=9)
    ax.plot(x,[r['constant_brier'] for r in results],'kx',ms=9,label='一定勝率の予測')
    ax.set_xticks(x,['①','②','③']); ax.set_ylim(0,.25); ax.set_title('勝率予測誤差（Brier）↓',fontweight='bold'); ax.legend(fontsize=9)
    # Cross-setting evaluation uses frozen source calibration (no target refit).
    ax=axes[1,1]
    for k in range(3):
        vals=[np.mean([transfers[k,s,d] for s in range(3) if s!=d]) for d in range(3)]
        bars=ax.bar(x+(k-1)*width,vals,width,color=COLORS[k]); ax.bar_label(bars,fmt='%.3f',fontsize=9,padding=3)
    ax.set_xticks(x,['①へ適用','②へ適用','③へ適用']); ax.set_ylim(0,.8)
    ax.set_title('別設定への適用：Brier誤差 ↓',fontweight='bold')
    ax.text(.5,-.22,'他の2設定で学習した予測の誤差を平均',ha='center',transform=ax.transAxes,fontsize=10)
    ax=axes[1,2]; ax.axis('off')
    lines=['読み取りのポイント','・設定ごとに得意な指標が異なる','・HPが同程度でも、勝ちやすさは異なる','・別設定への適用は、調整なしの厳しい評価','・人にとっての理解しやすさは未評価','','③ 別シードでも確認（見分け率）']
    lines += [f'{name}：{robustness["all"]["values"][k]*100:.1f}%' for k,name in enumerate(NAMES)]
    lines += ['※好転・悪化の検出は別シードで順位変動']
    ax.text(0,1,'\n'.join(lines),va='top',fontsize=11,linespacing=1.6)
    fig.text(.055,.105,'見分け・変化：継続実験の勝率差が20ポイント以上の組を評価。同点は0.5点。HPが近い＝HP比率差の差が0.05以内。',fontsize=11)
    fig.text(.055,.075,'変化は同じ戦闘の隣接する保存時点間（複数ターンの場合あり）。比較組は互いに独立ではない。勝率は固定AI方策に依存。',fontsize=11)
    fig.text(.055,.045,'Brierの誤差棒：元戦闘単位の95%ブートストラップ区間（変換モデル固定）。①の引き分けは非勝利。既存データの追加分析／2026-11-13',fontsize=10)
    fig.savefig(OUT/'RPG_20261113_evaluation.png',dpi=170,facecolor='white'); plt.close(fig)
    print(json.dumps(payload,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
