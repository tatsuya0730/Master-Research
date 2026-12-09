"""Three-role RPG with MP, magic, healing and fixed sequential turns."""
from __future__ import annotations

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path


import argparse
import copy
import csv
import hashlib
import json
import math
import random
from pathlib import Path

from RPG_1013 import plotting_backend
from RPG_20261110 import write_csv


HEROES = [
    {"name": "戦士", "hp": 300, "mp": 0, "damage": 65},
    {"name": "魔法使い", "hp": 190, "mp": 100, "damage": 24},
    {"name": "僧侶", "hp": 220, "mp": 120, "damage": 22},
]
TOTAL_HP = sum(h["hp"] for h in HEROES)
HIT = .9
BOSS_DAMAGE = 80
MAGIC_DAMAGE, MAGIC_COST = 110, 10
HEAL_AMOUNT, HEAL_COST, HEAL_THRESHOLD = 95, 8, .55
MAX_TURNS = 100
MAIN_SEED, PILOT_SEED = 80261111, 711110000


def initial(boss_hp):
    return {"hp": [h["hp"] for h in HEROES], "mp": [h["mp"] for h in HEROES],
            "boss_hp": boss_hp, "elapsed": 0}


def outcome(s):
    if s["boss_hp"] <= 0:
        return "win"
    if not any(s["hp"]):
        return "loss"
    return None


def step(s, rng):
    """Fixed warrior, mage, priest, boss order; resolve and check after each action."""
    s = copy.deepcopy(s)
    hp, mp = s["hp"], s["mp"]
    dealt = lost = healed = spells = heals = 0
    s["elapsed"] += 1
    for i, hero in enumerate(HEROES):
        if hp[i] <= 0:
            continue
        if i == 2 and mp[i] >= HEAL_COST:
            target = min((j for j in range(3) if hp[j] > 0), key=lambda j: hp[j]/HEROES[j]["hp"])
            if hp[target]/HEROES[target]["hp"] < HEAL_THRESHOLD:
                restore = min(HEAL_AMOUNT, HEROES[target]["hp"]-hp[target])
                hp[target] += restore
                healed += restore
                mp[i] -= HEAL_COST
                heals += 1
                continue
        damage = hero["damage"]
        if i == 1 and mp[i] >= MAGIC_COST:
            damage = MAGIC_DAMAGE
            mp[i] -= MAGIC_COST
            spells += 1
        if rng.random() < HIT:
            actual = min(s["boss_hp"], damage)
            s["boss_hp"] -= actual
            dealt += actual
        if outcome(s):
            break
    if outcome(s) is None:
        target = rng.choice([i for i in range(3) if hp[i] > 0])
        if rng.random() < HIT:
            lost = min(hp[target], BOSS_DAMAGE)
            hp[target] -= lost
    return s, {"dealt_hp_1": dealt, "lost_hp_1": lost, "healed_hp_1": healed,
               "magic_uses_1": spells, "heal_uses_1": heals}


def balance(s, maximum):
    return sum(s["hp"])/TOTAL_HP - s["boss_hp"]/maximum


def scores(s, maximum):
    fire = [h["damage"]*HIT if s["hp"][i] > 0 else 0 for i, h in enumerate(HEROES)]
    if s["hp"][1] > 0 and s["mp"][1] >= MAGIC_COST:
        fire[1] = max(fire[1], MAGIC_DAMAGE*HIT)
    boss_fire = BOSS_DAMAGE*HIT
    tw, tl = s["boss_hp"]/sum(fire), sum(s["hp"])/boss_fire
    return {"hp": balance(s, maximum),
            "ltd2": sum(math.sqrt(v)*d for v, d in zip(s["hp"], fire))-math.sqrt(s["boss_hp"])*boss_fire,
            "time": (tl-tw)/(tl+tw), "t_win": tw, "t_loss": tl,
            "hero_power": sum(fire), "boss_power": boss_fire}


def run(s, rng, maximum):
    base = balance(s, maximum)
    before = s["elapsed"]
    first = None
    while outcome(s) is None and s["elapsed"] < MAX_TURNS:
        s, events = step(s, rng)
        if first is None:
            first = {"hp_delta_1": balance(s, maximum)-base, **events}
    return outcome(s) or "truncated", s["elapsed"]-before, first


