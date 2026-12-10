"""Background learning jobs for immutable experiment environments (no Tk imports)."""
from datetime import datetime
import json
from pathlib import Path

from auto_battle import ExperimentCancelled, evaluate
from train_rl import training_settings, train_player, train_boss, seed_start
from dragon_ai import FixedCycleAI
from rl_dragon import QLearningDragon


def learning_worker(preferences, environment, job, player_model, folder, events, cancel):
    try:
        if cancel.is_set():
            raise ExperimentCancelled()
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=False)
        config = training_settings(preferences['training'])
        config['seed'] = preferences['seed']
        config['opponent_policies'] = list(preferences['policies'])
        config = training_settings(config)
        manifest = dict(schema_version=1, job=job, started_at=datetime.now().isoformat(),
                        environment=environment, settings=environment['settings'],
                        training=config, launcher=preferences,
                        frozen_player_model_id=player_model.model_id if player_model else None)
        (folder / 'experiment.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        model_path = folder / ('player_q.json' if job == 'player' else 'boss_q.json')
        episodes = config['player_episodes' if job == 'player' else 'boss_episodes']
        eval_count = config['eval_battles']
        evaluation_total = eval_count if job == 'player' else eval_count * len(config['opponent_policies']) * 2
        total = episodes + evaluation_total
        kwargs = dict(progress=lambda *a, **kw: None, cancel_event=cancel,
                      on_progress=lambda done, _, label: events.put(('progress', done, total, label)))
        if job == 'player':
            model, curve = train_player(environment['settings'], config, model_path, **kwargs)
        elif job == 'boss':
            model, curve = train_boss(environment['settings'], config, player_model, model_path, **kwargs)
        else:
            raise ValueError('Unknown training job')
        if cancel.is_set():
            raise ExperimentCancelled()
        model.training.update(environment_id=environment['environment_id'],
                              environment_name=environment['name'],
                              environment_version=environment['version'],
                              rules_version=environment['rules_version'])
        model.save(model_path)
        evaluations = {}
        completed = episodes
        comparisons = ([('fixed_cycle', FixedCycleAI)] if job == 'player' else
                       [('fixed_cycle', FixedCycleAI), ('learned_boss', lambda: QLearningDragon(model))])
        for name, factory in comparisons:
            policies = ('q_learning',) if job == 'player' else config['opponent_policies']
            offset = completed
            evaluations[name] = evaluate(count=eval_count, seed=seed_start(config, 'test'),
                policies=policies, settings=environment['settings'], dragon_ai_factory=factory,
                player_model=model if job == 'player' else player_model, cancel_event=cancel,
                log_dir=folder / 'evaluation' / name / 'battles' if preferences['detailed_logs'] else None,
                on_progress=lambda done, _, policy, offset=offset, name=name:
                    events.put(('progress', offset + done, total,
                                '学習後の評価：' + ('固定ボス' if name == 'fixed_cycle' else '学習済みボス'))))
            completed += eval_count * len(policies)
        if cancel.is_set():
            raise ExperimentCancelled()
        (folder / 'results.json').write_text(json.dumps(dict(environment=environment, evaluation=evaluations),
                                                       ensure_ascii=False, indent=2), encoding='utf-8')
        report = dict(schema_version=1, job=job, environment=environment,
                      settings=environment['settings'], training_config=config,
                      episodes_attempted=config['player_episodes' if job == 'player' else 'boss_episodes'],
                      selected_episode=model.training['episodes'], curve=curve,
                      opponent_episode_counts=curve[-1]['opponent_counts'] if job == 'boss' else None,
                      model_path=str(model_path.resolve()), model_id=model.model_id,
                      frozen_player_model_id=player_model.model_id if player_model else None)
        report['evaluation'] = evaluations
        report['evaluation_seed_start'] = seed_start(config, 'test')
        path = folder / 'training_report.json'
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        events.put(('trained', report, str(path)))
    except ExperimentCancelled:
        events.put(('cancelled',))
    except Exception as exc:
        events.put(('error', str(exc)))
