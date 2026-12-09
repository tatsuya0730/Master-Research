"""研究用ボス戦CLI。対戦は標準ライブラリのみ、グラフにはmatplotlibが必要。

例: python archive/2026-10-13/RPG_1013.py --battles 100 --seed 42 --out out/2026-10-13/rpg_1013
未決定のルールはDEFAULT_CONFIGの仮設定。--configでJSON設定を上書きできる。
指標はゲーム状態の記述であり、人間の緊迫さを検証したものではない。
"""
from __future__ import annotations

# Archive import paths; combat and analysis logic are unchanged.
import sys as _archive_sys
from pathlib import Path as _ArchivePath
_archive_sys.path.insert(0, str(_ArchivePath(__file__).resolve().parents[1]))
from _paths import PROJECT_ROOT, source_path, output_path


import argparse
import copy
import csv
import json
import random
from dataclasses import dataclass, field
from pathlib import Path


# 以下はすべて初期実験用の仮設定。
DEFAULT_CONFIG = {
    "max_turns": 100, "alternate_probability": 0.12,
    "attack_hit": 0.92, "magic_hit": 0.95, "boss_hit": 0.9,
    "damage_scale": 1.0, "defense_factor": 0.5,
    "buff_duration": 3, "attack_buff": 1.5, "ward_factor": 0.7,
    "speed_buff": 1.5, "boss_buff_duration": 3, "boss_attack_buff": 1.35,
    "magic_power": 110, "magic_cost": 10,
    "heal_power": 95, "heal_cost": 8, "heal_threshold": 0.55,
    "revive_fraction": 0.25, "revive_cost": 18,
    "boss_single_power": 1.0, "boss_area_power": 0.65,
    "boss_big_power": 1.25,
    "boss_weights": {"attack": 4, "area": 2, "self_buff": 1, "charge": 1},
    "actors": {
        "warrior": {"hp": 300, "mp": 0, "attack": 65, "armor": 22, "speed": 28},
        "mage": {"hp": 190, "mp": 100, "attack": 24, "armor": 10, "speed": 25},
        "priest": {"hp": 220, "mp": 120, "attack": 22, "armor": 14, "speed": 30},
        "support": {"hp": 240, "mp": 90, "attack": 30, "armor": 16, "speed": 35},
        "boss": {"hp": 2200, "mp": 0, "attack": 85, "armor": 18, "speed": 27},
    },
    "support_cost": 6,
    "provisional_rules": {
        "damage": "floor(max(1, power - armor * 0.5) * reductions * damage_scale)",
        "speed_tie": "ターン開始時に抽選した固定順位",
        "revived_action": "開始時に行動を選択した者のみ、未行動なら蘇生後に行動可能",
        "area_hit": "対象ごとに独立判定",
        "big_attack": "次のボス手番に生存味方全員へ必中攻撃",
        "buff_stack": "同種は重複せず、再使用で期間更新。防御と軽減は乗算",
        "victory_check": "各行動終了後に判定",
    },
}


@dataclass
class Actor:
    id: str
    max_hp: int
    max_mp: int
    attack: int
    armor: int
    speed: int
    hp: int
    mp: int
    buffs: dict = field(default_factory=dict)
    defending: bool = False

    @property
    def alive(self):
        return self.hp > 0


@dataclass(frozen=True)
class Action:
    skill: str
    target: str | None = None


class RuleHeroAI:
    def choose(self, battle, actor):
        legal = battle.legal_actions(actor)
        if battle.rng.random() < battle.config["alternate_probability"]:
            return battle.rng.choice(legal)
        if actor.id == "priest":
            revives = [a for a in legal if a.skill == "revive"]
            if revives:
                return revives[0]
            heals = [a for a in legal if a.skill == "heal"]
            if heals:
                best = min(heals, key=lambda a: battle.actors[a.target].hp / battle.actors[a.target].max_hp)
                target = battle.actors[best.target]
                if target.hp / target.max_hp < battle.config["heal_threshold"]:
                    return best
        if actor.id == "mage":
            magic = [a for a in legal if a.skill == "magic"]
            if magic:
                return magic[0]
        if actor.id == "support":
            preferred = [Action("attack_buff", "warrior"), Action("ward", "priest"),
                         Action("speed_buff", "mage")]
            for action in preferred:
                if action in legal and action.skill not in battle.actors[action.target].buffs:
                    return action
        return Action("attack", "boss")


