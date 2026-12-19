from datetime import datetime

import duckdb
import pytest

from api.insights import (
    get_by_game_number,
    get_first_phase_bans,
    get_first_picks,
    get_player_pools,
    get_sample,
    get_teams,
    get_window,
)
from api.main import opponent_report, teams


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
    connection.executemany(
        "INSERT INTO games VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("g1", "s1", 1, "team-1", "team-2", "team-1", datetime(2026, 1, 1)),
            ("g2", "s1", 2, "team-2", "team-1", "team-2", datetime(2026, 3, 1)),
            ("g3", "s2", 3, "team-2", "team-1", "team-1", datetime(2026, 5, 1)),
            ("g4", "s3", 1, "team-1", "team-2", "team-1", datetime(2025, 9, 1)),
        ],
    )
    connection.execute(
        """CREATE TABLE draft (
            game_id VARCHAR, seq INTEGER, team_id VARCHAR, champion VARCHAR
        )"""
    )
    connection.executemany(
        "INSERT INTO draft VALUES (?, ?, ?, ?)",
        [
            ("g1", 1, "team-1", "BanA"),
            ("g1", 2, "team-1", "BanB"),
            ("g1", 4, "team-2", "BanC"),
            ("g1", 7, "team-1", "Ahri"),
            ("g2", 1, "team-2", "BanC"),
            ("g2", 4, "team-1", "BanA"),
            ("g2", 5, "team-1", "BanB"),
            ("g2", 7, "team-2", "Orianna"),
            ("g3", 1, "team-1", "BanA"),
            ("g3", 4, "team-2", "BanC"),
            ("g3", 7, "team-1", "Ahri"),
            ("g4", 1, "team-1", "BanA"),
            ("g4", 7, "team-1", "Ahri"),
        ],
    )
    connection.execute(
        """CREATE TABLE picks (
            game_id VARCHAR, team_id VARCHAR, team_name VARCHAR,
            player_id VARCHAR, player_name VARCHAR, champion VARCHAR,
            role VARCHAR, won BOOLEAN
        )"""
    )
    connection.executemany(
        "INSERT INTO picks VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("g1", "team-1", "Blue Team", "p1", "Player One", "Ahri", "mid", True),
            ("g2", "team-1", "Blue Team", "p1", "Player One", "Ahri", "mid", False),
            ("g3", "team-1", "Blue Team", "p1", "Player One", "Orianna", "mid", True),
            ("g1", "team-1", "Blue Team", "p2", "Player Two", "Braum", "support", True),
            ("g2", "team-1", "Blue Team", "p2", "Player Two", "Braum", "support", False),
            ("g3", "team-1", "Blue Team", "p2", "Player Two", "Leona", "support", True),
            ("g1", "team-1", "Blue Team", "bot-old", "Old Bot", "Jinx", "bot", False),
            ("g2", "team-1", "Blue Team", "bot-old", "Old Bot", "KaiSa", "bot", False),
            ("g3", "team-1", "Blue Team", "bot-new", "New Bot", "Varus", "bot", True),
            ("g1", "team-2", "Red Team", "p3", "Player Three", "Orianna", "mid", False),
            ("g2", "team-2", "Red Team", "p3", "Player Three", "Orianna", "mid", True),
            ("g3", "team-2", "Red Team", "p3", "Player Three", "Ahri", "mid", False),
            ("g4", "team-1", "Blue Team", "p1", "Player One", "Ahri", "mid", True),
        ],
    )
    yield connection
    connection.close()


def test_window_ends_at_latest_game_and_applies_days(con):
    window = get_window(con, 60)

    assert window["game_ids"] == ["g3"]
    assert window["end"] == datetime(2026, 5, 1)


def test_teams_are_filtered_by_minimum_game_count(con):
    assert get_teams(con, get_window(con, 365)) == []
    assert teams(con=con) == []


def test_sample_summary_has_series_games_rate_dates_and_evidence(con):
    sample = get_sample(con, "team-1", get_window(con, 180)["game_ids"])

    assert sample["series_count"] == 2
    assert sample["game_count"] == 3
    assert sample["wins"] == 2
    assert sample["win_rate"] == pytest.approx(2 / 3)
    assert sample["date_range"] == {
        "start": "2026-01-01T00:00:00",
        "end": "2026-05-01T00:00:00",
    }
    assert sample["game_ids"] == ["g1", "g2", "g3"]
    assert sample["n"] == 3 and sample["low_confidence"] is True


def test_first_phase_bans_are_counted_per_game(con):
    sample = get_sample(con, "team-1", get_window(con, 180)["game_ids"])
    bans = get_first_phase_bans(con, "team-1", sample["game_ids"], sample["game_count"])

    assert bans[0] == {
        "champion": "BanA",
        "count": 3,
        "share": 1.0,
        "game_ids": ["g1", "g2", "g3"],
        "n": 3,
        "low_confidence": True,
    }


def test_first_picks_follow_draft_order_even_when_team_is_red(con):
    sample = get_sample(con, "team-1", get_window(con, 180)["game_ids"])
    picks = get_first_picks(con, "team-1", sample["game_ids"])

    assert picks[0]["champion"] == "Ahri"
    assert picks[0]["count"] == 2
    assert picks[0]["game_ids"] == ["g1", "g3"]
    assert picks[0]["n"] == 2 and picks[0]["low_confidence"] is True


