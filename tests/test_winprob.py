from datetime import datetime, timedelta

import duckdb
import joblib
import pytest
from fastapi import HTTPException

from api.series import _ban_suggestions
from api.winprob import estimate_winprob
from model.train import train_model


@pytest.fixture
def con():
    connection = duckdb.connect(":memory:")
    connection.execute(
        """CREATE TABLE games (
            game_id VARCHAR, series_id VARCHAR, game_number INTEGER,
            scheduled_start TIMESTAMP, patch VARCHAR, event VARCHAR,
            blue_team_id VARCHAR, red_team_id VARCHAR, winner_team_id VARCHAR
        )"""
    )
    connection.execute(
        "CREATE TABLE draft (game_id VARCHAR, seq INTEGER, team_id VARCHAR, champion VARCHAR)"
    )
    connection.execute(
        """CREATE TABLE picks (
            game_id VARCHAR, team_id VARCHAR, team_name VARCHAR,
            player_id VARCHAR, player_name VARCHAR, champion VARCHAR,
            role VARCHAR, won BOOLEAN
        )"""
    )

    game_rows = []
    pick_rows = []
    draft_rows = []
    roles = ["top", "jungle", "mid", "bot", "support"]
    for index in range(24):
        game_id = f"game-{index}"
        played_at = datetime(2026, 1, 1) + timedelta(days=index * 3)
        winner = "blue" if index % 2 == 0 else "red"
        game_rows.append(
            (game_id, f"series-{index}", 1, played_at, "16.1", "fixture",
             "blue", "red", winner)
        )
        draft_rows.append((game_id, 7, "blue" if index % 2 == 0 else "red", "FirstPick"))
        for team_id in ("blue", "red"):
            for role in roles:
                player_id = f"{team_id}-{role}"
                champion = f"{team_id}-{role}-{index % 3}"
                pick_rows.append(
                    (game_id, team_id, f"{team_id.title()} Team", player_id,
                     f"{team_id.title()} {role}", champion, role, winner == team_id)
                )

    connection.executemany("INSERT INTO games VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", game_rows)
    connection.executemany("INSERT INTO draft VALUES (?, ?, ?, ?)", draft_rows)
    connection.executemany("INSERT INTO picks VALUES (?, ?, ?, ?, ?, ?, ?, ?)", pick_rows)
    yield connection
    connection.close()


@pytest.fixture
def artifact(con, tmp_path):
    return train_model(con, tmp_path / "winprob.joblib")


def test_training_saves_model_bootstraps_and_recent_state(con, tmp_path):
    artifact_path = tmp_path / "winprob.joblib"
    artifact = train_model(con, artifact_path)
    saved = joblib.load(artifact_path)

    assert artifact["bootstrap_coefficients"].shape == (200, 3)
    assert saved["bootstrap_intercepts"].shape == (200,)
    assert saved["elo"]["blue"] != 1500.0
    assert saved["champion_counts"]["blue-top-0"]["games"] > 0
    assert saved["player_histories"]["blue-top"]["blue-top-0"]["count"] > 0
    assert saved["sample_size"] == 24
    assert saved["window"]["end"] == "2026-03-11T00:00:00"


def test_neutral_draft_matches_team_strength_and_probabilities_are_bounded(con, artifact):
    result = estimate_winprob(
        con,
        {"blue_team_id": "blue", "red_team_id": "red", "picks": []},
        artifact,
    )

    assert 0.0 <= result["p_blue"] <= 1.0
    assert 0.0 <= result["interval_80"]["low"] <= result["interval_80"]["high"] <= 1.0
    assert result["p_blue"] == pytest.approx(result["team_strength_only"])
    assert result["draft_adjustment"] == pytest.approx(0.0)
    assert result["n"] == 24
    assert result["evidence"]["game_ids"]


def test_swapping_sides_reverses_blue_minus_red_features(con, artifact):
    pick = {"team_id": "blue", "role": "top", "champion": "blue-top-0"}
    original = estimate_winprob(
        con,
        {"blue_team_id": "blue", "red_team_id": "red", "picks": [pick]},
        artifact,
    )
    swapped = estimate_winprob(
        con,
        {"blue_team_id": "red", "red_team_id": "blue", "picks": [pick]},
        artifact,
    )

    for feature in ("elo_diff", "champ_strength_diff", "pocket_diff"):
        assert swapped["feature_values"][feature] == pytest.approx(
            -original["feature_values"][feature]
        )
    assert 0.0 <= original["p_blue"] <= 1.0
    assert 0.0 <= swapped["p_blue"] <= 1.0
    assert original["pick_contributions"][0]["player_resolved"] is True
    assert original["pick_contributions"][0]["player_name"] == "Blue top"
    assert original["pick_contributions"][0]["n"] > 0
    assert original["pick_contributions"][0]["pocket_pick"] is False


def test_unmatched_role_uses_neutral_pocket_share(con, artifact):
    result = estimate_winprob(
        con,
        {
            "blue_team_id": "blue",
            "red_team_id": "red",
            "picks": [{"team_id": "blue", "role": "unassigned", "champion": "Unseen"}],
        },
        artifact,
    )

    [pick] = result["pick_contributions"]
    assert pick["player_resolved"] is False
    assert pick["pocket_pick"] is None
    assert pick["pocket_share"] == pytest.approx(artifact["league_pocket_share"])


def test_new_champion_for_resolved_player_is_a_pocket_pick(con, artifact):
    result = estimate_winprob(
        con,
        {
            "blue_team_id": "blue",
            "red_team_id": "red",
            "picks": [{"team_id": "blue", "role": "top", "champion": "Unseen"}],
        },
        artifact,
    )

    [pick] = result["pick_contributions"]
    assert pick["player_resolved"] is True
    assert pick["pocket_pick"] is True


def test_missing_model_artifact_returns_service_unavailable(con, monkeypatch, tmp_path):
    from api import winprob

    monkeypatch.setattr(winprob, "MODEL_PATH", tmp_path / "missing.joblib")
    with pytest.raises(HTTPException) as error:
        estimate_winprob(con, {"blue_team_id": "blue", "red_team_id": "red", "picks": []})

    assert error.value.status_code == 503


def test_unknown_team_is_rejected(con, artifact):
    with pytest.raises(HTTPException) as error:
        estimate_winprob(
            con,
            {"blue_team_id": "missing", "red_team_id": "red", "picks": []},
            artifact,
        )

    assert error.value.status_code == 404


def test_ban_marks_only_a_last_repeat_champion_as_forcing_a_pocket_pick():
    player = {
        "player_id": "player-1",
        "player_name": "Player One",
        "role": "top",
        "comfort_left": 1,
        "comfort_total": 2,
        "games": 8,
        "top_champions": [
            {
                "champion": "Aatrox",
                "games": 5,
                "n": 5,
                "low_confidence": False,
                "game_ids": ["game-1"],
                "status": "available",
            }
        ],
        "all_champions": [
            {"champion": "Aatrox", "games": 5, "status": "available"},
            {"champion": "Gnar", "games": 1, "status": "available"},
        ],
    }

    [suggestion] = _ban_suggestions([player], {"days": 180, "start": None, "end": None})

    assert suggestion["pocket_pick_forced"] is True
    assert suggestion["affected_players"][0]["pocket_pick_forced"] is True

    player["all_champions"].append(
        {"champion": "Camille", "games": 3, "status": "available"}
    )
    [suggestion_with_alternative] = _ban_suggestions(
        [player], {"days": 180, "start": None, "end": None}
    )
    assert suggestion_with_alternative["pocket_pick_forced"] is False