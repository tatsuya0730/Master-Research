"""Fixed-policy advantage validation; reuses RPG_1013 combat without changing its rules."""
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
import time
from pathlib import Path

from RPG_1013 import Battle, DEFAULT_CONFIG, plotting_backend


class Discard:
    def append(self, value):
        pass


class QuietBattle(Battle):
    """Only discard logging. All actions, RNG calls and battle rules are inherited."""
    def __init__(self, config, seed):
        super().__init__(config, seed)
        self.events = Discard()
        self.snapshots = Discard()

    def snapshot(self, phase):
        return None


def state(b):
    return {"turn": b.turn, "charged": b.charged,
            "actors": {key: copy.deepcopy(vars(a)) for key, a in b.actors.items()}}


def restore(s, seed, config):
    b = QuietBattle(config, seed)
    b.turn, b.charged = s["turn"], s["charged"]
    for key, values in s["actors"].items():
        b.actors[key].__dict__.update(copy.deepcopy(values))
    return b


def hp_balance(b):
    allies = [a for key, a in b.actors.items() if key != "boss"]
    boss = b.actors["boss"]
    return sum(a.hp for a in allies) / sum(a.max_hp for a in allies) - boss.hp / boss.max_hp


def expected_damage(b, actor, target, skill):
    c = b.config
    power = actor.attack
    if "attack_buff" in actor.buffs:
        power *= c["attack_buff"]
    if "self_buff" in actor.buffs:
        power *= c["boss_attack_buff"]
    if skill == "magic":
        power = c["magic_power"]
    if actor.id == "boss":
        power *= c[{"attack": "boss_single_power", "area": "boss_area_power",
                    "big": "boss_big_power"}[skill]]
    reduction = c["defense_factor"] if target.defending else 1.0
    if "ward" in target.buffs:
        reduction *= c["ward_factor"]
    damage = max(1, int(max(1, power - target.armor * .5) * reduction * c["damage_scale"]))
    hit = (1 if skill == "big" else c["magic_hit"] if skill == "magic"
           else c["boss_hit"] if actor.id == "boss" else c["attack_hit"])
    return hit * damage


def indicators(b):
    allies = [a for key, a in b.actors.items() if key != "boss" and a.alive]
    boss = b.actors["boss"]
    fire = {}
    for a in allies:
        values = [expected_damage(b, a, boss, "attack")]
        if a.id == "mage" and a.mp >= b.config["magic_cost"]:
            values.append(expected_damage(b, a, boss, "magic"))
        fire[a.id] = max(values)
    if b.charged:
        boss_fire = sum(expected_damage(b, boss, a, "big") for a in allies)
    else:
        single = sum(expected_damage(b, boss, a, "attack") for a in allies) / len(allies)
        area = sum(expected_damage(b, boss, a, "area") for a in allies)
        boss_fire = max(single, area)
    ally_fire = sum(fire.values())
    ltd = sum(math.sqrt(a.hp) * fire[a.id] for a in allies) - math.sqrt(boss.hp) * boss_fire
    t_win = boss.hp / ally_fire
    t_loss = sum(a.hp for a in allies) / boss_fire
    return {"hp": hp_balance(b), "ltd2": ltd,
            "time": (t_loss - t_win) / (t_loss + t_win),
            "t_win": t_win, "t_loss": t_loss,
            "ally_fire": ally_fire, "boss_fire": boss_fire}


