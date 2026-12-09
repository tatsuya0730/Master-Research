"""既存ログによる60候補の探索的分析。人間の緊迫さは算出しない。"""
from __future__ import annotations

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path


import csv
import json
import math
from pathlib import Path

from RPG_1013 import plotting_backend


NAMES = [
    "味方HP比率", "最低HP比率", "瀕死人数", "HPの偏り", "通常攻撃の耐久余裕",
    "通常攻撃の一撃圏内割合", "全体攻撃で倒れる人数", "大技で倒れる人数", "全滅までの耐久回数",
    "次の一撃後の最小HP余剰", "残り回復回数", "残り蘇生回数", "僧侶の耐久余裕",
    "蘇生手段の有無", "回復需要に対する供給不足", "回復量と想定被ダメージの差",
    "安全状態までの所要ターン", "蘇生直後の再戦闘不能危険", "回復と蘇生の競合",
    "回復資源枯渇までの時間", "生存人数", "戦士の戦闘不能", "魔法使いの戦闘不能",
    "僧侶の戦闘不能", "補助役の戦闘不能", "残り攻撃魔法回数", "現在の最大攻撃力",
    "開始時からの火力低下率", "ボスHPに対する残り攻撃資源", "蘇生による最大火力回復量",
    "大技予告の有無", "大技で防御が必要な人数", "防御しても大技で倒れる人数",
    "大技までに救える人数", "ボス強化による被ダメージ増加", "軽減失効による一撃圏内人数増加",
    "回復が間に合わない人数", "補助が間に合わない人数", "先行攻撃でボス撃破が可能",
    "大技までの味方手番数", "推定勝率", "勝敗の不確実性", "ボス撃破までの予測ターン数",
    "全滅までの予測ターン数", "決着の余裕", "接戦になる確率", "次の攻撃で勝敗が決まる確率",
    "命中・失敗による勝率差", "回復・蘇生による勝率差", "行動選択による勝率幅",
    "HPの急減量", "耐久余裕の急減量", "直前ターンの戦闘不能人数", "危険状態の継続時間",
    "悪化の連続回数", "回復後も一撃圏内の回数", "直前ターンの立て直し量",
    "優勢・劣勢の反転回数", "勝率の急変量", "直前ターンで最後の資源を使用",
]

# 将来予測や反実仮想が必要な候補を、実際の未来で埋めてはいけない。
UNAVAILABLE = {
    9: "攻撃反復の仮想シミュレーションと回復条件の定義が必要",
    17: "回復方針を固定した仮想シミュレーションが必要",
    20: "将来の回復頻度を仮定する予測器が必要",
    34: "防御・回復・補助の組合せを探索する必要がある",
    **{i: "方針を固定した先読み・反実仮想評価が必要" for i in range(41, 51)},
    58: "優勢・劣勢の定義と予測勝率が必要",
    59: "各状態での予測勝率が必要",
}

TARGETS = {
    "ko_soon": "2ターン以内の新規戦闘不能",
    "recovery_soon": "危険状態から3ターン以内に回復",
    "final_win": "最終勝利／勝てる見込みの結果側",
    "final_loss": "最終敗北／負ける危険の結果側",
    "recovery_ever": "危険状態から決着までに回復",
    "urgency": "戦闘不能までの近さ（最大3ターン）",
}


def damage(c, state, key, kind="single", defend=False, unbuffed=False, unwarded=False):
    a = state["actors"][key]
    boss = state["actors"]["boss"]
    power = c["actors"]["boss"]["attack"]
    if not unbuffed and "self_buff" in boss["buffs"]:
        power *= c["boss_attack_buff"]
    power *= c[f"boss_{kind}_power"]
    reduction = c["defense_factor"] if defend else 1
    if not unwarded and "ward" in a["buffs"]:
        reduction *= c["ward_factor"]
    return max(1, int(max(1, power - c["actors"][key]["armor"] * .5)
                      * reduction * c["damage_scale"]))


def hp_ratio(state):
    allies = [a for k, a in state["actors"].items() if k != "boss"]
    return sum(a["hp"] for a in allies) / sum(a["max_hp"] for a in allies)


def alive_count(state):
    return sum(a["alive"] for k, a in state["actors"].items() if k != "boss")