class RandomBossAI:
    def choose(self, battle, actor):
        legal = battle.legal_actions(actor)
        skills = sorted({a.skill for a in legal})
        weights = [battle.config["boss_weights"].get(skill, 1) for skill in skills]
        skill = battle.rng.choices(skills, weights=weights)[0]
        return battle.rng.choice([a for a in legal if a.skill == skill])


class Battle:
    """AIはchoose(battle, actor)で合法Actionを返す。clone()で仮想対戦可能。"""
    def __init__(self, config, seed, hero_ai=None, boss_ai=None):
        self.config = copy.deepcopy(config)
        self.rng = random.Random(seed)
        self.seed = seed
        self.hero_ai = hero_ai or RuleHeroAI()
        self.boss_ai = boss_ai or RandomBossAI()
        self.actors = {name: Actor(name, p["hp"], p["mp"], p["attack"],
                                  p["armor"], p["speed"], p["hp"], p["mp"])
                       for name, p in config["actors"].items()}
        self.turn = 0
        self.charged = False
        self.events = []
        self.snapshots = []

    def clone(self):
        return copy.deepcopy(self)

    def snapshot(self, phase):
        return {"turn": self.turn, "phase": phase, "charged": self.charged,
                "actors": {key: {"hp": a.hp, "max_hp": a.max_hp, "mp": a.mp,
                                    "max_mp": a.max_mp, "alive": a.alive,
                                    "buffs": copy.deepcopy(a.buffs),
                                    "defending": a.defending,
                                    "effective_speed": self.speed(a)}
                           for key, a in self.actors.items()}}

    def speed(self, actor):
        return actor.speed * (self.config["speed_buff"] if "speed_buff" in actor.buffs else 1)

    def legal_actions(self, actor):
        if not actor.alive:
            return []
        allies = [a for a in self.actors.values() if a.id != "boss"]
        if actor.id == "boss":
            if self.charged:
                return [Action("big")]
            return ([Action("attack", a.id) for a in allies if a.alive]
                    + [Action("area"), Action("self_buff"), Action("charge")])
        actions = [Action("attack", "boss"), Action("defend")]
        if actor.id == "mage" and actor.mp >= self.config["magic_cost"]:
            actions.append(Action("magic", "boss"))
        if actor.id == "priest":
            if actor.mp >= self.config["heal_cost"]:
                actions.extend(Action("heal", a.id) for a in allies if a.alive and a.hp < a.max_hp)
            if actor.mp >= self.config["revive_cost"]:
                actions.extend(Action("revive", a.id) for a in allies if not a.alive)
        if actor.id == "support" and actor.mp >= self.config["support_cost"]:
            actions.extend(Action(skill, a.id) for skill in ("attack_buff", "ward", "speed_buff")
                           for a in allies if a.alive)
        return actions

    def choose(self, actor):
        ai = self.boss_ai if actor.id == "boss" else self.hero_ai
        action = ai.choose(self, actor)
        if action not in self.legal_actions(actor):
            raise ValueError(f"AI returned illegal action: {actor.id}: {action}")
        return action

    def execute(self, actor, action):
        if action not in self.legal_actions(actor):
            raise ValueError("Illegal action")
        c = self.config
        skill = action.skill
        results = []
        cost = {"magic": c["magic_cost"], "heal": c["heal_cost"],
                "revive": c["revive_cost"], "attack_buff": c["support_cost"],
                "ward": c["support_cost"], "speed_buff": c["support_cost"]}.get(skill, 0)
        actor.mp -= cost
        if skill == "defend":
            actor.defending = True
        elif skill == "charge":
            self.charged = True
        elif skill == "self_buff":
            actor.buffs[skill] = self.turn + c["boss_buff_duration"] - 1
        elif skill in ("attack_buff", "ward", "speed_buff"):
            self.actors[action.target].buffs[skill] = self.turn + c["buff_duration"] - 1
        elif skill in ("heal", "revive"):
            target = self.actors[action.target]
            before = target.hp
            target.hp = (min(target.max_hp, target.hp + c["heal_power"]) if skill == "heal"
                         else max(1, int(target.max_hp * c["revive_fraction"])))
            results.append({"target": target.id, "hit": True, "healing": target.hp - before,
                            "revived": skill == "revive"})
        else:
            targets = ([a for a in self.actors.values() if a.id != "boss" and a.alive]
                       if skill in ("area", "big") else [self.actors[action.target]])
            if skill == "big":
                self.charged = False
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
            hit_rate = (1 if skill == "big" else c["magic_hit"] if skill == "magic"
                        else c["boss_hit"] if actor.id == "boss" else c["attack_hit"])
            for target in targets:
                hit = skill == "big" or self.rng.random() < hit_rate
                reduction = c["defense_factor"] if target.defending else 1
                if "ward" in target.buffs:
                    reduction *= c["ward_factor"]
                damage = max(1, int(max(1, power - target.armor * 0.5)
                                    * reduction * c["damage_scale"])) if hit else 0
                before = target.hp
                target.hp = max(0, target.hp - damage)
                results.append({"target": target.id, "hit": hit, "damage": damage,
                                "hp_loss": before - target.hp, "knocked_out": before > 0 and not target.alive})
        return {"mp_cost": cost, "results": results}

    def outcome(self):
        if not self.actors["boss"].alive:
            return "heroes_win"
        if not any(a.alive for a in self.actors.values() if a.id != "boss"):
            return "boss_win"
        return None

    def step(self):
        self.turn += 1
        self.snapshots.append(self.snapshot("start"))
        choices = {a.id: self.choose(a) for a in self.actors.values() if a.alive}
        tie_order = list(choices)
        self.rng.shuffle(tie_order)
        ties = {key: index for index, key in enumerate(tie_order)}
        acted = set()
        while not self.outcome():
            pending = [self.actors[key] for key in choices
                       if key not in acted and self.actors[key].alive]
            if not pending:
                break
            actor = min(pending, key=lambda a: (-self.speed(a), ties[a.id]))
            selected = choices[actor.id]
            action = selected if selected in self.legal_actions(actor) else self.choose(actor)
            before = self.snapshot("before_action")
            result = self.execute(actor, action)
            acted.add(actor.id)
            self.events.append({"turn": self.turn, "order": len(acted), "actor": actor.id,
                                "selected": vars(selected), "executed": vars(action),
                                "reselected": selected != action, **result,
                                "before": before, "after": self.snapshot("after_action")})
        for actor in self.actors.values():
            actor.defending = False
            actor.buffs = {key: end for key, end in actor.buffs.items() if end > self.turn}
        self.snapshots.append(self.snapshot("end"))

    def run(self):
        while not self.outcome() and self.turn < self.config["max_turns"]:
            self.step()
        return {"seed": self.seed, "config": self.config,
                "hero_ai": type(self.hero_ai).__name__, "boss_ai": type(self.boss_ai).__name__,
                "outcome": self.outcome() or "truncated", "turns": self.turn,
                "truncated": self.outcome() is None,
                "snapshots": self.snapshots, "events": self.events}


