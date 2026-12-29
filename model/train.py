"""Fit the final draft win-probability model and save its inference state."""
from __future__ import annotations

import json
import pathlib
from collections import defaultdict, deque
from datetime import timedelta

import duckdb
import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

try:
    from .features import COMFORT_DAYS, DB, ELO_K, ELO_START, build, load
except ImportError:
    from features import COMFORT_DAYS, DB, ELO_K, ELO_START, build, load


FEATURES = ["elo_diff", "champ_strength_diff", "pocket_diff"]
BOOTSTRAP_REPLICATES = 200
BOOTSTRAP_SEED = 7
ARTIFACT_PATH = pathlib.Path(__file__).resolve().parent.parent / ".cache" / "winprob.joblib"


def _fit(train):
    model = make_pipeline(StandardScaler(), LogisticRegression(C=0.05, max_iter=1000))
    model.fit(train[FEATURES], train["blue_won"])
    return model


def _raw_parameters(model) -> tuple[np.ndarray, float]:
    scaler = model.named_steps["standardscaler"]
    classifier = model.named_steps["logisticregression"]
    coefficients = classifier.coef_[0] / scaler.scale_
    intercept = float(classifier.intercept_[0] - np.dot(coefficients, scaler.mean_))
    return coefficients, intercept


def _replay_state(con) -> dict:
    games, picks = load(con)
    picks_by_game = {game_id: group for game_id, group in picks.groupby("game_id")}
    elo = defaultdict(lambda: ELO_START)
    team_game_ids = defaultdict(list)
    champion_games = defaultdict(int)
    champion_wins = defaultdict(int)
    champion_game_ids = defaultdict(list)
    player_history = defaultdict(deque)
    pocket_picks = 0
    observed_picks = 0
    latest = None

    for game in games.itertuples(index=False):
        game_picks = picks_by_game.get(game.game_id)
        if game_picks is None or len(game_picks) < 10:
            continue

        played_at = game.scheduled_start
        latest = played_at
        for team_id in (game.blue_team_id, game.red_team_id):
            team_game_ids[team_id].append(str(game.game_id))

        for pick in game_picks.itertuples(index=False):
            history = player_history[pick.player_id]
            while history and (played_at - history[0][0]).days > COMFORT_DAYS:
                history.popleft()
            prior_count = sum(1 for _, champion, _ in history if champion == pick.champion)
            pocket_picks += int(prior_count <= 1)
            observed_picks += 1

        blue_elo, red_elo = elo[game.blue_team_id], elo[game.red_team_id]
        expected_blue = 1 / (1 + 10 ** ((red_elo - blue_elo) / 400))
        blue_won = int(game.winner_team_id == game.blue_team_id)
        elo[game.blue_team_id] = blue_elo + ELO_K * (blue_won - expected_blue)
        elo[game.red_team_id] = red_elo - ELO_K * (blue_won - expected_blue)

        for pick in game_picks.itertuples(index=False):
            champion_games[pick.champion] += 1
            champion_wins[pick.champion] += int(bool(pick.won))
            champion_game_ids[pick.champion].append(str(game.game_id))
            player_history[pick.player_id].append(
                (played_at, pick.champion, str(game.game_id))
            )

    if latest is None:
        raise ValueError("No games with ten picks were found; cannot build model state.")

    histories = {}
    for player_id, entries in player_history.items():
        recent = [
            entry for entry in entries
            if (latest - entry[0]).days <= COMFORT_DAYS
        ]
        if not recent or player_id is None:
            continue
        champion_history = defaultdict(lambda: {"count": 0, "game_ids": []})
        for _, champion, game_id in recent:
            champion_history[champion]["count"] += 1
            champion_history[champion]["game_ids"].append(game_id)
        histories[str(player_id)] = dict(champion_history)

    return {
        "elo": {str(team_id): float(value) for team_id, value in elo.items()},
        "team_game_ids": {str(team_id): ids for team_id, ids in team_game_ids.items()},
        "champion_counts": {
            champion: {
                "games": count,
                "wins": champion_wins[champion],
                "game_ids": champion_game_ids[champion],
            }
            for champion, count in champion_games.items()
        },
        "player_histories": histories,
        "league_pocket_share": pocket_picks / observed_picks if observed_picks else 0.0,
        "history_window": {
            "days": COMFORT_DAYS,
            "start": (latest - timedelta(days=COMFORT_DAYS)).isoformat(),
            "end": latest.isoformat(),
        },
    }


def train_model(
    con=None,
    artifact_path: pathlib.Path | str = ARTIFACT_PATH,
    n_bootstrap: int = BOOTSTRAP_REPLICATES,
    seed: int = BOOTSTRAP_SEED,
) -> dict:
    if n_bootstrap < 1:
        raise ValueError("n_bootstrap must be at least one.")
    owns_connection = con is None
    connection = con or duckdb.connect(str(DB), read_only=True)
    try:
        training = build(connection)
        if training.empty or training["blue_won"].nunique() != 2:
            raise ValueError("Training needs eligible games with both blue wins and losses.")

        model = _fit(training)
        coefficients, intercept = _raw_parameters(model)
        rng = np.random.default_rng(seed)
        bootstrap_coefficients = []
        bootstrap_intercepts = []
        attempts = 0
        while len(bootstrap_coefficients) < n_bootstrap:
            attempts += 1
            if attempts > n_bootstrap * 100:
                raise ValueError("Could not draw enough bootstrap samples containing both outcomes.")
            indices = rng.integers(0, len(training), len(training))
            sample = training.iloc[indices]
            if sample["blue_won"].nunique() != 2:
                continue
            bootstrap_model = _fit(sample)
            sample_coefficients, sample_intercept = _raw_parameters(bootstrap_model)
            bootstrap_coefficients.append(sample_coefficients)
            bootstrap_intercepts.append(sample_intercept)

        state = _replay_state(connection)
        starts = training["scheduled_start"].min()
        ends = training["scheduled_start"].max()
        artifact = {
            "model": model,
            "feature_names": FEATURES,
            "coefficients": coefficients,
            "intercept": intercept,
            "bootstrap_coefficients": np.asarray(bootstrap_coefficients),
            "bootstrap_intercepts": np.asarray(bootstrap_intercepts),
            "bootstrap_replicates": n_bootstrap,
            "sample_size": int(len(training)),
            "training_game_ids": training["game_id"].astype(str).tolist(),
            "window": {"days": "all", "start": starts.isoformat(), "end": ends.isoformat()},
            **state,
        }
        path = pathlib.Path(artifact_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(artifact, path)
        return artifact
    finally:
        if owns_connection:
            connection.close()


def main() -> None:
    artifact = train_model()
    print(json.dumps({
        "artifact": str(ARTIFACT_PATH),
        "sample_size": artifact["sample_size"],
        "bootstrap_replicates": artifact["bootstrap_replicates"],
        "window": artifact["window"],
    }, indent=2))


if __name__ == "__main__":
    main()