def verify():
    class Hits:
        def random(self): return 0.
        def choice(self, values): return values[0]
    s = initial(1000)
    s["mp"][1] = 10
    after, e = step(s, Hits())
    assert after["mp"][1] == 0 and e["dealt_hp_1"] == 65+110+22
    assert s["mp"][1] == 10
    s["mp"][1] = 9
    after, e = step(s, Hits())
    assert after["mp"][1] == 9 and e["dealt_hp_1"] == 65+24+22
    s = initial(1000)
    s["hp"] = [100, 50, 220]
    after, e = step(s, Hits())
    assert e["healed_hp_1"] == 95 and after["hp"][1] == 145 and after["mp"][2] == 112
    assert e["dealt_hp_1"] == 65+110  # healing consumes the priest's action
    s["mp"][2] = 7
    after, e = step(s, Hits())
    assert e["healed_hp_1"] == 0 and after["mp"][2] == 7 and e["dealt_hp_1"] == 197
    s = initial(30)
    after, e = step(s, Hits())
    assert outcome(after) == "win" and e["lost_hp_1"] == 0 and after["mp"][1] == 100
    s = initial(1000)
    s["hp"][1] = 0
    after, e = step(s, Hits())
    assert e["magic_uses_1"] == 0 and after["mp"][1] == 100 and after["hp"][1] == 0
    probe = initial(1200)
    assert run(probe, random.Random(31), 1200) == run(probe, random.Random(31), 1200)
    assert probe == initial(1200)
    return {"magic_mp_boundary": True, "heal_mp_boundary": True,
            "heal_target_and_consumed_action": True, "per_action_victory": True,
            "dead_unit_skipped_no_revive": True, "input_immutable_and_reproducible": True}


def pilot(out):
    records = []
    for maximum in [2000, 2400, 2800, 3200, 3600, 4000]:
        counts = {"win": 0, "loss": 0, "truncated": 0}
        lengths = []
        for rep in range(1000):
            result, turns, _ = run(initial(maximum), random.Random(PILOT_SEED+rep), maximum)
            counts[result] += 1
            lengths.append(turns)
        records.append({"boss_hp": maximum, "trials": 1000, **counts,
                        "win_rate": counts["win"]/1000, "mean_turns": sum(lengths)/1000})
    write_csv(out/"pilot.csv", records)
    selected = min(records, key=lambda r: (abs(r["win_rate"]-.5), r["boss_hp"]))["boss_hp"]
    chosen = next(r for r in records if r["boss_hp"] == selected)
    assert .1 < chosen["win_rate"] < .9, "Pilot range must contain a non-degenerate setting before main evaluation"
    print("Pilot:", records, "selected:", selected, flush=True)
    return selected


