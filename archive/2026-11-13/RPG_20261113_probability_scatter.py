"""Predicted vs empirical win-probability scatter plots using held-out all-turn data."""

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
from RPG_20261113_evaluation import KEYS, NAMES, COLORS, LABELS

ROOT=(PROJECT_ROOT / 'out/2026-11-13/RPG_20261113_allturns')
OUT=ROOT/'probability_scatter'
PHASES=['序盤','中盤','終盤']

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    datasets=[]; exported=[]
    for i,kind in enumerate(['simple','intermediate','complex']):
        with (ROOT/kind/'source_battles.csv').open(encoding='utf-8-sig') as f:
            sources={int(r['battle_id']):r for r in csv.DictReader(f)}
        with (ROOT/kind/'heldout_predictions.csv').open(encoding='utf-8-sig') as f:
            rows=list(csv.DictReader(f))
        for r in rows:
            bid=int(float(r['battle_id'])); elapsed=int(float(r['elapsed_turns'])); total=int(sources[bid]['turns'])
            assert r['split']=='test' and sources[bid]['split']=='test'
            assert 0<elapsed<total
            # Integer arithmetic avoids floating-point ambiguity at exact thirds.
            phase=0 if elapsed*3<=total else 1 if elapsed*3<=total*2 else 2
            r.update({'phase':PHASES[phase],'source_total_turns':total,'progress':elapsed/total})
            q=float(r['win_rate']); assert 0<=q<=1 and abs(q*64-round(q*64))<1e-8
            record={'setting':i+1,'battle_id':bid,'state_id':int(float(r['state_id'])),
                    'elapsed_turns':elapsed,'source_total_turns':total,'phase':PHASES[phase],
                    'empirical_win_rate':q,'repeats':64}
            for key in KEYS:
                p=float(r['predicted_win_'+key]);assert 0<=p<=1
                record['predicted_win_'+key]=p
            exported.append(record)
        assert len({r['battle_id'] for r in rows})==120
        datasets.append(rows)
    with (OUT/'scatter_points.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(exported[0]));writer.writeheader();writer.writerows(exported)
    plt=plotting_backend();plt.rcParams.update({'font.family':'Meiryo','font.size':12,'axes.unicode_minus':False})
    stats={}
    for phase,filename in [(None,'00_all.png'),('序盤','01_early.png'),('中盤','02_middle.png'),('終盤','03_late.png')]:
        fig,axes=plt.subplots(3,3,figsize=(13.5,12.5),sharex=True,sharey=True)
        fig.subplots_adjust(left=.10,right=.98,top=.86,bottom=.075,wspace=.21,hspace=.34)
        title='予測勝率と実測勝率：'+('全ターン' if phase is None else phase)
        fig.suptitle(title,fontsize=24,weight='bold',y=.975)
        fig.text(.5,.929,'各点＝保存した1ターンの状態　　破線＝予測と実測が一致',ha='center',fontsize=13)
        fig.text(.5,.898,'実測：同じ状態から乱数を変えて64回実行した勝率／予測：未使用120戦闘での予測',ha='center',fontsize=11)
        phase_stats=[]
        for i,rows in enumerate(datasets):
            subset=[r for r in rows if phase is None or r['phase']==phase]
            q=np.array([float(r['win_rate']) for r in subset]); stats_row={'setting':i+1,'states':len(subset),'battles':len({r['battle_id'] for r in subset}),'metrics':{}}
            for j,key in enumerate(KEYS):
                ax=axes[i,j];p=np.array([float(r['predicted_win_'+key]) for r in subset])
                ax.scatter(p,q,s=13,alpha=.24,color=COLORS[j],edgecolors='none',rasterized=True)
                ax.plot([0,1],[0,1],ls='--',lw=1.3,color='#555555',zorder=0)
                ax.set_xlim(-.025,1.025);ax.set_ylim(-.025,1.025);ax.set_aspect('equal',adjustable='box')
                ax.set_xticks([0,.25,.5,.75,1],['0%','25%','50%','75%','100%'])
                ax.set_yticks([0,.25,.5,.75,1],['0%','25%','50%','75%','100%'])
                ax.grid(alpha=.13);ax.spines[['top','right']].set_visible(False)
                ax.text(.97,.04,f'n={len(subset):,}',ha='right',transform=ax.transAxes,fontsize=11)
                if i==0:ax.set_title(NAMES[j],fontsize=18,pad=13,weight='bold')
                if j==0:ax.set_ylabel(LABELS[i]+'\n実測勝率',fontsize=12,labelpad=12)
                if i==2:ax.set_xlabel('予測勝率',fontsize=13,labelpad=8)
                stats_row['metrics'][key]={'winrate_mse':float(np.mean((p-q)**2)),
                    'brier':float(np.mean((p-q)**2+q*(1-q))),
                    'mean_prediction':float(p.mean()),'mean_empirical_win_rate':float(q.mean())}
            phase_stats.append(stats_row)
        stats[phase or '全ターン']=phase_stats
        fig.savefig(OUT/filename,dpi=150,facecolor='white');plt.close(fig)
    (OUT/'results.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf-8')
    report=['# 予測勝率と実測勝率の散布図','',
        '- 3設定それぞれの、変換式作成に使っていない120戦闘の全保存ターンを使用。既存のロジスティック回帰の予測値をそのまま使用し、段階別に再学習していない。',
        '- 横軸：指標から予測した勝率。縦軸：同じ状態から乱数を変えて64回実行した勝利割合。相打ちは非勝利。各点は1ターン終了時の状態。',
        '- 行：RPG①通常攻撃のみ、②MP・魔法・回復、③素早さ・補助・蘇生。列：HP比率差、LTD2、撃破時間差。',
        '- 破線は予測勝率と実測勝率の一致線。上側は勝率の過小予測、下側は過大予測。点は重なりがある。縦軸の実測も64回による推定値であり、真の勝率ではない。',
        '- 段階は元戦闘の決着ターンTに対する保存ターンtの割合で分類：序盤0<t/T<=1/3、中盤1/3<t/T<=2/3、終盤2/3<t/T<1。開始前と決着後は含めない。',
        '- これは元戦闘の最終的な長さを使った事後分類。戦闘中にオンラインで判定できる段階ではなく、再開した64回の各戦闘の長さでも分類していない。予測モデルに決着ターン情報は与えていない。',
        '- 序盤・中盤・終盤の点数は等しくない。各戦闘のターン数が異なり、同じ戦闘内の点は独立でない。',
        '- 散布図の距離は予測勝率と実測勝率の差。既存のBrierは各回の勝利/非勝利との二乗誤差であり、散布図の距離の二乗平均そのものではない。同じ評価点集合では両者の差は指標によらないため順位は一致。',
        '', '|段階|RPG①|RPG②|RPG③|','|---|---:|---:|---:|']
    for phase,rows in stats.items():report.append('|'+phase+'|'+'|'.join(str(r['states']) for r in rows)+'|')
    report+=['','画像：00_all.png、01_early.png、02_middle.png、03_late.png。文字はメイリオ。全点データはscatter_points.csv。']
    (OUT/'README.md').write_text('\n'.join(report)+'\n',encoding='utf-8')
    print(json.dumps({phase:[r['states'] for r in rows] for phase,rows in stats.items()},ensure_ascii=False))

if __name__=='__main__':main()
