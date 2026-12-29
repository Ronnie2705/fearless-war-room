from datetime import datetime

import duckdb
import pytest
from fastapi import HTTPException

from api.series import (
    SeriesSimulationRequest,
    _ban_suggestions,
    _summary,
    get_champions,
    simulate_series,
)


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
    assert report["summary"] == (
        "Current Bot leans on Varus (3 of 3 games). "
        "Banning it removes their most-played available comfort champion."
    )
    assert "Varus" in {suggestion["champion"] for suggestion in report["ban_suggestions"]}
    assert report["ban_suggestions"][0]["champion"] == "Orianna"
    assert "; n=" not in report["summary"]
    assert "fewest comfort picks left" not in report["summary"]
    assert report["window"]["days"] == 180
    assert report["evidence"]["game_ids"]


def test_ban_suggestions_rank_shared_comfort_impact_before_games(con, bo3_request):
    con.execute(
        "UPDATE picks SET champion = 'Gnar' "
        "WHERE player_id = 'mid-player' AND game_id = 'history-1'"
    )
    con.execute(
        "UPDATE picks SET champion = 'Ezreal' "
        "WHERE player_id = 'bot-current' AND game_id = 'history-3'"
    )

    report = simulate_series(con, bo3_request)

    suggestions = report["ban_suggestions"]
    assert [suggestion["champion"] for suggestion in suggestions] == [
        "Gnar", "Orianna", "Varus"
    ]
    shared = suggestions[0]
    assert shared["comfort_picks_removed"] == 2
    assert shared["n"] == 2
    assert shared["low_confidence"] is True
    assert {
        (player["player_name"], player["comfort_before"], player["comfort_after"])
        for player in shared["affected_players"]
    } == {
        ("Top Player", 1, 0),
        ("Mid Player", 2, 1),
    }
    assert all(
        suggestion["champion"] not in {"Aatrox", "Ahri", "Jayce", "Rumble"}
        for suggestion in suggestions
    )


def test_summary_matches_top_ban_when_comfort_counts_differ(con, bo3_request):
    bo3_request["games"][1]["picks"].append(
        {"team_id": "ours", "champion": "Orianna"}
    )

    report = simulate_series(con, bo3_request)

    assert report["ban_suggestions"]
    assert report["ban_suggestions"][0]["champion"] in report["summary"]
    assert report["ban_suggestions"][0]["champion"] in {
        champion["champion"]
        for player in report["opponent_players"]
        for champion in player["top_champions"]
        if champion["status"] == "available"
    }
    assert "; n=" not in report["summary"]


def test_tied_summary_does_not_recommend_unavailable_top_champion(con, bo3_request):
    bo3_request["games"][1]["picks"].extend(
        [
            {"team_id": "ours", "champion": "Varus"},
            {"team_id": "ours", "champion": "Gnar"},
            {"team_id": "ours", "champion": "Orianna"},
        ]
    )

    report = simulate_series(con, bo3_request)

    assert report["ban_suggestions"] == []
    assert "No available top-five comfort champions can be banned" in report["summary"]
    assert "Varus" not in report["summary"]


def test_ban_ranking_prefers_thinnest_pool_then_games_and_name():
    def champion(name, games, n, status="available"):
        return {
            "champion": name,
            "status": status,
            "games": games,
            "n": n,
            "low_confidence": False,
            "game_ids": [],
        }

    players = [
        {
            "player_id": "massu",
            "player_name": "Massu",
            "role": "bot",
            "games": 28,
            "comfort_left": 3,
            "comfort_total": 5,
            "top_champions": [
                champion("Caitlyn", 8, 8, "picked"),
                champion("Ezreal", 6, 6, "burned"),
                champion("Jhin", 3, 3),
                champion("Lucian", 3, 3),
                champion("Xayah", 2, 2),
            ],
        },
        {
            "player_id": "other",
            "player_name": "Other Player",
            "role": "mid",
            "games": 30,
            "comfort_left": 4,
            "comfort_total": 5,
            "top_champions": [champion("Ashe", 15, 15)],
        },
    ]

    suggestions = _ban_suggestions(players, {})

    assert [suggestion["champion"] for suggestion in suggestions] == [
        "Jhin", "Lucian", "Xayah", "Ashe"
    ]
    first_player = suggestions[0]["affected_players"][0]
    assert (first_player["player_name"], first_player["comfort_before"], first_player["comfort_after"]) == (
        "Massu", 3, 2
    )
    assert first_player["games"] == 3
    assert first_player["player_games"] == 28
    assert first_player["is_thinnest_pool"] is True

    summary = _summary(players, suggestions)

    assert summary == (
        "Massu has the thinnest pool: 3 of 5 comfort picks left. "
        "Banning Jhin leaves them 2."
    )