def max_damage(c, state, key, ignore_dead=False):
    a = state["actors"][key]
    if not a["alive"] and not ignore_dead:
        return 0
    power = c["actors"][key]["attack"] * (c["attack_buff"] if "attack_buff" in a["buffs"] else 1)
    physical = max(1, int(max(1, power - c["actors"]["boss"]["armor"]*.5) * c["damage_scale"]))
    magic = max(1, int(max(1, c["magic_power"] - c["actors"]["boss"]["armor"]*.5) * c["damage_scale"]))
    return max(physical, magic) if key == "mage" and a["mp"] >= c["magic_cost"] else physical


def features(record, state, previous, history, danger_hp):
    c = record["config"]
    actors = state["actors"]
    keys = [k for k in actors if k != "boss"]
    living = [k for k in keys if actors[k]["alive"]]
    ratios = [actors[k]["hp"]/actors[k]["max_hp"] for k in keys]
    low = [k for k in living if actors[k]["hp"]/actors[k]["max_hp"] < c["heal_threshold"]]
    dead = [k for k in keys if not actors[k]["alive"]]
    priest = actors["priest"]
    can_heal = priest["alive"] and priest["mp"] >= c["heal_cost"]
    can_revive = priest["alive"] and priest["mp"] >= c["revive_cost"]
    single = {k: damage(c, state, k) for k in keys}
    area = {k: damage(c, state, k, "area") for k in keys}
    big = {k: damage(c, state, k, "big") for k in keys}
    current_kind = "big" if state["charged"] else "single"
    current = {k: damage(c, state, k, current_kind) for k in keys}
    margin = min(actors[k]["hp"]/single[k] for k in living)
    mean = sum(ratios)/len(ratios)
    dps = sum(max_damage(c, state, k) for k in keys)
    initial = record["snapshots"][0]
    initial_dps = sum(max_damage(c, initial, k) for k in keys)
    magic_uses = actors["mage"]["mp"] // c["magic_cost"] if actors["mage"]["alive"] else 0
    # 計算値は命中時。攻撃を実行できるか／命中するかの確率は含めない。
    magic_hit_damage = max(1, int(max(1, c["magic_power"]-c["actors"]["boss"]["armor"]*.5)*c["damage_scale"]))
    before_boss = [k for k in living if actors[k]["effective_speed"] > actors["boss"]["effective_speed"]]
    vulnerable = [k for k in living if actors[k]["hp"] <= current[k]]
    heal_before = can_heal and priest["effective_speed"] > actors["boss"]["effective_speed"]
    support = actors["support"]
    support_before = (support["alive"] and support["mp"] >= c["support_cost"]
                      and support["effective_speed"] > actors["boss"]["effective_speed"])
    vals = {
        1: hp_ratio(state), 2: min(ratios), 3: sum(r < danger_hp for r in ratios),
        4: math.sqrt(sum((r-mean)**2 for r in ratios)/len(ratios)),
        5: margin, 6: sum(actors[k]["hp"] <= single[k] for k in living)/len(living),
        7: sum(actors[k]["hp"] <= area[k] for k in living),
        8: sum(actors[k]["hp"] <= big[k] for k in living),
        10: min(actors[k]["hp"]-current[k] for k in living),
        11: priest["mp"]//c["heal_cost"] if priest["alive"] else 0,
        12: priest["mp"]//c["revive_cost"] if priest["alive"] else 0,
        13: priest["hp"]/single["priest"], 14: int(can_revive),
        15: max(0, len(low)-int(can_heal)),
        16: (min(c["heal_power"], max((actors[k]["max_hp"]-actors[k]["hp"] for k in living), default=0))
             if can_heal else 0) - (sum(current[k] for k in living) if state["charged"] else max(current[k] for k in living)),
        18: sum(max(1,int(actors[k]["max_hp"]*c["revive_fraction"])) <= current[k] for k in dead),
        19: int(bool(low) and bool(dead)), 21: len(living),
        22: int(not actors["warrior"]["alive"]), 23: int(not actors["mage"]["alive"]),
        24: int(not priest["alive"]), 25: int(not support["alive"]),
        26: magic_uses, 27: dps, 28: 1-dps/initial_dps,
        29: magic_uses*magic_hit_damage/max(1,actors["boss"]["hp"]),
        30: max((max_damage(c,state,k,True) for k in dead),default=0),
        31: int(state["charged"]),
        32: sum(actors[k]["hp"] <= big[k] and actors[k]["hp"] > damage(c,state,k,"big",defend=True) for k in living),
        33: sum(actors[k]["hp"] <= damage(c,state,k,"big",defend=True) for k in living),
        35: sum(current[k]-damage(c,state,k,current_kind,unbuffed=True) for k in living),
        36: sum(actors[k]["hp"] > current[k] and actors[k]["hp"] <= damage(c,state,k,current_kind,unwarded=True)
                and actors[k]["buffs"].get("ward") == state["turn"] for k in living),
        37: len(vulnerable) if not heal_before else 0,
        38: len(vulnerable) if not support_before else 0,
        39: int(sum(max_damage(c,state,k) for k in before_boss) >= actors["boss"]["hp"]),
        40: len(before_boss) if state["charged"] else None,
        51: max(0,hp_ratio(previous)-hp_ratio(state)) if previous else None,
        52: max(0,history.get("margin",margin)-margin) if previous else None,
        53: 0, 54: 0, 55: 0, 56: 0, 57: 0, 60: 0,
    }
    prev_events = [e for e in record["events"] if e["turn"] == state["turn"]-1]
    vals[53] = len({r["target"] for e in prev_events for r in e["results"]
                    if r["target"] != "boss" and r.get("knocked_out",False)})
    danger = hp_ratio(state) < danger_hp or bool(dead)
    history["danger_streak"] = history.get("danger_streak",0)+1 if danger else 0
    history["decline_streak"] = history.get("decline_streak",0)+1 if previous and hp_ratio(state)<hp_ratio(previous) else 0
    vals[54], vals[55] = history["danger_streak"], history["decline_streak"]
    for e in prev_events:
        for r in e["results"]:
            if r.get("healing",0) > 0:
                k=r["target"]
                if e["after"]["actors"][k]["hp"] <= damage(c,e["after"],k):
                    history["failed_recovery"] = history.get("failed_recovery",0)+1
                vals[57] += max(0,hp_ratio(e["after"])-hp_ratio(e["before"]))
        if e["executed"]["skill"] in ("magic","heal","revive"):
            cost = c[{"magic":"magic_cost","heal":"heal_cost","revive":"revive_cost"}[e["executed"]["skill"]]]
            vals[60] |= int(e["after"]["actors"][e["actor"]]["mp"] < cost)
    vals[56] = history.get("failed_recovery",0)
    history["margin"] = margin
    return vals, danger