def state_metrics(snapshot):
    """複数の候補信号を保存。緊迫さ・盛り上がりの推定値ではない。"""
    allies = [a for key, a in snapshot["actors"].items() if key != "boss"]
    boss = snapshot["actors"]["boss"]
    hp = sum(a["hp"] for a in allies) / sum(a["max_hp"] for a in allies)
    mp = sum(a["mp"] for a in allies) / sum(a["max_mp"] for a in allies)
    return {"turn": snapshot["turn"], "party_hp_ratio": hp, "party_mp_ratio": mp,
            "alive_count": sum(a["alive"] for a in allies),
            "boss_hp_ratio": boss["hp"] / boss["max_hp"],
            "hp_balance": hp - boss["hp"] / boss["max_hp"],
            "active_party_buffs": sum(len(a["buffs"]) for a in allies),
            "boss_charged": int(snapshot["charged"])}


def merge_config(base, overrides):
    for key, value in overrides.items():
        if key not in base:
            raise ValueError(f"Unknown configuration key: {key}")
        if isinstance(base[key], dict) and isinstance(value, dict):
            merge_config(base[key], value)
        else:
            base[key] = value
    return base


def validate_config(c):
    for key in ("alternate_probability", "attack_hit", "magic_hit", "boss_hit",
                "heal_threshold", "revive_fraction", "defense_factor", "ward_factor"):
        if not 0 <= c[key] <= 1:
            raise ValueError(f"{key} must be between 0 and 1")
    for key in ("max_turns", "buff_duration", "boss_buff_duration"):
        if not isinstance(c[key], int) or c[key] < 1:
            raise ValueError(f"{key} must be a positive integer")
    for key, value in c.items():
        if isinstance(value, (int, float)) and value < 0:
            raise ValueError(f"{key} must be nonnegative")
    for name, actor in c["actors"].items():
        for key, value in actor.items():
            if not isinstance(value, int) or value < (1 if key == "hp" else 0):
                raise ValueError(f"Invalid actor parameter: {name}.{key}")
    if sum(a["mp"] for key, a in c["actors"].items() if key != "boss") == 0:
        raise ValueError("Party maximum MP must be positive for MP metrics")
    if any(v < 0 for v in c["boss_weights"].values()) or sum(c["boss_weights"].values()) <= 0:
        raise ValueError("Boss weights must be nonnegative with a positive sum")


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def plotting_backend():
    import sys
    local_dependencies = PROJECT_ROOT / ".rpg_plot_dependencies"
    if (sys.version_info[:2] == (3, 12) and sys.platform == "win32"
            and local_dependencies.is_dir() and str(local_dependencies) not in sys.path):
        sys.path.insert(0, str(local_dependencies))
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise RuntimeError("Graph output requires matplotlib; use a Python environment with matplotlib installed") from exc
    return plt


