"""Draft win-probability estimates from the trained model artifact."""
from __future__ import annotations

import math
import pathlib

import joblib
import numpy as np
from fastapi import HTTPException
from pydantic import BaseModel, Field

from api.insights import get_player_pools, get_window
from model.features import CHAMP_PRIOR_GAMES, COMFORT_DAYS


MODEL_PATH = pathlib.Path(__file__).resolve().parent.parent / ".cache" / "winprob.joblib"
FEATURES = ("elo_diff", "champ_strength_diff", "pocket_diff")


class DraftPick(BaseModel):
    team_id: str
    role: str = Field(min_length=1, max_length=32)
    champion: str = Field(min_length=1, max_length=80)


class WinProbabilityRequest(BaseModel):
    blue_team_id: str
    red_team_id: str
    picks: list[DraftPick] = Field(default_factory=list)


def _probability(coefficients, intercept: float, values: dict[str, float]) -> float:
    score = float(intercept + sum(
        float(coefficient) * values[name]
        for coefficient, name in zip(coefficients, FEATURES)
    ))
    if score >= 0:
        return 1.0 / (1.0 + math.exp(-score))
    exp_score = math.exp(score)
    return exp_score / (1.0 + exp_score)


def _champion_record(artifact: dict, champion: str) -> dict:
    records = artifact["champion_counts"]
    if champion in records:
        return records[champion]
    folded = champion.casefold()
    return next(
        (
            record for name, record in records.items()
            if isinstance(name, str) and name.casefold() == folded
        ),
        {"games": 0, "wins": 0, "game_ids": []},
    )


def _champion_strength(record: dict) -> float:
    games = int(record.get("games", 0))
    wins = int(record.get("wins", 0))
    win_rate = (wins + 0.5 * CHAMP_PRIOR_GAMES) / (games + CHAMP_PRIOR_GAMES)
    return math.log(win_rate / (1.0 - win_rate))


def _rosters(con, team_ids: list[str], window: dict) -> dict[str, dict[str, list[dict]]]:
    result = {}
    for team_id in team_ids:
        roles = {}
        for player in get_player_pools(con, team_id, window["game_ids"]):
            role = player.get("role")
            if player.get("current") and isinstance(role, str) and role.strip():
                roles.setdefault(role.strip().casefold(), []).append(player)
        result[team_id] = roles
    return result


def _history_for_pick(artifact: dict, player: dict | None, champion: str) -> tuple[bool | None, int, list[str]]:
    if player is None:
        return None, 0, []
    player_id = str(player["player_id"])
    history = artifact["player_histories"].get(player_id)
    if history is None:
        return None, 0, []
    folded = champion.casefold()
    champion_history = next(
        (
            value for name, value in history.items()
            if isinstance(name, str) and name.casefold() == folded
        ),
        {"count": 0, "game_ids": []},
    )
    evidence_ids = sorted({
        game_id
        for value in history.values()
        for game_id in value.get("game_ids", [])
    })
    return int(champion_history["count"]) <= 1, len(evidence_ids), evidence_ids


def _load_artifact() -> dict:
    try:
        return joblib.load(MODEL_PATH)
    except FileNotFoundError as error:
        raise HTTPException(
            status_code=503,
            detail="The win-chance estimate is not trained yet. Run python model\\train.py first.",
        ) from error