def simulate(args, out, maximum):
    checks = verify()
    order = list(range(args.battles))
    random.Random(MAIN_SEED+111).shuffle(order)
    train = set(order[:int(.7*args.battles)])
    rows, sources = [], []
    fields = ["state_id", "replicate", "seed", "outcome", "remaining_turns", "hp_delta_1",
              "dealt_hp_1", "lost_hp_1", "healed_hp_1", "magic_uses_1", "heal_uses_1"]
    with (out/"sampled_states.jsonl").open("w", encoding="utf-8") as sf, (out/"rollouts.csv").open("w", newline="", encoding="utf-8-sig") as rf:
        writer = csv.DictWriter(rf, fieldnames=fields)
        writer.writeheader()
        for bid in range(args.battles):
            rng = random.Random(MAIN_SEED+bid)
            s, candidates = initial(maximum), []
            while outcome(s) is None and s["elapsed"] < MAX_TURNS:
                if s["elapsed"] > 0:
                    candidates.append(copy.deepcopy(s))
                s, _ = step(s, rng)
            split = "train" if bid in train else "test"
            sources.append({"battle_id": bid, "seed": MAIN_SEED+bid, "split": split,
                            "outcome": outcome(s) or "truncated", "turns": s["elapsed"],
                            "available_states": len(candidates)})
            positions = sorted(random.Random(MAIN_SEED+1000000+bid).sample(range(len(candidates)), min(args.states, len(candidates))))
            for index in positions:
                s = candidates[index]
                sid = len(rows)
                row = {"state_id": sid, "battle_id": bid, "split": split,
                       "elapsed_turns": s["elapsed"], "warrior_hp": s["hp"][0], "mage_hp": s["hp"][1],
                       "priest_hp": s["hp"][2], "mage_mp": s["mp"][1], "priest_mp": s["mp"][2],
                       "boss_hp": s["boss_hp"], **scores(s, maximum)}
                sf.write(json.dumps({"state_id": sid, "battle_id": bid, **s})+"\n")
                counts = {"win": 0, "loss": 0, "draw": 0, "truncated": 0}
                horizon = {f"{kind}_{n}": 0 for kind in ["win", "loss", "draw"] for n in [1, 3, 5]}
                lengths = {kind: [] for kind in counts}
                deltas = []
                for rep in range(args.repeats):
                    seed = MAIN_SEED+10000000+sid*args.repeats+rep
                    result, length, first = run(s, random.Random(seed), maximum)
                    counts[result] += 1
                    lengths[result].append(length)
                    deltas.append(first["hp_delta_1"])
                    if result != "truncated":
                        for n in [1, 3, 5]: horizon[f"{result}_{n}"] += length <= n
                    writer.writerow({"state_id": sid, "replicate": rep, "seed": seed,
                                     "outcome": result, "remaining_turns": length, **first})
                row.update({"repeats": args.repeats, **{f"{kind}_count": value for kind, value in counts.items()},
                            "win_rate": counts["win"]/args.repeats, "draw_rate": 0,
                            "hp_delta_1": sum(deltas)/args.repeats,
                            "win_turns_conditional": sum(lengths["win"])/len(lengths["win"]) if lengths["win"] else "",
                            "loss_turns_conditional": sum(lengths["loss"])/len(lengths["loss"]) if lengths["loss"] else "",
                            **{k: v/args.repeats for k, v in horizon.items()}})
                rows.append(row)
            if (bid+1) % 100 == 0:
                print(f"{bid+1}/{args.battles} sources; {len(rows)} states; {len(rows)*args.repeats:,} continuations", flush=True)
    write_csv(out/"source_battles.csv", sources)
    write_csv(out/"state_results.csv", rows)
    manifest = {"date_jst": "2026-11-11", "arguments": vars(args) | {"out": str(out)},
                "heroes": HEROES, "boss_hp": maximum, "boss_damage": BOSS_DAMAGE,
                "hit_probability": HIT, "magic_damage": MAGIC_DAMAGE, "magic_cost": MAGIC_COST,
                "heal_amount": HEAL_AMOUNT, "heal_cost": HEAL_COST, "heal_threshold": HEAL_THRESHOLD,
                "max_turns_absolute": MAX_TURNS, "order": ["warrior", "mage", "priest", "boss"],
                "rules": "fixed sequential order, per-action victory; priest heals living lowest HP-fraction target below 0.55 if MP>=8 else attacks; mage uses magic if MP>=10 else attacks; boss single uniform living target; no random alternative actions",
                "pilot_seed": PILOT_SEED, "main_seed": MAIN_SEED,
                "pilot": "separate-seed 1000 trials per HP candidate; select initial win rate nearest .50, ties lower HP; no indicator performance selection",
                "states": len(rows), "continuations": len(rows)*args.repeats, "checks": checks,
                "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "scoring": "maximum currently available expected attack; reflects whether current mage MP can pay one spell, ignores future MP depletion, healing contribution and turn order",
                "limitations": ["single balance and fixed order/AI", "previous simple environment also differs in HP/damage, role composition and simultaneous-vs-sequential rule", "not a causal ablation of MP or healing alone", "64-trial Monte Carlo uncertainty"]}
    (out/"manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")