def verify_engine(config):
    """Meaningful parity check: logging optimization must not affect trajectories."""
    for seed in range(81200, 81212):
        normal, quiet = Battle(config, seed), QuietBattle(config, seed)
        while not normal.outcome() and normal.turn < config["max_turns"]:
            normal.step()
            quiet.step()
            assert state(normal) == state(quiet), (seed, normal.turn)
            assert normal.rng.getstate() == quiet.rng.getstate()
        assert normal.outcome() == quiet.outcome()
    probe = QuietBattle(config, 12)
    probe.step()
    saved = state(probe)
    one, two = restore(saved, 91, config), restore(saved, 91, config)
    one.step()
    two.step()
    assert state(one) == state(two)
    assert state(probe) == saved
    other = restore(saved, 92, config)
    assert one.rng.getstate() != other.rng.getstate()
    # Exact one-action expectation check against the unmodified engine, including AoE.
    for actor, skill, target in [("warrior", "attack", "boss"), ("mage", "magic", "boss"),
                                ("boss", "area", None), ("boss", "big", None)]:
        from RPG_1013 import Action
        sample = QuietBattle(config, 3)
        if skill == "big":
            sample.charged = True
        sample.actors["warrior"].buffs["ward"] = 3
        sample.actors["boss"].buffs["self_buff"] = 3
        targets = ([sample.actors[target]] if target else
                   [a for key, a in sample.actors.items() if key != "boss"])
        expected = [expected_damage(sample, sample.actors[actor], t, skill) for t in targets]
        result = sample.execute(sample.actors[actor], Action(skill, target))
        for e, r in zip(expected, result["results"]):
            if r["hit"]:
                rate = 1 if skill == "big" else config["magic_hit"] if skill == "magic" else (
                    config["boss_hit"] if actor == "boss" else config["attack_hit"])
                assert abs(e - rate * r["damage"]) < 1e-10
    return {"trajectory_parity_battles": 12, "rng_parity": True,
            "restore_reproducible": True, "damage_checks": True}


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def simulate(args, out):
    c = copy.deepcopy(DEFAULT_CONFIG)
    checks = verify_engine(c)
    battle_ids = list(range(args.battles))
    random.Random(args.seed + 111).shuffle(battle_ids)
    train_ids = set(battle_ids[:int(.7 * args.battles)])
    records, sources = [], []
    states_file = out / "sampled_states.jsonl"
    rollouts_file = out / "rollouts.csv"
    fields = ["state_id", "replicate", "seed", "outcome", "remaining_turns", "hp_delta_1",
              "dealt_hp_1", "lost_hp_1", "healed_hp_1"]
    started = time.monotonic()
    with states_file.open("w", encoding="utf-8") as sf, rollouts_file.open("w", newline="", encoding="utf-8-sig") as rf:
        writer = csv.DictWriter(rf, fieldnames=fields)
        writer.writeheader()
        for bid in range(args.battles):
            b = QuietBattle(c, args.seed + bid)
            candidates = []
            while not b.outcome() and b.turn < c["max_turns"]:
                # Boundary AFTER a completed turn, BEFORE next choices; excludes identical initial state.
                if b.turn > 0:
                    candidates.append(state(b))
                b.step()
            sources.append({"battle_id": bid, "seed": args.seed + bid,
                            "split": "train" if bid in train_ids else "test",
                            "outcome": b.outcome() or "truncated", "turns": b.turn,
                            "available_states": len(candidates)})
            rng = random.Random(args.seed + 1_000_000 + bid)
            selected = sorted(rng.sample(range(len(candidates)), min(args.states, len(candidates))))
            for index in selected:
                s = candidates[index]
                sid = len(records)
                base = restore(s, 0, c)
                scores = indicators(base)
                row = {"state_id": sid, "battle_id": bid, "source_seed": args.seed + bid,
                       "split": "train" if bid in train_ids else "test", "elapsed_turns": s["turn"],
                       **scores, "alive": sum(a.alive for k, a in base.actors.items() if k != "boss"),
                       "charged": int(s["charged"]),
                       "priest_alive": int(base.actors["priest"].alive),
                       "priest_mp": base.actors["priest"].mp, "mage_mp": base.actors["mage"].mp}
                sf.write(json.dumps({"state_id": sid, "battle_id": bid, **s}, ensure_ascii=False) + "\n")
                wins, losses, truncated, delta = 0, 0, 0, []
                win_times, loss_times = [], []
                horizons = {f"{event}_{h}": 0 for event in ("win", "loss") for h in (1, 3, 5)}
                for rep in range(args.repeats):
                    # Disjoint from source seeds; identical continuation outcomes used for all scores.
                    seed = args.seed + 10_000_000 + sid * args.repeats + rep
                    trial = restore(s, seed, c)
                    # One full turn with real events to separate damage / recovery, then quiet continuation.
                    trial.events = []
                    trial.step()
                    d = hp_balance(trial) - scores["hp"]
                    delta.append(d)
                    dealt = lost = healed = 0
                    for event in trial.events:
                        for result in event["results"]:
                            if result["target"] == "boss":
                                dealt += result.get("hp_loss", 0)
                            else:
                                lost += result.get("hp_loss", 0)
                                healed += result.get("healing", 0)
                    trial.events = Discard()
                    while not trial.outcome() and trial.turn < c["max_turns"]:
                        trial.step()
                    remaining = trial.turn - s["turn"]
                    outcome = trial.outcome() or "truncated"
                    if outcome == "heroes_win":
                        wins += 1
                        win_times.append(remaining)
                        for h in (1, 3, 5):
                            horizons[f"win_{h}"] += remaining <= h
                    elif outcome == "boss_win":
                        losses += 1
                        loss_times.append(remaining)
                        for h in (1, 3, 5):
                            horizons[f"loss_{h}"] += remaining <= h
                    else:
                        truncated += 1
                    writer.writerow({"state_id": sid, "replicate": rep, "seed": seed,
                                     "outcome": outcome, "remaining_turns": remaining,
                                     "hp_delta_1": d, "dealt_hp_1": dealt,
                                     "lost_hp_1": lost, "healed_hp_1": healed})
                row.update({"repeats": args.repeats, "wins": wins, "losses": losses,
                            "truncated": truncated, "win_rate": wins / args.repeats,
                            "hp_delta_1": sum(delta) / len(delta),
                            "win_turns_conditional": sum(win_times) / len(win_times) if win_times else "",
                            "loss_turns_conditional": sum(loss_times) / len(loss_times) if loss_times else "",
                            **{k: v / args.repeats for k, v in horizons.items()}})
                records.append(row)
            if (bid + 1) % 20 == 0:
                print(f"{bid+1}/{args.battles} source battles; {len(records)} states; "
                      f"{len(records)*args.repeats:,} continuations; {time.monotonic()-started:.1f}s", flush=True)
    write_csv(out / "source_battles.csv", sources)
    write_csv(out / "state_results.csv", records)
    manifest = {"date_jst": "2026-11-10", "arguments": vars(args) | {"out": str(out)},
                "config": c, "engine_sha256": hashlib.sha256(source_path('RPG_1013.py').read_bytes()).hexdigest(),
                "checks": checks, "states": len(records), "continuations": len(records)*args.repeats,
                "seconds": time.monotonic()-started,
                "sampling": "up to 4 nonterminal post-turn boundaries uniformly without replacement per source battle; initial boundary excluded",
                "split": "70/30 random source-battle split, before sampling; no source family spans splits",
                "continuation": "unchanged default hero/boss AI; fresh independent deterministic seed per continuation; original absolute turn-100 cap",
                "power": "maximum currently legal attack expected damage, without HP capping; single boss target averaged uniformly; AoE summed; charge forces big; buffs/armor/hit reflected",
                "limitations": ["fixed AI and one default balance", "current maximum firepower is not actual AI action expectation",
                                "no future MP depletion, healing/revive, action order or future unit losses in scores",
                                "finite 64-trial Monte Carlo labels", "full initial state identical and excluded"]}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def analyze(out):
    plt = plotting_backend()
    import numpy as np
    from matplotlib import font_manager
    font_manager.fontManager.addfont("C:/Windows/Fonts/YuGothM.ttc")
    plt.rcParams.update({"font.family": "Yu Gothic", "font.size": 11,
                         "axes.spines.top": False, "axes.spines.right": False,
                         "axes.unicode_minus": False, "figure.facecolor": "#f5f7fb",
                         "axes.facecolor": "white", "axes.titleweight": "bold"})
    rows = list(csv.DictReader((out / "state_results.csv").open(encoding="utf-8-sig")))
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    # No censoring shortcuts: this experiment's complete-outcome analysis requires zero truncation.
    assert sum(int(r["truncated"]) for r in rows) == 0, "Truncation observed: implement censoring analysis before reporting"
    train = [r for r in rows if r["split"] == "train"]
    test = [r for r in rows if r["split"] == "test"]
    arr = lambda rs, key: np.array([float(r[key]) for r in rs])
    ytrain, y = arr(train, "win_rate"), arr(test, "win_rate")
    groups = np.array([int(r["battle_id"]) for r in test])
    ids = np.unique(groups)
    group_indices = [np.flatnonzero(groups == gid) for gid in ids]
    rng = np.random.default_rng(20261110)
    boot = [np.concatenate([group_indices[i] for i in rng.integers(len(ids), size=len(ids))]) for _ in range(500)]

    def ranks(a):
        order = np.argsort(a, kind="stable")
        result = np.empty(len(a), dtype=float)
        start = 0
        while start < len(a):
            end = start + 1
            while end < len(a) and a[order[end]] == a[order[start]]:
                end += 1
            result[order[start:end]] = (start + end - 1) / 2
            start = end
        return result

    def rho(a, b):
        if np.ptp(a) == 0 or np.ptp(b) == 0:
            return float("nan")
        return float(np.corrcoef(ranks(a), ranks(b))[0, 1])

    def sigmoid(z):
        return 1 / (1 + np.exp(-np.clip(z, -35, 35)))

    def calibration(x):
        center, scale = float(x.mean()), float(x.std()) or 1.
        design = np.column_stack([np.ones(len(x)), (x-center)/scale])
        beta = np.array([math.log(ytrain.mean()/(1-ytrain.mean())), 0.])
        # Fractional binomial logistic likelihood: equal repetitions per state.
        for _ in range(80):
            p = sigmoid(design @ beta)
            w = np.maximum(p*(1-p), 1e-8)
            h = design.T @ (w[:, None]*design) + np.eye(2)*1e-7
            step = np.linalg.solve(h, design.T @ (p-ytrain))
            beta -= step
            if np.max(np.abs(step)) < 1e-9:
                break
        assert beta[1] >= 0, "Negative score direction; inspect before publication"
        return center, scale, beta

    def interval(values):
        return [float(v) for v in np.quantile(values, [.025, .975])]

    delta = arr(test, "hp_delta_1")
    keys, names, colors = ["hp", "ltd2", "time"], ["HP比率差", "LTD2（RPG移植）", "撃破時間差"], ["#3572b0", "#b07812", "#008878"]
    results, predictions, per_errors = {}, {}, {}
    fig, axes = plt.subplots(3, 3, figsize=(18, 17))
    fig.subplots_adjust(left=.075, right=.97, top=.855, bottom=.235, hspace=.57, wspace=.30)
    for col, (key, name, color) in enumerate(zip(keys, names, colors)):
        raw, xtrain = arr(test, key), arr(train, key)
        center, scale, beta = calibration(xtrain)
        p = sigmoid(beta[0] + beta[1]*(raw-center)/scale)
        predictions[key] = p
        brier = (p-y)**2 + y*(1-y)
        per_errors[key] = brier
        metrics = {"win_spearman": rho(raw, y), "hp_delta_spearman": rho(raw, delta),
                   "raw_sign_accuracy": float(np.mean(np.where(raw > 0, y, np.where(raw < 0, 1-y, .5)))),
                   "raw_positive_fraction": float(np.mean(raw > 0)),
                   "calibrated_50pct_score": float(center-scale*beta[0]/beta[1]),
                   "win_3_spearman": rho(raw, arr(test, "win_3")),
                   "loss_3_spearman": rho(raw, arr(test, "loss_3")),
                   "win_5_spearman": rho(raw, arr(test, "win_5")),
                   "loss_5_spearman": rho(raw, arr(test, "loss_5")),
                   "brier": float(brier.mean()), "winrate_mse": float(np.mean((p-y)**2)),
                   "brier_ci": interval([brier[ix].mean() for ix in boot]),
                   "calibration": {"center": center, "scale": scale, "intercept": float(beta[0]), "slope": float(beta[1])}}
        results[key] = metrics
        multiplier = .001 if key == "ltd2" else 1
        x = raw * multiplier
        label = name + ("（÷1,000）" if key == "ltd2" else "")
        edges = np.unique(np.quantile(raw, np.linspace(0, 1, 9)))
        bins = np.searchsorted(edges[1:-1], raw, side="right")

        def binned(ax, values, color, label=None, offset=0.):
            bx, by, lower, upper = [], [], [], []
            for group in np.unique(bins):
                mask = bins == group
                bx.append(float(x[mask].mean()) + offset)
                mean = values[mask].mean()
                by.append(mean)
                means = []
                for ix in boot[:250]:
                    selected = ix[mask[ix]]
                    if len(selected):
                        means.append(values[selected].mean())
                lo, hi = np.quantile(means, [.025, .975])
                lower.append(max(0, mean-lo))
                upper.append(max(0, hi-mean))
            ax.errorbar(bx, by, yerr=[lower, upper], color=color, label=label,
                        marker="o", markersize=5, linewidth=2, capsize=3, zorder=4)

        ax = axes[0, col]
        ax.scatter(x, y, s=10, alpha=.18, color=color, rasterized=True)
        binned(ax, y, color, "実測勝率（8区間）")
        grid = np.linspace(raw.min(), raw.max(), 200)
        ax.plot(grid*multiplier, sigmoid(beta[0] + beta[1]*(grid-center)/scale),
                color="#263348", ls="--", lw=1.5, label="学習対戦での勝率変換")
        ax.set(title=f"{col+1}. {name} → 勝ちやすさ", xlabel=label, ylabel="反復対戦での勝率", ylim=(-.04, 1.04))
        if raw.min() <= 0 <= raw.max():
            ax.axvline(0, lw=.8, color="#8e98a7", ls=":")
        ax.text(.04, .07, f"順位相関 ρ = {metrics['win_spearman']:.3f}\n符号での勝敗正解率 = {metrics['raw_sign_accuracy']:.1%}", transform=ax.transAxes,
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": .85})
        ax.legend(fontsize=8, loc="upper left")
        ax = axes[1, col]
        ax.scatter(x, delta, s=10, alpha=.18, color=color, rasterized=True)
        binned(ax, delta, color)
        ax.axhline(0, lw=1, color="#748196", ls="--")
        ax.set(title=f"{col+4}. 次の1ターンのHP収支", xlabel=label, ylabel="HP比率差の変化（＋：味方側へ改善）")
        ax.text(.04, .08, f"順位相関 ρ = {metrics['hp_delta_spearman']:.3f}", transform=ax.transAxes,
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": .85})
        ax = axes[2, col]
        binned(ax, arr(test, "win_3"), "#008878", "3ターン以内に勝利")
        binned(ax, arr(test, "loss_3"), "#d05a65", "3ターン以内に全滅")
        ax.set(title=f"{col+7}. 決着の近さ（勝利・全滅を分離）", xlabel=label, ylabel="期限内に決着する確率", ylim=(-.04, 1.04))
        ax.legend(fontsize=9, loc="upper left")
        for ax in axes[:, col]:
            ax.grid(alpha=.18, zorder=0)
            ax.tick_params(labelsize=9)
            ax.set_axisbelow(True)

    paired = {}
    for key in keys[1:]:
        improvement = per_errors["hp"] - per_errors[key]
        paired[key] = {"brier_improvement_over_hp": float(improvement.mean()),
                       "ci": interval([improvement[ix].mean() for ix in boot])}
    # Matched-HP descriptive comparison: different source battles, HP difference <= .05,
    # outcome difference >= .10 to avoid comparing near-equal Monte Carlo labels.
    matched = {}
    h = arr(test, "hp")
    i, j = np.triu_indices(len(test), 1)
    keep = (groups[i] != groups[j]) & (np.abs(h[i]-h[j]) <= .05) & (np.abs(y[i]-y[j]) >= .10)
    i, j = i[keep], j[keep]
    for key in keys:
        score = arr(test, key)
        signs = np.sign(score[i]-score[j])*np.sign(y[i]-y[j])
        matched[key] = {"pairs": len(i), "concordance": float(np.mean((signs+1)/2)) if len(i) else None}
    sources = list(csv.DictReader((out / "source_battles.csv").open(encoding="utf-8-sig")))
    ntrain = sum(r["split"] == "train" for r in sources)
    ntest = len(sources)-ntrain
    summary = {"train_states": len(train), "test_states": len(test),
               "train_battles": ntrain, "test_battles": ntest, "metrics": results,
               "paired_brier_improvements": paired, "matched_hp_descriptive": matched,
               "source_wins": sum(r["outcome"] == "heroes_win" for r in sources),
               "source_losses": sum(r["outcome"] == "boss_win" for r in sources),
               "test_mean_win_rate": float(y.mean()), "truncated_continuations": 0,
               "bootstrap": "500 paired source-battle resamples; fitted calibration held fixed",
               "same_hp_analysis": "descriptive dependent pairs, not independent significance evidence"}
    for k in keys:
        for row, p in zip(test, predictions[k]):
            row[f"predicted_win_{k}"] = float(p)
    write_csv(out / "heldout_predictions.csv", test)
    (out / "results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    fig.text(.075, .965, "RPG戦況指標の比較実験", fontsize=26, weight="bold", color="#21344b")
    fig.text(.075, .937, "HPのみで足りるか？　攻撃能力を加えると、勝ちやすさ・短期収支・決着を捉えられるか", fontsize=13, color="#465773")
    fig.text(.075, .903, f"元対戦 {len(sources):,}件  ／  抽出状態 {len(rows):,}件  ／  各状態 {manifest['arguments']['repeats']}回  ／  継続対戦 {manifest['continuations']:,}回", fontsize=12)
    fig.text(.075, .880, f"学習：{ntrain}対戦・{len(train):,}状態　｜　検証：{ntest}対戦・{len(test):,}状態　｜　図はすべて検証対戦のみ・誤差棒は元対戦単位の95%区間", fontsize=11, color="#465773")
    table_ax = fig.add_axes([.075, .128, .895, .079])
    table_ax.axis("off")
    cells = []
    for k, name in zip(keys, names):
        m = results[k]
        lo, hi = m["brier_ci"]
        cells.append([name, f"{m['win_spearman']:.3f}", f"{m['brier']:.4f} [{lo:.4f}, {hi:.4f}]",
                      f"{m['hp_delta_spearman']:.3f}", f"{matched[k]['concordance']:.1%}"])
    table = table_ax.table(cellText=cells, colLabels=["指標", "勝率の順位相関 ↑", "Brier score ↓ [95%区間]", "HP収支の順位相関", "近いHP状態の順位一致 ↑"],
                           cellLoc="center", loc="center", colWidths=[.19, .17, .29, .17, .18])
    table.auto_set_font_size(False)
    table.set_fontsize(10)
    table.scale(1, 1.65)
    for (r, col), cell in table.get_celld().items():
        cell.set_edgecolor("#dde3ec")
        cell.set_facecolor("#e4ebf5" if r == 0 else "white")
    fig.text(.075, .095, "読み方：勝率の順位相関は高いほど良く、Brier scoreは低いほど良い。勝率への変換は3指標とも同じロジスティック回帰。", fontsize=10)
    fig.text(.075, .075, "HP収支＝（味方合計HP/950 − ボスHP/2200）の1ターン変化。近いHP比較：差0.05以内・実測勝率差0.10以上の別対戦状態ペア。", fontsize=10)
    fig.text(.075, .055, "条件：標準設定・固定AI。攻撃能力は現在の最大期待ダメージ。回復・蘇生・将来のMP切れ・行動順を指標には含めない。", fontsize=10)
    fig.text(.075, .035, "限界：64回の反復による推定誤差あり。信頼区間は学習済み変換を固定した元対戦単位の再抽出。人間の感覚・別AIへの妥当性は未検証。", fontsize=10, color="#465773")
    fig.savefig(out / "RPG_20261110_results.png", dpi=170, facecolor=fig.get_facecolor())
    plt.close(fig)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--battles", type=int, default=400)
    parser.add_argument("--states", type=int, default=4)
    parser.add_argument("--repeats", type=int, default=64)
    parser.add_argument("--seed", type=int, default=20261110)
    parser.add_argument("--out", type=Path, default=(PROJECT_ROOT / 'out/2026-11-10/RPG_20261110'))
    parser.add_argument("--plot-only", action="store_true")
    args = parser.parse_args()
    if args.plot_only:
        analyze(args.out)
        return
    if args.battles < 10 or args.states < 1 or args.repeats < 2:
        parser.error("need >=10 source battles, >=1 state, >=2 repeats")
    args.out.mkdir(parents=True, exist_ok=False)
    simulate(args, args.out)
    analyze(args.out)


if __name__ == "__main__":
    main()