def test_player_pools_report_games_wins_and_win_rate(con):
    sample = get_sample(con, "team-1", get_window(con, 180)["game_ids"])
    pools = get_player_pools(con, "team-1", sample["game_ids"])
    player = next(item for item in pools if item["player_id"] == "p1")
    ahri = next(item for item in player["champions"] if item["champion"] == "Ahri")

    assert (player["role"], ahri["games"], ahri["wins"]) == ("mid", 2, 1)
    assert ahri["win_rate"] == 0.5
    assert ahri["n"] == 2 and ahri["low_confidence"] is True
    assert all(item["current"] for item in pools[:-1])
    assert pools[-1]["player_id"] == "bot-old"


def test_player_pools_mark_the_bot_laner_swap_from_the_latest_game(con):
    report = opponent_report("team-1", days=180, con=con)
    players = {player["player_id"]: player for player in report["player_pools"]}

    assert players["bot-old"]["current"] is False
    assert players["bot-old"]["last_game_date"] == "2026-03-01"
    assert players["bot-new"]["current"] is True
    assert players["bot-new"]["player_name"] == "New Bot"
    assert players["bot-new"]["last_game_date"] == "2026-05-01"
    assert players["bot-new"]["role"] == "bot"
    assert report["player_pools"][0]["current"] is True


def test_latest_game_without_player_picks_does_not_reuse_the_previous_roster(con):
    con.execute("DELETE FROM picks WHERE game_id = 'g3' AND team_id = 'team-1'")

    report = opponent_report("team-1", days=180, con=con)

    assert report["player_pools"]
    assert all(player["current"] is False for player in report["player_pools"])


def test_api_trims_player_and_team_names(con):
    con.execute("UPDATE picks SET team_name = ' Cloud9 Kia ' WHERE team_id = 'team-1'")
    con.execute(
        """UPDATE picks SET player_name = ' Player One '
           WHERE team_id = 'team-1' AND player_id = 'p1'"""
    )

    report = opponent_report("team-1", days=180, con=con)

    player = next(item for item in report["player_pools"] if item["player_id"] == "p1")
    assert player["player_name"] == "Player One"
    assert "Cloud9 Kia" in report["first_selection"]["summary"]


def test_game_number_breakdown_has_win_rates(con):
    sample = get_sample(con, "team-1", get_window(con, 180)["game_ids"])
    breakdown = get_by_game_number(con, "team-1", sample["game_ids"])

    assert [item["game_number"] for item in breakdown] == ["1", "2", "3"]
    assert [item["win_rate"] for item in breakdown] == [1.0, 0.0, 1.0]
    assert all(item["n"] == 1 and item["low_confidence"] is True for item in breakdown)


def test_opponent_report_includes_window_and_evidence(con):
    report = opponent_report("team-1", days=180, con=con)

    assert report["sample"]["game_count"] == 3
    assert report["window"]["days"] == 180
    assert report["evidence"]["game_ids"] == ["g1", "g2", "g3"]
    for key in (
        "first_phase_bans",
        "first_picks_when_drafting_first",
        "player_pools",
        "by_game_number",
    ):
        assert all("n" in item and "game_ids" in item for item in report[key])
    assert all("current" in item for item in report["player_pools"])


def test_first_selection_reports_2026_side_and_order_combinations(con):
    report = opponent_report("team-1", days=365, con=con)
    selection = report["first_selection"]

    assert selection["games"] == 3
    assert selection["n"] == 3 and selection["low_confidence"] is True
    assert selection["drafted_first"]["count"] == 2
    assert selection["drafted_first"]["share"] == pytest.approx(2 / 3)
    assert selection["blue_side"]["count"] == 1
    assert selection["blue_side"]["share"] == pytest.approx(1 / 3)
    combinations = {
        (item["side"], item["draft_order"]): item
        for item in selection["combinations"]
    }
    assert {key: item["count"] for key, item in combinations.items()} == {
        ("blue", "first"): 1,
        ("blue", "second"): 0,
        ("red", "first"): 1,
        ("red", "second"): 1,
    }
    assert combinations[("red", "first")]["game_ids"] == ["g3"]

    game_one, games_two_plus = selection["by_game_number"]
    assert game_one["game_number"] == "1"
    assert game_one["games"] == 1
    assert game_one["combinations"][0]["count"] == 1
    assert games_two_plus["game_number"] == "2+"
    assert games_two_plus["games"] == 2
    assert games_two_plus["drafted_first"]["count"] == 1
    assert "split evenly between blue and red side" in selection["summary"]


def test_first_selection_excludes_games_with_conflicting_draft_order(con):
    con.execute("INSERT INTO draft VALUES (?, ?, ?, ?)", ["g3", 7, "team-2", "Orianna"])

    report = opponent_report("team-1", days=365, con=con)
    selection = report["first_selection"]

    assert selection["game_ids"] == ["g1", "g2"]
    assert selection["games"] == 2
    assert selection["drafted_first"]["count"] == 1
    assert all("g3" not in pick["game_ids"] for pick in report["first_picks_when_drafting_first"])