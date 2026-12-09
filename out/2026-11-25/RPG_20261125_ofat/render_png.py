from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parent/'plot_deps'))
import csv
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.ticker import PercentFormatter

root=Path(__file__).parent
out=root/'png'
out.mkdir(exist_ok=True)
fm.fontManager.addfont('C:/Windows/Fonts/meiryo.ttc')
font=fm.FontProperties(fname='C:/Windows/Fonts/meiryo.ttc')
plt.rcParams.update({'font.family':font.get_name(),'font.size':10,'axes.linewidth':.6,
 'axes.edgecolor':'#777777','text.color':'#202020','axes.labelcolor':'#333333',
 'xtick.color':'#555555','ytick.color':'#555555','savefig.facecolor':'white'})
groups=[
 ('01_environment','RPG環境の比較',['env_simple','baseline','env_complex'],
  ['① 通常攻撃のみ','② MP・回復あり\n（基本設定）','③ 素早さ・蘇生あり']),
 ('02_enemy_count','敵人数の比較',['baseline','enemy2','enemy3'],
  ['敵1体\nHP 3,600','敵2体\nHP 1,800 × 2','敵3体\nHP 1,200 × 3']),
 ('03_enemy_actions','敵行動の比較',['baseline','actions2','actions3'],
  ['単体攻撃のみ','＋防御・強攻撃','＋回復・自己強化'])]
keys=['hp','ltd2','time']
names=['HP比率差','LTD2','撃破時間差']
colors=['#3976A8','#B18523','#23856B']
for stem,title,tags,rowlabels in groups:
 fig,axs=plt.subplots(3,3,figsize=(13.2,10.6))
 fig.subplots_adjust(left=.205,right=.975,bottom=.095,top=.88,wspace=.16,hspace=.19)
 fig.suptitle(title,x=.205,y=.975,ha='left',fontsize=18,fontweight='bold')
 for row,tag in enumerate(tags):
  with (root/tag/'heldout_predictions.csv').open(encoding='utf-8-sig') as f:
   data=list(csv.DictReader(f))
  q=[float(r['win_rate']) for r in data]
  for col,key in enumerate(keys):
   ax=axs[row,col]
   ax.plot([0,1],[0,1],color='#919191',lw=.8,zorder=1)
   ax.scatter([float(r['predicted_win_'+key]) for r in data],q,s=3.2,
              alpha=.26,color=colors[col],linewidths=0,zorder=2)
   ax.set(xlim=(-.03,1.03),ylim=(-.03,1.03),xticks=[0,.5,1],yticks=[0,.5,1])
   ax.set_aspect('equal',adjustable='box')
   ax.xaxis.set_major_formatter(PercentFormatter(1,decimals=0))
   ax.yaxis.set_major_formatter(PercentFormatter(1,decimals=0))
   ax.tick_params(axis='both',labelsize=9,length=3,width=.6,pad=3)
   ax.spines[['top','right']].set_visible(False)
   ax.grid(True,color='#ECECEC',lw=.6,zorder=0)
   ax.set_axisbelow(True)
   if row==0:
    ax.set_title(names[col],fontsize=14,fontweight='bold',color=colors[col],pad=14)
  box=axs[row,0].get_position()
  fig.text(.055,(box.y0+box.y1)/2,rowlabels[row],ha='left',va='center',
           fontsize=12,fontweight='bold',linespacing=1.7)
  fig.text(.055,(box.y0+box.y1)/2-.061,f'n = {len(data):,}',ha='left',
           va='top',fontsize=9,color='#666666')
 fig.text(.59,.035,'有利度からの予測勝率',ha='center',fontsize=12)
 fig.text(.166,.48,'64回継続による推定勝率',rotation=90,ha='center',va='center',fontsize=12)
 fig.savefig(out/(stem+'.png'),dpi=220)
 plt.close(fig)
 print(out/(stem+'.png'))