def plot_battle(record, path):
    """元ログから描画する。人間の緊迫さを表す曲線ではない。"""
    plt = plotting_backend()
    snapshots = [s for s in record["snapshots"] if s["phase"] == "end"]
    # 戦闘開始前の状態をターン0として含める。
    initial = copy.deepcopy(record["snapshots"][0])
    initial["turn"] = 0
    snapshots.insert(0, initial)
    turns = [s["turn"] for s in snapshots]
    metrics = [state_metrics(s) for s in snapshots]
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), sharex=True)
    try:
        for key, label in (("party_hp_ratio", "Party HP"), ("boss_hp_ratio", "Boss HP")):
            axes[0, 0].plot(turns, [m[key] for m in metrics], marker="o", markersize=3, label=label)
        axes[0, 0].set_title("Party and boss HP")
        axes[0, 0].set_ylabel("HP ratio")
        for name in initial["actors"]:
            if name == "boss":
                continue
            actors = [s["actors"][name] for s in snapshots]
            axes[0, 1].plot(turns, [a["hp"] / a["max_hp"] for a in actors], label=name)
            if actors[0]["max_mp"] > 0:
                axes[1, 0].plot(turns, [a["mp"] / a["max_mp"] for a in actors], label=name)
        axes[0, 1].set_title("Individual HP")
        axes[0, 1].set_ylabel("HP ratio")
        axes[1, 0].set_title("Individual MP")
        axes[1, 0].set_ylabel("MP ratio")
        axes[1, 1].step(turns, [m["alive_count"] for m in metrics], where="post", label="Living allies")
        axes[1, 1].set_title("Living allies (turn end)")
        axes[1, 1].set_ylabel("Count")
        count = len(initial["actors"]) - 1
        axes[1, 1].set_ylim(-0.2, count + 0.2)
        axes[1, 1].set_yticks(range(count + 1))
        from matplotlib.ticker import MaxNLocator
        for ax in axes.flat:
            ax.set_xlabel("Turn")
            ax.xaxis.set_major_locator(MaxNLocator(integer=True))
            ax.grid(alpha=0.25)
            ax.legend(loc="best")
        for ax in (axes[0, 0], axes[0, 1], axes[1, 0]):
            ax.set_ylim(-0.03, 1.03)
        fig.suptitle(f"Battle {record['battle_id']} | seed {record['seed']} | {record['outcome']}\n"
                     "Game-state measurements; not validated psychological tension")
        fig.tight_layout(rect=(0, 0, 1, 0.93))
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, dpi=160)
    finally:
        plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--battles", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=(PROJECT_ROOT / 'out/2026-10-13/rpg_1013'))
    parser.add_argument("--config", type=Path, help="仮設定を上書きするJSON")
    parser.add_argument("--dump-config", type=Path, help="初期設定を書き出して終了")
    parser.add_argument("--verbose", action="store_true", help="各対戦のターン終了状態を表示")
    parser.add_argument("--plot", action="store_true", help="各対戦のPNGグラフも保存（matplotlibが必要）")
    parser.add_argument("--plot-only", type=Path, help="指定フォルダの既存JSONログからPNGを生成して終了")
    parser.add_argument("--analyze-only", type=Path, help="既存ログから60候補の相関・候補曲線を出力")
    parser.add_argument("--analysis-out", type=Path, help="分析結果の保存先")
    parser.add_argument("--danger-hp", type=float, default=.3, help="危険状態のHP閾値（仮設定）")
    parser.add_argument("--safe-hp", type=float, default=.5, help="回復判定のHP閾値（仮設定）")
    parser.add_argument("--ko-horizon", type=int, default=2)
    parser.add_argument("--recovery-horizon", type=int, default=3)
    parser.add_argument("--bootstrap", type=int, default=200, help="対戦単位の再抽出回数")
    args = parser.parse_args()
    if args.analyze_only:
        if not 0 <= args.danger_hp < args.safe_hp <= 1:
            parser.error("Require 0 <= danger-hp < safe-hp <= 1")
        if min(args.ko_horizon,args.recovery_horizon)<1 or args.bootstrap<0:
            parser.error("Horizons must be positive and bootstrap nonnegative")
        from RPG_1013_analysis import analyze_logs
        analyze_logs(args.analyze_only,args.analysis_out,args.danger_hp,args.safe_hp,
                     args.ko_horizon,args.recovery_horizon,args.bootstrap)
        return
    if args.dump_config:
        args.dump_config.parent.mkdir(parents=True, exist_ok=True)
        args.dump_config.write_text(json.dumps(DEFAULT_CONFIG, ensure_ascii=False, indent=2), encoding="utf-8")
        return
    if args.plot or args.plot_only:
        try:
            plotting_backend()
        except RuntimeError as exc:
            parser.error(str(exc))
    if args.plot_only:
        logs = sorted(args.plot_only.glob("battle_*.json"))
        if not logs:
            parser.error("No battle JSON logs found in --plot-only directory")
        for log in logs:
            plot_battle(json.loads(log.read_text(encoding="utf-8")),
                        args.plot_only / "graphs" / f"{log.stem}.png")
        print(f"Graphs={len(logs)}, directory={(args.plot_only / 'graphs').resolve()}")
        return
    if args.battles < 1:
        parser.error("--battles must be positive")
    config = copy.deepcopy(DEFAULT_CONFIG)
    if args.config:
        merge_config(config, json.loads(args.config.read_text(encoding="utf-8-sig")))
    validate_config(config)
    args.out.mkdir(parents=True, exist_ok=True)
    summaries = []
    # 既存ログを上書きしない。別の出力先を指定して再実行する。
    targets = [args.out / f"battle_{index:06d}.json" for index in range(args.battles)]
    targets += [args.out / "summary.csv", args.out / "curves.csv"]
    if args.plot:
        targets += [args.out / "graphs" / f"battle_{index:06d}.png" for index in range(args.battles)]
    if any(path.exists() for path in targets):
        parser.error("Output files already exist; choose another --out directory")
    with (args.out / "curves.csv").open("w", newline="", encoding="utf-8-sig") as curve_stream:
        curve_writer = None
        for index in range(args.battles):
            record = Battle(config, args.seed + index).run()
            record["battle_id"] = index
            if args.plot:
                plot_battle(record, args.out / "graphs" / f"battle_{index:06d}.png")
            (args.out / f"battle_{index:06d}.json").write_text(
                json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            summaries.append({"battle_id": index, "seed": record["seed"],
                              "outcome": record["outcome"], "turns": record["turns"],
                              "truncated": record["truncated"]})
            for snapshot in record["snapshots"]:
                if snapshot["phase"] != "end":
                    continue
                row = {"battle_id": index, **state_metrics(snapshot)}
                if curve_writer is None:
                    curve_writer = csv.DictWriter(curve_stream, fieldnames=list(row))
                    curve_writer.writeheader()
                curve_writer.writerow(row)
                if args.verbose:
                    print(f"battle={index} turn={snapshot['turn']} "
                          + " ".join(f"{key}:HP{a['hp']}/MP{a['mp']}" for key, a in snapshot["actors"].items()))
    write_csv(args.out / "summary.csv", summaries)
    counts = {outcome: sum(r["outcome"] == outcome for r in summaries)
              for outcome in ("heroes_win", "boss_win", "truncated")}
    print(f"Battles={args.battles}, results={counts}, mean turns="
          f"{sum(r['turns'] for r in summaries) / args.battles:.2f}, logs={args.out.resolve()}")


if __name__ == "__main__":
    main()
