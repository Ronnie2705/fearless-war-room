from datetime import datetime

import duckdb
import pytest
from fastapi import HTTPException

from api.series import SeriesSimulationRequest, get_champions, simulate_series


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
    connection.execute(
        """CREATE TABLE draft (
            game_id VARCHAR, seq INTEGER, team_id VARCHAR, champion VARCHAR
        )"""
    )
    dates = [
        datetime(2026, 10, 1),
        datetime(2026, 10, 30),
        datetime(2026, 11, 15),
        datetime(2026, 11, 20),
        datetime(2026, 11, 30),
    ]
    game_ids = [
        "history-1", "history-2", "history-3", "history-4", "history-5"
    ]
    connection.executemany(
        "INSERT INTO games VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (game_id, game_id, 1, "ours", "opponent", "ours", played_at)
            for game_id, played_at in zip(game_ids, dates)
        ],
    )

    opponents = [
        ("top-player", "Top Player", "top", ["Aatrox", "Aatrox", "Gnar", "Rumble", "Jayce"]),
        ("mid-player", "Mid Player", "mid", ["Ahri", "Ahri", "Orianna", "Orianna", "Orianna"]),
        ("bot-old", "Former Bot", "bot", ["Jinx", "Kai'Sa", None, None, None]),
        ("bot-current", "Current Bot", "bot", [None, None, "Varus", "Varus", "Varus"]),
    ]
    picks = []
    for player_id, player_name, role, champions in opponents:
        for game_id, champion in zip(game_ids, champions):
            if champion:
                picks.append(
                    (game_id, "opponent", " Opponent FC ", player_id, player_name,
                     champion, role, True)
                )
    for game_id in game_ids:
        picks.append(
            (game_id, "ours", "Cloud9 Kia", f"our-{game_id}", "Our Player",
             "Lucian", "bot", False)
        )
    connection.executemany("INSERT INTO picks VALUES (?, ?, ?, ?, ?, ?, ?, ?)", picks)
    connection.execute("INSERT INTO draft VALUES ('history-1', 1, 'ours', 'BanOnly')")
    yield connection
    connection.close()


@pytest.fixture
def bo3_request():
    return {
        "opponent_team_id": "opponent",
        "our_team_id": "ours",
        "format": "bo3",
        "current_game": 2,
        "games": [
            {
                "game_number": 1,
                "picks": [
                    {"team_id": "ours", "champion": "Aatrox"},
                    {"team_id": "opponent", "champion": "Ahri"},
                ],
                "bans": [{"team_id": "ours", "champion": "Jayce"}],
            },
            {
                "game_number": 2,
                "picks": [
                    {"team_id": "ours", "champion": "Vayne"},
                    {"team_id": "opponent", "champion": "Rumble"},
                ],
                "bans": [{"team_id": "opponent", "champion": "Jayce"}],
            },
            {
                "game_number": 3,
                "picks": [{"team_id": "ours", "champion": "Caitlyn"}],
                "bans": [],
            },
        ],
    }


def test_bo3_burns_either_teams_earlier_picks_and_ignores_future_game(
    con, bo3_request
):
    bo3_request["games"][2]["picks"].append(
        {"team_id": "ours", "champion": "Aatrox"}
    )
    report = simulate_series(con, bo3_request)

    assert report["current_game_number"] == 2
    assert {(item["champion"], item["game_number"], item["team_id"])
            for item in report["burned"]} == {
        ("Aatrox", 1, "ours"),
        ("Ahri", 1, "opponent"),
    }
    assert all(item["champion"] != "Caitlyn" for item in report["burned"])
    assert all(item["champion"] != "Jayce" for item in report["burned"])

    players = {player["player_id"]: player for player in report["opponent_players"]}
    assert set(players) == {"top-player", "mid-player", "bot-current"}
    assert players["top-player"]["current"] is True
    top_champions = {
        champion["champion"]: champion
        for champion in players["top-player"]["top_champions"]
    }
    assert top_champions["Aatrox"]["status"] == "burned"
    assert top_champions["Jayce"]["status"] == "banned_now"
    assert top_champions["Gnar"]["status"] == "available"
    assert top_champions["Rumble"]["status"] == "picked"
    assert players["top-player"]["comfort_left"] == 1
    assert players["top-player"]["comfort_total"] == 4
    assert [champion["champion"] for champion in players["top-player"]["top_champions"]] == [
        "Aatrox", "Gnar", "Jayce", "Rumble"
    ]

    recommendations = [
        pick for pick in report["likely_next_picks"] if pick["player_id"] == "top-player"
    ]
    assert [pick["champion"] for pick in recommendations] == ["Gnar"]
    assert recommendations[0]["n"] == 1
    assert recommendations[0]["low_confidence"] is True
    assert "n=3" in report["summary"]
    assert "Current Bot" in report["summary"]
    assert "fewest comfort picks left" in report["summary"]
    assert report["window"]["days"] == 180
    assert report["evidence"]["game_ids"]


def test_request_uses_current_game_field(bo3_request):
    request = SeriesSimulationRequest(**bo3_request)

    assert request.current_game == 2


def test_series_rejects_reusing_a_champion_burned_in_an_earlier_game(
    con, bo3_request
):
    bo3_request["games"][1]["picks"][0]["champion"] = "Aatrox"

    with pytest.raises(HTTPException) as error:
        simulate_series(con, bo3_request)

    assert error.value.status_code == 422


def test_champion_search_includes_pick_and_ban_only_champions(con):
    champions = get_champions(con)

    assert "Aatrox" in champions
    assert "BanOnly" in champions
    assert champions == sorted(champions)