def estimate_winprob(con, payload: dict | WinProbabilityRequest, artifact: dict | None = None) -> dict:
    if isinstance(payload, WinProbabilityRequest):
        payload = payload.dict()
    blue_team_id = str(payload.get("blue_team_id", "")).strip()
    red_team_id = str(payload.get("red_team_id", "")).strip()
    if not blue_team_id or not red_team_id:
        raise HTTPException(status_code=422, detail="Both blue_team_id and red_team_id are required.")
    if blue_team_id == red_team_id:
        raise HTTPException(status_code=422, detail="Choose two different teams.")

    artifact = artifact if artifact is not None else _load_artifact()
    elo = artifact["elo"]
    if blue_team_id not in elo or red_team_id not in elo:
        missing = blue_team_id if blue_team_id not in elo else red_team_id
        raise HTTPException(status_code=404, detail=f"Team {missing} was not found in the model data.")

    picks = payload.get("picks", []) or []
    team_ids = {blue_team_id, red_team_id}
    pick_counts = {blue_team_id: 0, red_team_id: 0}
    role_counts = {blue_team_id: {}, red_team_id: {}}
    used_champions = set()
    normalized_picks = []
    for pick in picks:
        team_id = str(pick.get("team_id", "")).strip()
        role = str(pick.get("role", "")).strip()
        champion = str(pick.get("champion", "")).strip()
        if team_id not in team_ids:
            raise HTTPException(status_code=422, detail="Every pick must belong to one of the selected teams.")
        if not role or not champion:
            raise HTTPException(status_code=422, detail="Every pick needs a role and champion.")
        if pick_counts[team_id] >= 5:
            raise HTTPException(status_code=422, detail="Each team can have at most five picks.")
        champion_key = champion.casefold()
        if champion_key in used_champions:
            raise HTTPException(status_code=422, detail="A champion cannot be picked more than once.")
        used_champions.add(champion_key)
        pick_counts[team_id] += 1
        role_key = role.casefold()
        role_counts[team_id][role_key] = role_counts[team_id].get(role_key, 0) + 1
        normalized_picks.append({"team_id": team_id, "role": role, "champion": champion})

    recent_window = get_window(con, COMFORT_DAYS)
    rosters = _rosters(con, [blue_team_id, red_team_id], recent_window)
    average_pocket_share = float(artifact["league_pocket_share"])
    champion_strengths = {blue_team_id: 0.0, red_team_id: 0.0}
    pocket_shares = {blue_team_id: 0.0, red_team_id: 0.0}
    for team_id in team_ids:
        pocket_shares[team_id] = max(0, 5 - pick_counts[team_id]) * average_pocket_share

    contributions = []
    for pick in normalized_picks:
        team_id = pick["team_id"]
        role_key = pick["role"].casefold()
        role_players = rosters[team_id].get(role_key, [])
        player = role_players[0] if len(role_players) == 1 and role_counts[team_id][role_key] == 1 else None
        record = _champion_record(artifact, pick["champion"])
        strength = _champion_strength(record)
        champion_strengths[team_id] += strength
        pocket_pick, player_games, player_game_ids = _history_for_pick(
            artifact, player, pick["champion"]
        )
        pocket_share = (
            float(pocket_pick) if pocket_pick is not None else average_pocket_share
        )
        pocket_shares[team_id] += pocket_share
        side = "blue" if team_id == blue_team_id else "red"
        contributions.append({
            **pick,
            "side": side,
            "player_id": player["player_id"] if player else None,
            "player_name": player["player_name"] if player else None,
            "player_resolved": player is not None,
            "champion_strength": strength,
            "champion_games": int(record.get("games", 0)),
            "champion_wins": int(record.get("wins", 0)),
            "pocket_pick": pocket_pick,
            "pocket_share": pocket_share,
            "n": int(record.get("games", 0)),
            "window": artifact["window"],
            "evidence": {"game_ids": record.get("game_ids", [])},
            "player_evidence": {
                "n": player_games,
                "window": artifact["history_window"],
                "game_ids": player_game_ids,
            },
        })

    feature_values = {
        "elo_diff": (float(elo[blue_team_id]) - float(elo[red_team_id])) / 100.0,
        "champ_strength_diff": champion_strengths[blue_team_id] - champion_strengths[red_team_id],
        "pocket_diff": pocket_shares[blue_team_id] - pocket_shares[red_team_id],
    }
    team_strength_features = {**feature_values, "champ_strength_diff": 0.0, "pocket_diff": 0.0}
    p_blue = _probability(artifact["coefficients"], artifact["intercept"], feature_values)
    team_strength_only = _probability(
        artifact["coefficients"], artifact["intercept"], team_strength_features
    )
    bootstrap_probabilities = [
        _probability(coef, bias, feature_values)
        for coef, bias in zip(
            artifact["bootstrap_coefficients"], artifact["bootstrap_intercepts"]
        )
    ]
    low, high = np.percentile(bootstrap_probabilities, [10, 90])
    team_evidence = {
        team_id: {
            "n": len(artifact["team_game_ids"].get(team_id, [])),
            "window": artifact["window"],
            "game_ids": artifact["team_game_ids"].get(team_id, []),
        }
        for team_id in (blue_team_id, red_team_id)
    }

    return {
        "p_blue": p_blue,
        "interval_80": {"low": float(low), "high": float(high)},
        "team_strength_only": team_strength_only,
        "draft_adjustment": (p_blue - team_strength_only) * 100.0,
        "pick_contributions": contributions,
        "feature_values": feature_values,
        "team_evidence": team_evidence,
        "n": int(artifact["sample_size"]),
        "window": artifact["window"],
        "history_window": artifact["history_window"],
        "evidence": {"game_ids": artifact["training_game_ids"]},
        "bootstrap_replicates": int(artifact["bootstrap_replicates"]),
    }