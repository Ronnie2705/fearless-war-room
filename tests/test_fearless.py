from datetime import datetime, timedelta

import duckdb
import pytest

from api.main import opponent_fearless


@pytest.fixture
def con():
    connection = duckdb.connect(":memory:")
    connection.execute(
        """CREATE TABLE games (
            game_id VARCHAR, series_id VARCHAR, game_number INTEGER,
            blue_team_id VARCHAR, red_team_id VARCHAR, winner_team_id VARCHAR,
            scheduled_start TIMESTAMP
        )"""
    )
    connection.execute(
        """CREATE TABLE picks (
            game_id VARCHAR, team_id VARCHAR, team_name VARCHAR,
            player_id VARCHAR, player_name VARCHAR, champion VARCHAR,
            role VARCHAR, won BOOLEAN
        )"""
    )

    games = []
    picks = []
    history_start = datetime(2026, 7, 1)
    for index in range(15):
        played_at = history_start + timedelta(days=index * 10)
        game_id = f"history-{index + 1}"
        games.append(
            (game_id, game_id, 4, "team-a", "team-b", "team-a", played_at)
        )
        picks.extend(
            [
                (game_id, "team-a", "Team A", "player-a", "Player A", "ComfortA", "mid", True),
                (game_id, "team-b", "Team B", "player-b", "Player B", "ComfortB", "mid", False),
            ]
        )

    for index in range(14):
        played_at = history_start + timedelta(days=index * 10)
        game_id = f"unqualified-history-{index + 1}"
        games.append(
            (game_id, game_id, 4, "team-c", "team-d", "team-c", played_at)
        )
        picks.append(
            (game_id, "team-c", "Team C", "player-c", "Player C", "RareC", "top", True)
        )

    games.extend(
        [
            ("swap-1", "swap-series", 1, "team-z", "team-r", "team-z", datetime(2026, 11, 25)),
            ("swap-2", "swap-series", 2, "team-r", "team-z", "team-z", datetime(2026, 11, 26)),
            ("g1", "bo3", 1, "team-a", "team-b", "team-b", datetime(2026, 12, 1, 11)),
            ("u-g1", "unqualified-series", 1, "team-c", "team-d", "team-c", datetime(2026, 12, 1, 11, 30)),
            ("g2", "bo3", 2, "team-b", "team-a", "team-a", datetime(2026, 12, 1, 12)),
            ("g3", "bo3", 3, "team-a", "team-b", "team-a", datetime(2026, 12, 1, 13)),
        ]
    )
    picks.extend(
        [
            ("swap-1", "team-z", " Team Z ", "bot-old", " Old Bot ", "Jinx", "bot", False),
            ("swap-2", "team-z", " Team Z ", "bot-new", " New Bot ", "Varus", "bot", True),
            ("g1", "team-a", "Team A", "player-a", "Player A", "PocketX", "mid", False),
            ("g1", "team-b", "Team B", "player-b", "Player B", "ComfortA", "mid", True),
            ("u-g1", "team-c", "Team C", "player-c", "Player C", "RareC", "top", True),
            ("g2", "team-a", "Team A", "player-a", "Player A", "PocketX", "mid", True),
            ("g2", "team-b", "Team B", "player-b", "Player B", "PocketY", "mid", False),
            ("g3", "team-a", "Team A", "player-a", "Player A", "PocketX", "mid", True),
            ("g3", "team-b", "Team B", "player-b", "Player B", "PocketY", "mid", False),
        ]
    )
    connection.executemany("INSERT INTO games VALUES (?, ?, ?, ?, ?, ?, ?)", games)
    connection.executemany("INSERT INTO picks VALUES (?, ?, ?, ?, ?, ?, ?, ?)", picks)
    yield connection
    connection.close()


def test_fearless_pocket_pick_baseline_and_series_reuse(con):
    report = opponent_fearless("team-a", days=365, con=con)

    game_one, game_two, game_three, _ = report["by_game_number"]
    league_one = report["league_baseline"][0]
    league_three = report["league_baseline"][2]
    assert (game_one["n"], game_one["pocket_pick_share"], game_one["win_rate"]) == (1, 1.0, 0.0)
    assert (game_two["n"], game_two["pocket_pick_share"], game_two["win_rate"]) == (1, 1.0, 1.0)
    assert (game_three["n"], game_three["pocket_pick_share"], game_three["win_rate"]) == (1, 0.0, 1.0)
    assert game_one["low_confidence"] is True
    assert (league_one["n"], league_one["pocket_pick_share"]) == (2, 1.0)
    assert (league_three["n"], league_three["pocket_pick_share"]) == (2, 0.5)

    player = next(item for item in report["players"] if item["player_id"] == "player-a")
    comfort = next(item for item in player["top_champions"] if item["champion"] == "ComfortA")
    assert comfort["games"] == 15
    assert comfort["low_confidence"] is False
    game_two = player["by_game_number"][1]
    game_three = player["by_game_number"][2]
    assert game_two["avg_top5_available"] == 0.0
    assert game_three["avg_top5_available"] == 0.0
    assert game_three["share_games_top1_burned"] == 1.0
    assert game_three["most_often_burned"][0]["champion"] == "ComfortA"
    assert game_three["most_often_burned"][0]["times"] == 1
    assert report["summary"].startswith(
        "Team A's pocket-pick share changes from 100% in Game 1 to 0% in Game 3, "
        "below the league average of 50% in Game 3."
    )
    assert "Player A has on average 0.0 of their top-5 champions left by Game 3." in report["summary"]


def test_fearless_items_include_sample_confidence_and_evidence(con):
    report = opponent_fearless("team-a", days=365, include_evidence=True, con=con)

    assert report["window"]["days"] == 365
    assert {"g1", "g2", "g3"}.issubset(report["evidence"]["game_ids"])
    assert len(report["evidence"]["game_ids"]) == 18
    assert set(report["evidence"]) == {"game_ids"}
    for key in ("by_game_number", "league_baseline"):
        assert all(
            "n" in item and "low_confidence" in item and "game_ids" not in item
            for item in report[key]
        )
    for player in report["players"]:
        assert "n" in player and "low_confidence" in player and "game_ids" not in player
        assert all(
            "n" in champ and "low_confidence" in champ and "game_ids" not in champ
            for champ in player["top_champions"]
        )
        assert all(
            "n" in bucket and "low_confidence" in bucket and "game_ids" not in bucket
            for bucket in player["by_game_number"]
        )
        assert all(
            "n" in champion and "low_confidence" in champion and "game_ids" not in champion
            for bucket in player["by_game_number"]
            for champion in bucket["most_often_burned"]
        )
        for item in [*player["top_champions"], *player["by_game_number"]]:
            assert item["low_confidence"] is (item["n"] < 5)


def test_fearless_evidence_is_omitted_unless_requested(con):
    report = opponent_fearless("team-a", days=365, con=con)

    assert "evidence" not in report


def test_fearless_defaults_to_current_roster_and_can_include_former_players(con):
    report = opponent_fearless("team-z", days=365, con=con)
    all_players = opponent_fearless("team-z", days=365, include_former=True, con=con)

    assert [player["player_id"] for player in report["players"]] == ["bot-new"]
    assert report["players"][0]["current"] is True
    assert report["players"][0]["player_name"] == "New Bot"
    assert report["team_name"] == "Team Z"
    players = {player["player_id"]: player for player in all_players["players"]}
    assert players["bot-new"]["current"] is True
    assert players["bot-old"]["current"] is False