def analyze(out):
    plt = plotting_backend()
    import numpy as np
    from matplotlib import font_manager
    font_manager.fontManager.addfont("C:/Windows/Fonts/YuGothM.ttc")
    plt.rcParams.update({"font.family": "Yu Gothic", "font.size": 11, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.unicode_minus": False,
                         "figure.facecolor": "#f5f7fb", "axes.facecolor": "white"})
    rows = list(csv.DictReader((out/"state_results.csv").open(encoding="utf-8-sig")))
    manifest = json.loads((out/"manifest.json").read_text(encoding="utf-8"))
    assert sum(int(r["truncated_count"]) for r in rows) == 0
    train = [r for r in rows if r["split"] == "train"]
    test = [r for r in rows if r["split"] == "test"]
    arr = lambda rs, k: np.array([float(r[k]) for r in rs])
    y, yt = arr(test, "win_rate"), arr(train, "win_rate")
    delta = arr(test, "hp_delta_1")
    groups = np.array([int(r["battle_id"]) for r in test])
    ixgroups = [np.flatnonzero(groups == gid) for gid in np.unique(groups)]
    brng = np.random.default_rng(MAIN_SEED)
    boots = [np.concatenate([ixgroups[i] for i in brng.integers(len(ixgroups), size=len(ixgroups))]) for _ in range(500)]

    def rank(a):
        order = np.argsort(a, kind="stable")
        result = np.empty(len(a), dtype=float)
        start = 0
        while start < len(a):
            end = start+1
            while end < len(a) and a[order[end]] == a[order[start]]:
                end += 1
            result[order[start:end]] = (start+end-1)/2
            start = end
        return result

    def rho(a, b):
        return float(np.corrcoef(rank(a), rank(b))[0, 1]) if np.ptp(a) and np.ptp(b) else None

    def sigmoid(x):
        return 1/(1+np.exp(-np.clip(x, -35, 35)))

    def fit(x):
        center, scale = float(x.mean()), float(x.std()) or 1.
        X = np.column_stack([np.ones(len(x)), (x-center)/scale])
        beta = np.array([math.log(yt.mean()/(1-yt.mean())), 0.])
        for _ in range(100):
            p = sigmoid(X @ beta)
            w = np.maximum(p*(1-p), 1e-8)
            direction = np.linalg.solve(X.T@(w[:, None]*X)+np.eye(2)*1e-7, X.T@(p-yt))
            beta -= direction
            if np.max(np.abs(direction)) < 1e-9:
                break
        assert beta[1] > 0
        return center, scale, beta

    ci = lambda a: [float(v) for v in np.quantile(a, [.025, .975])]
    keys, names, colors = ["hp", "ltd2", "time"], ["HP比率差", "LTD2", "撃破時間差"], ["#3572b0", "#b07812", "#008878"]
    metrics, errors = {}, {}
    fig, axes = plt.subplots(3, 3, figsize=(18, 17))
    fig.subplots_adjust(left=.075, right=.97, top=.835, bottom=.235, hspace=.59, wspace=.30)
    for col, (key, name, color) in enumerate(zip(keys, names, colors)):
        raw = arr(test, key)
        center, scale, beta = fit(arr(train, key))
        pred = sigmoid(beta[0]+beta[1]*(raw-center)/scale)
        loss = (pred-y)**2+y*(1-y)
        errors[key] = loss
        metrics[key] = {"win_spearman": rho(raw, y), "hp_delta_spearman": rho(raw, delta),
                        "brier": float(loss.mean()), "brier_ci": ci([loss[ix].mean() for ix in boots]),
                        "winrate_mse": float(np.mean((pred-y)**2)),
                        "raw_sign_win_nonwin_accuracy": float(np.mean(np.where(raw > 0, y, np.where(raw < 0, 1-y, .5)))),
                        "calibrated_50pct_score": float(center-scale*beta[0]/beta[1]),
                        "win_3_spearman": rho(raw, arr(test, "win_3")),
                        "loss_3_spearman": rho(raw, arr(test, "loss_3")),
                        "calibration": {"center": center, "scale": scale, "intercept": float(beta[0]), "slope": float(beta[1])}}
        for row, p in zip(test, pred):
            row[f"predicted_win_{key}"] = float(p)
        multiplier = .001 if key == "ltd2" else 1
        x = raw*multiplier
        label = name + ("（÷1,000）" if key == "ltd2" else "")
        edges = np.unique(np.quantile(raw, np.linspace(0, 1, 9)))
        bins = np.searchsorted(edges[1:-1], raw, side="right")

        def binned(ax, values, color, text=None):
            bx, by, lower, upper = [], [], [], []
            for b in np.unique(bins):
                mask = bins == b
                bx.append(x[mask].mean())
                mean = values[mask].mean()
                by.append(mean)
                means = []
                for ix in boots[:250]:
                    selected = ix[mask[ix]]
                    if len(selected):
                        means.append(values[selected].mean())
                lo, hi = np.quantile(means, [.025, .975])
                lower.append(max(0, mean-lo))
                upper.append(max(0, hi-mean))
            ax.errorbar(bx, by, yerr=[lower, upper], marker="o", color=color, label=text,
                        lw=2, ms=5, capsize=3, zorder=4)

        ax = axes[0, col]
        ax.scatter(x, y, s=10, alpha=.2, color=color)
        binned(ax, y, color, "実測勝率（8区間）")
        grid = np.linspace(raw.min(), raw.max(), 200)
        ax.plot(grid*multiplier, sigmoid(beta[0]+beta[1]*(grid-center)/scale), color="#263348", ls="--", label="学習対戦での勝率変換")
        ax.axhline(.5, color="#aab3bf", ls=":", lw=.8)
        if raw.min() <= 0 <= raw.max():
            ax.axvline(0, color="#aab3bf", ls=":", lw=.8)
        ax.set(title=f"{col+1}. {name} → 勝ちやすさ", xlabel=label, ylabel="64回の反復対戦での勝率", ylim=(-.04, 1.04))
        ax.text(.04, .06, f"順位相関 ρ = {metrics[key]['win_spearman']:.3f}\n符号での勝利/非勝利正解率 = {metrics[key]['raw_sign_win_nonwin_accuracy']:.1%}", transform=ax.transAxes,
                fontsize=10, bbox={"facecolor": "white", "alpha": .85, "edgecolor": "none"})
        ax.legend(loc="upper left", fontsize=8)
        ax = axes[1, col]
        ax.scatter(x, delta, s=10, alpha=.2, color=color)
        binned(ax, delta, color)
        ax.axhline(0, color="#748196", ls="--", lw=1)
        ax.set(title=f"{col+4}. 次の1ターンのHP収支", xlabel=label, ylabel="HP比率差の増減（＋：味方側へ改善）")
        ax.text(.04, .07, f"順位相関 ρ = {metrics[key]['hp_delta_spearman']:.3f}", transform=ax.transAxes,
                bbox={"facecolor": "white", "alpha": .85, "edgecolor": "none"})
        ax = axes[2, col]
        for kind, c, text in [("win", "#008878", "3ターン以内に勝利"), ("loss", "#d05a65", "3ターン以内に全滅")]:
            binned(ax, arr(test, kind+"_3"), c, text)
        ax.set(title=f"{col+7}. 決着の近さ", xlabel=label, ylabel="3ターン以内の決着確率", ylim=(-.04, 1.04))
        ax.legend(loc="upper left", fontsize=8)
        for ax in axes[:, col]:
            ax.grid(alpha=.18)
            ax.set_axisbelow(True)
            ax.tick_params(labelsize=9)
    h = arr(test, "hp")
    i, j = np.triu_indices(len(test), 1)
    mask = (groups[i] != groups[j]) & (np.abs(h[i]-h[j]) <= .05) & (np.abs(y[i]-y[j]) >= .1)
    i, j = i[mask], j[mask]
    matched, paired = {}, {}
    for key in keys:
        s = arr(test, key)
        matched[key] = {"pairs": len(i), "concordance": float(np.mean((np.sign(s[i]-s[j])*np.sign(y[i]-y[j])+1)/2))}
        if key != "hp":
            diff = errors["hp"]-errors[key]
            paired[key] = {"brier_improvement_over_hp": float(diff.mean()), "ci": ci([diff[ix].mean() for ix in boots])}
    source = list(csv.DictReader((out/"source_battles.csv").open(encoding="utf-8-sig")))
    constant = float(yt.mean())
    baseline_brier = float(np.mean((constant-y)**2+y*(1-y)))
    result = {"train_battles": int(.7*len(source)), "test_battles": len(np.unique(groups)),
              "train_states": len(train), "test_states": len(test), "metrics": metrics,
              "paired_brier_improvements": paired, "matched_hp_descriptive": matched,
              "source_outcomes": {k: sum(r["outcome"] == k for r in source) for k in ["win", "loss", "draw", "truncated"]},
              "test_mean_win_rate": float(y.mean()), "test_mean_draw_rate": float(arr(test, "draw_rate").mean()),
              "constant_train_winrate_baseline_brier": baseline_brier,
              "bootstrap": "500 source-battle resamples; calibration fixed; matched pairs descriptive"}
    write_csv(out/"heldout_predictions.csv", test)
    (out/"results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    fig.text(.075, .966, "中間RPGでの優勢度比較：MP・魔法・回復あり", fontsize=26, weight="bold", color="#21344b")
    fig.text(.075, .938, "3人対ボス1体　｜　戦士 → 魔法使い → 僧侶 → ボスの固定順　｜　素早さ・同時攻撃・蘇生・補助なし", fontsize=13)
    fig.text(.075, .910, f"戦士：HP300/攻撃65　魔法使い：HP190/MP100/魔法110　僧侶：HP220/MP120/回復95　｜　ボス：HP{manifest['boss_hp']}/攻撃80　｜　命中率90%", fontsize=11)
    fig.text(.075, .885, f"元対戦{len(source)}件 → {len(rows):,}状態 × {manifest['arguments']['repeats']}回 = {manifest['continuations']:,}継続対戦　｜　検証：{len(np.unique(groups))}対戦・{len(test)}状態", fontsize=12)
    fig.text(.075, .860, f"図は検証側のみ。点＝1状態、線＝区間平均、誤差棒＝元対戦単位95%区間。各行動後に勝敗判定。相打ちは発生しない。", fontsize=11, color="#465773")
    table_ax = fig.add_axes([.075, .128, .895, .079])
    table_ax.axis("off")
    cells = []
    for key, name in zip(keys, names):
        m = metrics[key]
        lo, hi = m["brier_ci"]
        cells.append([name, f"{m['win_spearman']:.3f}", f"{m['brier']:.4f} [{lo:.4f}, {hi:.4f}]",
                      f"{m['hp_delta_spearman']:.3f}", f"{matched[key]['concordance']:.1%}"])
    table = table_ax.table(cellText=cells, colLabels=["指標", "勝率の順位相関 ↑", "Brier score ↓ [95%区間]", "HP収支の順位相関", "近いHPでの順位一致 ↑"], cellLoc="center", loc="center", colWidths=[.19, .17, .29, .17, .18])
    table.auto_set_font_size(False)
    table.set_fontsize(10)
    table.scale(1, 1.65)
    for (r, col), cell in table.get_celld().items():
        cell.set_edgecolor("#dde3ec")
        cell.set_facecolor("#e4ebf5" if r == 0 else "white")
    fig.text(.075, .095, "勝率への変換は同じロジスティック回帰を使用し、元対戦70%で学習、未使用30%で検証。僧侶の回復・将来のMP切れ・行動順は指標計算に含めない。", fontsize=10)
    fig.text(.075, .075, f"HP収支＝（味方合計HP/710 − ボスHP/{manifest['boss_hp']}）の1ターン変化。近いHP：差0.05以内・勝率差0.10以上の別対戦状態ペア（記述的集計）。", fontsize=10)
    fig.text(.075, .055, "ボスHPは別シードの予備対戦で初期勝率が50%に最も近い設定を選定。指標の性能による設定選択はしていない。", fontsize=10)
    fig.text(.075, .035, "限界：単一設定・固定対象方針・64反復の推定誤差。前回から複数ルールを変更したため、性能変化を特定の1要因に帰属できない。", fontsize=10, color="#465773")
    fig.savefig(out/"RPG_20261111_intermediate_results.png", dpi=170, facecolor=fig.get_facecolor())
    plt.close(fig)
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--battles', type=int, default=400)
    parser.add_argument('--states', type=int, default=4)
    parser.add_argument('--repeats', type=int, default=64)
    parser.add_argument('--out', type=Path, default=(PROJECT_ROOT / 'out/2026-11-11/RPG_20261111_intermediate_balanced'))
    parser.add_argument('--plot-only', action='store_true')
    args = parser.parse_args()
    if args.plot_only:
        analyze(args.out)
        return
    if args.battles < 10 or args.states < 1 or args.repeats < 2:
        parser.error('need >=10 battles, >=1 state, >=2 repeats')
    args.out.mkdir(parents=True, exist_ok=False)
    maximum = pilot(args.out)
    simulate(args, args.out, maximum)
    analyze(args.out)


if __name__ == '__main__':
    main()
