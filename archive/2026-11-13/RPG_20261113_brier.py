"""Brier-only graph exports from saved evaluation states, with frozen calibration."""

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path

import json
from pathlib import Path
import numpy as np
from RPG_20261113_evaluation import read, SOURCES, KEYS, NAMES, COLORS, brier, array
from RPG_1013 import plotting_backend

OUT=(PROJECT_ROOT / 'out/2026-11-13/RPG_20261113_brier')
SUMMARY=(PROJECT_ROOT / 'out/2026-11-13/RPG_20261113_evaluation/results.json')

def conditions(src, i):
    states={}
    for line in (output_path(src)/'sampled_states.jsonl').read_text(encoding='utf-8').splitlines():
        s=json.loads(line)
        if i==2:
            actors=[a for k,a in s['actors'].items() if k!='boss']
            hp=[a['hp'] for a in actors]; maximum=[a['max_hp'] for a in actors]
            mage,priest=s['actors']['mage'],s['actors']['priest']
            magic=mage['hp']>0 and mage['mp']<10
            heal=priest['hp']>0 and priest['mp']<8
        else:
            hp=s['hp']; maximum=([300,140,220] if i==0 else [300,190,220])
            magic=i==1 and hp[1]>0 and s['mp'][1]<10
            heal=i==1 and hp[2]>0 and s['mp'][2]<8
        states[s['state_id']]={'全状態':True,'味方に戦闘不能者':any(h==0 for h in hp),
            '生存者に低HP':any(0<h/m<.55 for h,m in zip(hp,maximum)),
            '魔法使いのMP不足':magic,'僧侶のMP不足':heal}
    return states

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    plt=plotting_backend(); plt.rcParams.update({'font.family':'Meiryo','font.size':13})
    saved=json.loads(SUMMARY.read_text(encoding='utf-8'))
    data=[]; rng=np.random.default_rng(2026111302)
    for i,src in enumerate(SOURCES):
        rows=read(src,'heldout_predictions.csv'); flags=conditions(src,i)
        groups=['全状態','味方に戦闘不能者','生存者に低HP']+([] if i==0 else ['魔法使いのMP不足','僧侶のMP不足'])
        rec=[]
        for group in groups:
            sub=[r for r in rows if flags[int(r['state_id'])][group]]
            if not sub:
                rec.append({'group':group,'n':0,'battles':0,'values':[None]*3,'ci':[None]*3}); continue
            q=array(sub,'win_rate'); bids=array(sub,'battle_id'); ids=np.unique(bids)
            vals=[]; cis=[]
            weights=rng.integers(0,len(ids),(1000,len(ids)))
            for key in KEYS:
                losses=brier(array(sub,'predicted_win_'+key),q)
                sums=np.array([losses[bids==bid].sum() for bid in ids]); counts=np.array([(bids==bid).sum() for bid in ids])
                boots=sums[weights].sum(axis=1)/counts[weights].sum(axis=1)
                vals.append(float(losses.mean())); cis.append(np.quantile(boots,[.025,.975]).tolist())
            rec.append({'group':group,'n':len(sub),'battles':len(ids),'mean_win_rate':float(q.mean()),'values':vals,'ci':cis})
        assert np.allclose(rec[0]['values'],saved['settings'][i]['brier'])
        data.append(rec)
    payload={'groups':data,'transfer':saved['transfer_brier_train_by_test'],'sources':SOURCES,
             'rules':{'low_hp':'any living hero HP/maxHP < 0.55','magic_mp':'living mage MP<10','heal_mp':'living priest MP<8',
                      'calibration':'fixed model trained on source training battles; no subgroup refit','draw':'non-win',
                      'uncertainty':'1000 source-battle cluster bootstrap, calibration fixed; overlapping groups'}}
    (OUT/'results.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    def finish(fig,name):
        fig.savefig(OUT/name,dpi=130,facecolor='white')
        from PIL import Image
        with Image.open(OUT/name) as im: im.convert('RGB').quantize(colors=96).save(OUT/name,optimize=True)
        plt.close(fig)
    # Bitmap graphs, with text explanations kept editable in slides.
    fig,ax=plt.subplots(figsize=(12.6,4.5)); fig.subplots_adjust(left=.08,right=.98,top=.80,bottom=.19)
    x=np.arange(3); w=.23
    for k in range(3):
        v=np.array([r['brier'][k] for r in saved['settings']]); ci=np.array([r['brier_ci'][k] for r in saved['settings']])
        bars=ax.bar(x+(k-1)*w,v,w,color=COLORS[k],label=NAMES[k],yerr=[v-ci[:,0],ci[:,1]-v],capsize=3)
        ax.bar_label(bars,fmt='%.3f',padding=8,fontsize=12)
    ax.set_xticks(x,['① 通常攻撃のみ','② MP・魔法・回復','③ 素早さ・補助・蘇生']); ax.set_ylim(0,.235)
    ax.set_ylabel('Brier誤差（小さいほどよい）'); ax.legend(loc='upper center',bbox_to_anchor=(.5,1.3),ncol=3,frameon=False)
    ax.spines[['top','right']].set_visible(False)
    finish(fig,'01_settings.png')
    fig,axes=plt.subplots(1,3,figsize=(15,5.4)); fig.subplots_adjust(left=.13,right=.99,top=.80,bottom=.16,wspace=.77)
    for i,ax in enumerate(axes):
        records=data[i]; y=np.arange(len(records)); height=.22
        for k in range(3):
            vals=np.array([r['values'][k] for r in records],dtype=float)
            bars=ax.barh(y+(k-1)*height,vals,height,color=COLORS[k],label=NAMES[k])
            ax.bar_label(bars,fmt='%.3f',padding=3,fontsize=10)
        labels=[r['group']+'\n'+f'n={r["n"]}' for r in records]
        ax.set_yticks(y,labels,fontsize=10); ax.invert_yaxis(); ax.set_xlim(0,.55)
        ax.set_xlabel('Brier誤差'); ax.set_title(['① 通常攻撃のみ','② MP・魔法・回復','③ 素早さ・補助・蘇生'][i],fontsize=14,pad=12)
        ax.spines[['top','right']].set_visible(False)
    handles,labels=axes[0].get_legend_handles_labels(); fig.legend(handles,labels,loc='upper center',ncol=3,frameon=False)
    finish(fig,'02_situations.png')
    for i,records in enumerate(data):
        fig,ax=plt.subplots(figsize=(12.6,4.5)); fig.subplots_adjust(left=.23,right=.97,top=.84,bottom=.15)
        y=np.arange(len(records)); height=.23
        for k in range(3):
            vals=np.array([r['values'][k] for r in records]); ci=np.array([r['ci'][k] for r in records])
            bars=ax.barh(y+(k-1)*height,vals,height,color=COLORS[k],label=NAMES[k],xerr=[vals-ci[:,0],ci[:,1]-vals],capsize=2)
            for j,v in enumerate(vals):
                ax.text(ci[j,1]+.006,y[j]+(k-1)*height,f'{v:.3f}',va='center',fontsize=10)
        ax.set_yticks(y,[r['group']+f'（n={r["n"]}）'+(' ※参考' if r['n']<20 or r['battles']<20 else '') for r in records],fontsize=12)
        ax.invert_yaxis(); ax.set_xlim(0,.28 if i<2 else .76); ax.set_xlabel('Brier誤差（小さいほどよい）')
        ax.spines[['top','right']].set_visible(False)
        ax.legend(loc='upper center',bbox_to_anchor=(.5,1.26),ncol=3,frameon=False)
        finish(fig,f'02_situation_{i+1}.png')
    transfer=np.array(saved['transfer_brier_train_by_test'])
    fig,axes=plt.subplots(1,3,figsize=(12.6,4.7)); fig.subplots_adjust(left=.09,right=.96,top=.84,bottom=.19,wspace=.4)
    for k,ax in enumerate(axes):
        ax.imshow(transfer[k],vmin=0,vmax=.75,cmap='Blues')
        for s in range(3):
            for d in range(3):
                val=transfer[k,s,d]; ax.text(d,s,f'{val:.3f}',ha='center',va='center',fontsize=15,color='white' if val>.4 else '#182637')
        ax.set_xticks(range(3),['①','②','③']); ax.set_yticks(range(3),['①','②','③'])
        ax.set_title(NAMES[k],fontsize=16,pad=12); ax.set_xlabel('評価したRPG'); ax.set_ylabel('学習したRPG')
    fig.text(.5,.97,'Brier誤差：小さいほどよい（対角線は同じ設定内での評価）',ha='center',va='top',fontsize=14)
    finish(fig,'03_transfer.png')
    print(json.dumps(data,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