def test_flyquest_game_two_ranks_massu_jhin_first_after_game_one_picks(
    con, monkeypatch
):
    def player(player_id, name, role, games, champions):
        champion_pools = []
        for champion_name, count in champions:
            game_ids = [f"{player_id}-{champion_name}-{index}" for index in range(count)]
            champion_pools.append(
                {
                    "champion": champion_name,
                    "games": count,
                    "n": count,
                    "low_confidence": False,
                    "game_ids": game_ids,
                    "wins": 0,
                    "win_rate": 0,
                    "window": {"start": None, "end": None},
                }
            )
        game_ids = sorted(
            {game_id for champion in champion_pools for game_id in champion["game_ids"]}
        )
        return {
            "player_id": player_id,
            "player_name": name,
            "role": role,
            "current": True,
            "games": games,
            "n": games,
            "low_confidence": False,
            "game_ids": game_ids,
            "window": {"start": None, "end": None},
            "champions": champion_pools,
        }

    pools = [
        player(
            "massu",
            "Massu",
            "bot",
            28,
            [("Caitlyn", 8), ("Ezreal", 6), ("Jhin", 3), ("Lucian", 3), ("Xayah", 2)],
        ),
        player(
            "other",
            "Other Player",
            "mid",
            30,
            [("Ashe", 15), ("Ahri", 10), ("Lux", 5), ("Morgana", 3), ("Jinx", 2)],
        ),
    ]
    monkeypatch.setattr("api.series.get_player_pools", lambda *_: pools)
    first_game_picks = [
        "Ezreal", "Vi", "Leona", "Orianna", "Jayce",
        "Karma", "Caitlyn", "Gnar", "Wukong", "Azir",
    ]
    request = {
        "opponent_team_id": "opponent",
        "our_team_id": "ours",
        "format": "bo3",
        "current_game": 2,
        "games": [
            {
                "game_number": 1,
                "picks": [
                    {
                        "team_id": "opponent" if index < 5 else "ours",
                        "champion": champion_name,
                    }
                    for index, champion_name in enumerate(first_game_picks)
                ],
                "bans": [],
            },
            {"game_number": 2, "picks": [], "bans": []},
        ],
    }

    report = simulate_series(con, request)

    assert report["burned"]
    assert {burn["champion"] for burn in report["burned"]} == set(first_game_picks)
    assert report["ban_suggestions"][0]["champion"] == "Jhin"
    massu_suggestion = report["ban_suggestions"][0]["affected_players"][0]
    assert (massu_suggestion["comfort_before"], massu_suggestion["comfort_after"]) == (3, 2)
    assert massu_suggestion["games"] == 3
    assert massu_suggestion["player_games"] == 28
    assert report["summary"] == (
        "Massu has the thinnest pool: 3 of 5 comfort picks left. "
        "Banning Jhin leaves them 2."
    )


def test_summary_explains_tied_top_bans_and_names_the_ranked_first():
    players = [
        {
            "player_id": player_id,
            "player_name": player_name,
            "role": role,
            "games": 37,
            "comfort_left": 5,
            "comfort_total": 5,
            "top_champions": [
                {
                    "champion": champion,
                    "status": "available",
                    "games": 8,
                    "n": 37,
                    "low_confidence": False,
                    "game_ids": [],
                }
            ],
        }
        for player_id, player_name, role, champion in [
            ("caliste", "Caliste", "bot", "Corki"),
            ("yike", "Yike", "jungle", "Vi"),
            ("busio", "Busio", "support", "Nami"),
        ]
    ]
    suggestions = _ban_suggestions(players, {})

    summary = _summary(players, suggestions)

    assert summary == (
        "Caliste leans on Corki (8 of 37 games). "
        "Banning it removes their most-played available comfort champion."
    )
    assert suggestions[0]["affected_players"][0]["games"] == 8
    assert suggestions[0]["affected_players"][0]["player_games"] == 37
    assert "; n=" not in summary


def test_summary_partial_comfort_tie_still_identifies_thinnest_pool():
    def player(player_id, name, comfort_left, champion):
        return {
            "player_id": player_id,
            "player_name": name,
            "role": "mid",
            "games": 28,
            "comfort_left": comfort_left,
            "comfort_total": 5,
            "top_champions": [
                {
                    "champion": champion,
                    "status": "available",
                    "games": 6,
                    "n": 6,
                    "low_confidence": False,
                    "game_ids": [],
                }
            ],
        }

    players = [
        player("thin", "Thin Player", 4, "Ahri"),
        player("tied-one", "Tied One", 5, "Corki"),
        player("tied-two", "Tied Two", 5, "Vi"),
    ]
    summary = _summary(players, _ban_suggestions(players, {}))

    assert summary == (
        "Thin Player has the thinnest pool: 4 of 5 comfort picks left. "
        "Banning Ahri leaves them 3."
    )


def test_equal_comfort_summary_does_not_call_unavailable_champion_a_ban():
    players = [
        {
            "player_id": "player-a",
            "player_name": "Player A",
            "role": "top",
            "games": 28,
            "comfort_left": 4,
            "comfort_total": 5,
            "top_champions": [
                {
                    "champion": "Gnar",
                    "status": "picked",
                    "games": 12,
                    "n": 12,
                    "low_confidence": False,
                    "game_ids": [],
                },
                {
                    "champion": "Vi",
                    "status": "available",
                    "games": 6,
                    "n": 6,
                    "low_confidence": False,
                    "game_ids": [],
                },
            ],
        },
        {
            "player_id": "player-b",
            "player_name": "Player B",
            "role": "mid",
            "games": 40,
            "comfort_left": 4,
            "comfort_total": 5,
            "top_champions": [
                {
                    "champion": "Lux",
                    "status": "available",
                    "games": 3,
                    "n": 3,
                    "low_confidence": False,
                    "game_ids": [],
                }
            ],
        },
    ]

    summary = _summary(players, _ban_suggestions(players, {}))

    assert summary == (
        "Player A leans on Vi (6 of 28 games). "
        "Banning it removes their most-played available comfort champion."
    )
    assert "Gnar" not in summary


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