def extract(record, danger_hp=.3, safe_hp=.5, ko_horizon=2, recovery_horizon=3):
    starts = [s for s in record["snapshots"] if s["phase"] == "start"]
    ends = [s for s in record["snapshots"] if s["phase"] == "end"]
    ko_turns = {e["turn"] for e in record["events"] if any(r.get("knocked_out") for r in e["results"] if r["target"] != "boss")}
    rows = []
    history = {}
    previous = None
    for state in starts:
        t=state["turn"]
        vals, danger = features(record,state,previous,history,danger_hp)
        future_safe = [s["turn"] for s in ends if s["turn"] >= t and alive_count(s)==4 and hp_ratio(s)>=safe_hp]
        future_ko = [k-t for k in ko_turns if t <= k < t+recovery_horizon]
        final_known = record["outcome"] in ("heroes_win","boss_win")
        row = {"battle_id": record["battle_id"], "turn": t,
               **{f"f{i:02}": vals.get(i) for i in range(1,61)},
               "ko_soon": int(any(t<=k<t+ko_horizon for k in ko_turns)),
               "recovery_soon": int(any(k<t+recovery_horizon for k in future_safe)) if danger else None,
               "recovery_ever": int(bool(future_safe)) if danger else None,
               "final_win": int(record["outcome"]=="heroes_win") if final_known else None,
               "final_loss": int(record["outcome"]=="boss_win") if final_known else None,
               "urgency": 1/(1+min(future_ko)) if future_ko else 0}
        # 打ち切りは未来が未観測。負例として扱わない。
        if record["truncated"]:
            if t+ko_horizon-1 > record["turns"]:
                row["ko_soon"]=None
            if t+recovery_horizon-1 > record["turns"]:
                row["recovery_soon"]=row["urgency"]=None
            if not future_safe:
                row["recovery_ever"]=None
        rows.append(row)
        previous=state
    return rows


def save_csv(path, rows):
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)


def analyze_logs(folder, output=None, danger_hp=.3, safe_hp=.5, ko_horizon=2,
                 recovery_horizon=3, bootstrap=200):
    plt=plotting_backend()
    import numpy as np
    from matplotlib import font_manager
    font_path=Path("C:/Windows/Fonts/meiryo.ttc")
    if font_path.exists():
        font_manager.fontManager.addfont(str(font_path))
        plt.rcParams["font.family"]=font_manager.FontProperties(fname=str(font_path)).get_name()
    plt.rcParams["axes.unicode_minus"]=False
    paths=sorted(folder.glob("battle_*.json"))
    if not paths:
        raise ValueError("No battle JSON logs found")
    rows=[]
    ids=set()
    for index,path in enumerate(paths):
        record=json.loads(path.read_text(encoding="utf-8-sig"))
        if record["battle_id"] in ids:
            raise ValueError("Duplicate battle IDs")
        ids.add(record["battle_id"])
        rows.extend(extract(record,danger_hp,safe_hp,ko_horizon,recovery_horizon))
        if (index+1)%250==0:
            print(f"Analyzed {index+1}/{len(paths)} battles",flush=True)
    output=output or folder/"indicator_analysis"
    output.mkdir(parents=True,exist_ok=True)
    save_csv(output/"state_indicators.csv",rows)
    def rank(a):
        order=np.argsort(a,kind="stable"); r=np.empty(len(a),float)
        b=np.r_[0,np.flatnonzero(np.diff(a[order]))+1,len(a)]
        for lo,hi in zip(b[:-1],b[1:]): r[order[lo:hi]]=(lo+hi-1)/2
        return r
    def correlation(x,y):
        if len(x)<3 or np.ptp(x)==0 or np.ptp(y)==0:
            return float("nan")
        return float(np.corrcoef(x,y)[0,1])
    rng=np.random.default_rng(1013)
    matrices=[np.full((60,len(TARGETS)),np.nan) for _ in range(2)]
    stats=[]
    for i in range(1,61):
        for col,target in enumerate(TARGETS):
            selected=[r for r in rows if r[f"f{i:02}"] is not None and r[target] is not None]
            x=np.array([r[f"f{i:02}"] for r in selected],float)
            y=np.array([r[target] for r in selected],float)
            p=correlation(x,y)
            s=correlation(rank(x),rank(y)) if math.isfinite(p) else float("nan")
            low=high=float("nan")
            groups=len({r["battle_id"] for r in selected})
            if math.isfinite(p) and groups>1 and bootstrap:
                _,g=np.unique([r["battle_id"] for r in selected],return_inverse=True)
                moments=np.stack([np.bincount(g,weights=v,minlength=groups)
                                  for v in (np.ones(len(x)),x,y,x*x,y*y,x*y)],axis=1)
                # 対戦を丸ごと再抽出。ターンを独立に再抽出しない。
                weights=rng.multinomial(groups,np.full(groups,1/groups),size=bootstrap)
                n,sx,sy,sxx,syy,sxy=(weights@moments).T
                denominator=np.sqrt(np.maximum(0,(sxx-sx*sx/n)*(syy-sy*sy/n)))
                valid=denominator>0
                values=(sxy[valid]-sx[valid]*sy[valid]/n[valid])/denominator[valid]
                if len(values): low,high=np.percentile(values,[2.5,97.5])
            matrices[0][i-1,col]=p; matrices[1][i-1,col]=s
            def clean(v): return float(v) if math.isfinite(v) else None
            stats.append({"indicator":f"{i:02} {NAMES[i-1]}","target":target,
                          "n_states":len(selected),"n_battles":groups,"pearson_r":clean(p),
                          "spearman_rho":clean(s),"pearson_ci_low":clean(low),"pearson_ci_high":clean(high),
                          "status":UNAVAILABLE.get(i,"計算済み" if math.isfinite(p) else "欠測・変化なし・標本不足")})
    save_csv(output/"correlations.csv",stats)
    catalog=[{"id":i,"name":NAMES[i-1],"status":"未計算" if i in UNAVAILABLE else "計算対応",
              "reason":UNAVAILABLE.get(i,"")} for i in range(1,61)]
    save_csv(output/"indicator_catalog.csv",catalog)
    config={"battles":len(paths),"states":len(rows),"danger_hp":danger_hp,"safe_hp":safe_hp,
            "ko_horizon":ko_horizon,"recovery_horizon":recovery_horizon,"bootstrap":bootstrap,
            "available_candidates":60-len(UNAVAILABLE),"unavailable_candidates":len(UNAVAILABLE)}
    (output/"analysis_settings.json").write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding="utf-8")
    fig,axes=plt.subplots(1,2,figsize=(20,25),sharey=True)
    labels=[f"{i:02} {name}"+("［未計算］" if i in UNAVAILABLE else "") for i,name in enumerate(NAMES,1)]
    xticks=[f"戦闘不能\n{ko_horizon}ターン内",f"回復\n{recovery_horizon}ターン内","最終勝利","最終敗北","決着まで\nに回復","戦闘不能\nの近さ"]
    cmap=plt.get_cmap("RdBu_r").copy(); cmap.set_bad("#e3e3e3")
    for ax,matrix,title in zip(axes,matrices,["Pearson r：直線的な関係","Spearman ρ：単調な関係"]):
        im=ax.imshow(np.ma.masked_invalid(matrix),vmin=-1,vmax=1,cmap=cmap,aspect="auto")
        ax.set_xticks(range(len(TARGETS)),xticks); ax.set_yticks(range(60),labels,fontsize=10)
        ax.set_title(title,fontsize=16)
        for r in range(60):
            for col in range(len(TARGETS)):
                value=matrix[r,col]
                ax.text(col,r,f"{value:.2f}" if np.isfinite(value) else "—",ha="center",va="center",
                        fontsize=9,color="white" if np.isfinite(value) and abs(value)>.6 else "black")
        ax.tick_params(axis="x",top=True,labeltop=True,bottom=False,labelbottom=False)
    fig.colorbar(im,ax=axes,fraction=.018,pad=.025,label="相関：青 −1 / 赤 +1 / 灰 欠測・定数・未計算")
    fig.suptitle(f"60候補と戦闘結果の関係 | {len(paths):,}戦・{len(rows):,}状態\n人間の緊迫さ・サスペンス・盛り上がりは未評価",fontsize=20,y=.988)
    fig.text(.04,.035,"回復列：危険状態のみ（味方HP比率が閾値未満、または戦闘不能者あり）。安全状態＝全員生存かつ味方HP比率が安全閾値以上。\n最終勝利と最終敗北は裏返し。『見込み』『余地』『速さ』そのものではなく、実際に観測した未来との対応を評価。\n全ターンをまとめた探索的相関。時間経過・AI・HPの影響を分離していない。信頼区間と標本数はcorrelations.csvに保存。\n灰色は関係がないという意味ではない。将来予測が必要な指標を、実際の未来の値で代用していない。",fontsize=11)
    fig.subplots_adjust(left=.21,right=.88,top=.90,bottom=.085,wspace=.15)
    fig.savefig(output/"indicator_relationships.png",dpi=140); plt.close(fig)
    # 代表的な候補の曲線。各指標の尺度を維持し、緊迫度へ統合しない。
    examples=[]
    for target_outcome in (1,0):
        match=next((r["battle_id"] for r in rows if r["final_win"]==target_outcome),None)
        if match is not None: examples.append(match)
    if examples:
        fig,axes=plt.subplots(4,len(examples),figsize=(13,12),squeeze=False,sharex=True)
        for col,bid in enumerate(examples):
            selected=[r for r in rows if r["battle_id"]==bid]
            turns=[r["turn"] for r in selected]
            outcome_label="味方勝利" if selected[0]["final_win"] else "ボス勝利"
            for ax,inds,title in zip(axes[:,col],[(1,),(6,),(11,12),(21,31)],
                                     ["味方HP比率","一撃圏内の割合","回復・蘇生可能回数（別用途）","生存人数と大技予告"]):
                for idx in inds:
                    ax.plot(turns,[r[f"f{idx:02}"] for r in selected],marker="o",markersize=3,label=NAMES[idx-1])
                ax.set_title(f"対戦 {bid}（{outcome_label}）：{title}"); ax.legend(fontsize=8); ax.grid(alpha=.2)
            axes[0,col].set_ylim(-.03,1.03)
            axes[1,col].set_ylim(-.03,1.03)
            axes[3,col].set_ylim(-.15,4.15)
            axes[-1,col].set_xlabel("ターン開始時")
        fig.suptitle("候補指標の曲線例（先頭の勝利・敗北対戦。代表性の保証なし）",fontsize=15)
        fig.tight_layout(rect=(0,0,1,.96)); fig.savefig(output/"candidate_curves.png",dpi=150); plt.close(fig)
    print(f"Analysis saved: {output.resolve()} | computed={60-len(UNAVAILABLE)}, unavailable={len(UNAVAILABLE)}")
