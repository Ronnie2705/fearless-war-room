from collections import Counter, defaultdict, deque
from datetime import timedelta


def _game_filter(column: str, game_ids: list[str]) -> tuple[str, list[str]]:
    if not game_ids:
        return "", []
    placeholders = ", ".join("?" for _ in game_ids)
    return f"{column} IN ({placeholders})", game_ids


def _iso(value):
    return value.isoformat() if value is not None else None


def _trim_name(value):
    return value.strip() if isinstance(value, str) else value


def _with_confidence(item: dict, n: int) -> dict:
    item["n"] = n
    item["low_confidence"] = n < 5
    return item


def get_window(con, days: int) -> dict:
    latest = con.execute("SELECT max(scheduled_start) FROM games").fetchone()[0]
    if latest is None:
        return {"start": None, "end": None, "game_ids": []}

    start = latest - timedelta(days=days)
    game_ids = [
        row[0]
        for row in con.execute(
            """SELECT game_id FROM games
               WHERE scheduled_start >= ? AND scheduled_start <= ?
               ORDER BY scheduled_start, game_id""",
            [start, latest],
        ).fetchall()
    ]
    return {"start": start, "end": latest, "game_ids": game_ids}


def get_teams(con, window: dict) -> list[dict]:
    game_filter, parameters = _game_filter("g.game_id", window["game_ids"])
    if not game_filter:
        return []

    rows = con.execute(
        f"""SELECT p.team_id,
                   arg_max(p.team_name, g.scheduled_start) AS team_name,
                   count(DISTINCT g.game_id) AS games,
                   list(DISTINCT g.game_id ORDER BY g.game_id) AS game_ids
            FROM picks p
            JOIN games g ON g.game_id = p.game_id AND g.blue_team_id = p.team_id
                OR g.game_id = p.game_id AND g.red_team_id = p.team_id
            WHERE {game_filter}
            GROUP BY p.team_id
            HAVING count(DISTINCT g.game_id) >= 10
            ORDER BY games DESC, p.team_id""",
        parameters,
    ).fetchall()

    return [
        {
            "team_id": row[0],
            "team_name": _trim_name(row[1]),
            "games": row[2],
            "game_ids": row[3],
            "window": {"start": _iso(window["start"]), "end": _iso(window["end"])},
            "n": row[2],
            "low_confidence": row[2] < 5,
        }
        for row in rows
    ]


def get_sample(con, team_id: str, game_ids: list[str]) -> dict:
    game_filter, parameters = _game_filter("game_id", game_ids)
    if not game_filter:
        return _empty_sample()

    row = con.execute(
        f"""SELECT count(DISTINCT series_id) AS series_count,
                   count(*) AS game_count,
                   coalesce(sum(CASE WHEN winner_team_id = ? THEN 1 ELSE 0 END), 0) AS wins,
                   min(scheduled_start) AS first_game,
                   max(scheduled_start) AS last_game,
                   list(game_id ORDER BY scheduled_start, game_id) AS game_ids
            FROM games
            WHERE {game_filter} AND (blue_team_id = ? OR red_team_id = ?)""",
        [team_id, *parameters, team_id, team_id],
    ).fetchone()

    game_count = row[1]
    return _with_confidence(
        {
            "series_count": row[0],
            "game_count": game_count,
            "wins": row[2],
            "win_rate": row[2] / game_count if game_count else 0.0,
            "date_range": {"start": _iso(row[3]), "end": _iso(row[4])},
            "game_ids": row[5] or [],
        },
        game_count,
    )


def _empty_sample() -> dict:
    return _with_confidence(
        {
            "series_count": 0,
            "game_count": 0,
            "wins": 0,
            "win_rate": 0.0,
            "date_range": {"start": None, "end": None},
            "game_ids": [],
        },
        0,
    )


def get_first_phase_bans(con, team_id: str, game_ids: list[str], total_games: int) -> list[dict]:
    game_filter, parameters = _game_filter("d.game_id", game_ids)
    if not game_filter:
        return []

    rows = con.execute(
        f"""SELECT d.champion,
                   count(DISTINCT d.game_id) AS ban_count,
                   list(DISTINCT d.game_id ORDER BY d.game_id) AS game_ids
            FROM draft d
            WHERE {game_filter} AND d.team_id = ? AND d.seq BETWEEN 1 AND 6
                AND d.champion IS NOT NULL
            GROUP BY d.champion
            ORDER BY ban_count DESC, d.champion
            LIMIT 8""",
        [*parameters, team_id],
    ).fetchall()
    return [
        _with_confidence(
            {
                "champion": row[0],
                "count": row[1],
                "share": row[1] / total_games if total_games else 0.0,
                "game_ids": row[2],
            },
            row[1],
        )
        for row in rows
    ]


def _first_draft_games(
    con, team_id: str, game_ids: list[str], year: int | None = None
) -> list[dict]:
    game_filter, parameters = _game_filter("g.game_id", game_ids)
    if not game_filter:
        return []

    year_filter = "AND EXTRACT(YEAR FROM g.scheduled_start) = ?" if year else ""
    year_parameters = [year] if year else []
    rows = con.execute(
        f"""SELECT g.game_id, g.game_number, g.scheduled_start,
                   g.blue_team_id, g.red_team_id, d.seq, d.team_id
            FROM games g
            LEFT JOIN draft d ON d.game_id = g.game_id AND d.seq IN (1, 7)
            WHERE {game_filter} AND (g.blue_team_id = ? OR g.red_team_id = ?)
                {year_filter}
            ORDER BY g.scheduled_start, g.game_id, d.seq""",
        [*parameters, team_id, team_id, *year_parameters],
    ).fetchall()

    games = {}
    for game_id, game_number, played_at, blue_team_id, red_team_id, seq, drafter_id in rows:
        game = games.setdefault(
            game_id,
            {
                "game_number": game_number,
                "played_at": played_at,
                "blue_team_id": blue_team_id,
                "red_team_id": red_team_id,
                "sequence_teams": {1: [], 7: []},
            },
        )
        if seq in game["sequence_teams"]:
            game["sequence_teams"][seq].append(drafter_id)

    result = []
    for game_id, game in games.items():
        seq_one_teams = game["sequence_teams"][1]
        seq_seven_teams = game["sequence_teams"][7]
        if len(seq_one_teams) != 1 or len(seq_seven_teams) != 1:
            continue
        first_team_id = seq_one_teams[0]
        if first_team_id is None or seq_seven_teams[0] != first_team_id:
            continue

        is_blue = game["blue_team_id"] == team_id
        is_red = game["red_team_id"] == team_id
        if is_blue == is_red or first_team_id not in (
            game["blue_team_id"], game["red_team_id"]
        ):
            continue

        result.append(
            {
                "game_id": game_id,
                "game_number": game["game_number"],
                "played_at": game["played_at"],
                "side": "blue" if is_blue else "red",
                "drafted_first": first_team_id == team_id,
            }
        )
    return result


def get_first_picks(con, team_id: str, game_ids: list[str]) -> list[dict]:
    first_game_ids = [
        game["game_id"]
        for game in _first_draft_games(con, team_id, game_ids)
        if game["drafted_first"]
    ]
    game_filter, parameters = _game_filter("d.game_id", first_game_ids)
    if not game_filter:
        return []

    rows = con.execute(
        f"""SELECT d.champion,
                   count(DISTINCT d.game_id) AS pick_count,
                   list(DISTINCT d.game_id ORDER BY d.game_id) AS game_ids
            FROM draft d
            WHERE {game_filter} AND d.team_id = ? AND d.seq = 7
                AND d.champion IS NOT NULL
            GROUP BY d.champion
            ORDER BY pick_count DESC, d.champion
            LIMIT 6""",
        [*parameters, team_id],
    ).fetchall()
    return [
        _with_confidence(
            {"champion": row[0], "count": row[1], "game_ids": row[2]},
            row[1],
        )
        for row in rows
    ]


def _selection_window(games: list[dict]) -> dict:
    dates = [game["played_at"] for game in games if game["played_at"] is not None]
    return {
        "start": _iso(min(dates)) if dates else None,
        "end": _iso(max(dates)) if dates else None,
    }


def _selection_metric(
    games: list[dict], matching_games: list[dict], window: dict
) -> dict:
    n = len(games)
    return _with_confidence(
        {
            "count": len(matching_games),
            "share": len(matching_games) / n if n else 0.0,
            "game_ids": [game["game_id"] for game in matching_games],
            "window": window,
        },
        n,
    )


def _selection_combinations(games: list[dict], window: dict) -> list[dict]:
    result = []
    for side in ("blue", "red"):
        for draft_order in ("first", "second"):
            matching_games = [
                game
                for game in games
                if game["side"] == side
                and game["drafted_first"] == (draft_order == "first")
            ]
            metric = _selection_metric(games, matching_games, window)
            result.append(
                {
                    "side": side,
                    "draft_order": draft_order,
                    **metric,
                }
            )
    return result


def _selection_summary(team_name: str, games: list[dict]) -> str:
    if not games:
        return f"No 2026 games for {team_name} had a clear first-draft order recorded."

    first_games = [game for game in games if game["drafted_first"]]
    blue_first = sum(game["side"] == "blue" for game in first_games)
    red_first = sum(game["side"] == "red" for game in first_games)
    if red_first > blue_first:
        first_side = "When they drafted first, they were usually on red side."
    elif blue_first > red_first:
        first_side = "When they drafted first, they were usually on blue side."
    elif first_games:
        first_side = "When they drafted first, they split evenly between blue and red side."
    else:
        first_side = "They did not draft first in these games."

    return (
        f"Across {len(games)} 2026 games with a clear draft order, {team_name} "
        f"drafted first in {len(first_games) / len(games):.0%} and played blue side "
        f"in {sum(game['side'] == 'blue' for game in games) / len(games):.0%} "
        f"of games. {first_side}"
    )


def get_first_selection(con, team_id: str, game_ids: list[str]) -> dict:
    games = _first_draft_games(con, team_id, game_ids, year=2026)
    window = _selection_window(games)
    drafted_first = [game for game in games if game["drafted_first"]]
    blue_side = [game for game in games if game["side"] == "blue"]
    combinations = _selection_combinations(games, window)

    by_game_number = []
    for label, game_filter in (
        ("1", lambda game: game["game_number"] == 1),
        ("2+", lambda game: game["game_number"] is not None and game["game_number"] >= 2),
    ):
        bucket = [game for game in games if game_filter(game)]
        bucket_window = _selection_window(bucket)
        bucket_first = [game for game in bucket if game["drafted_first"]]
        bucket_blue = [game for game in bucket if game["side"] == "blue"]
        by_game_number.append(
            _with_confidence(
                {
                    "game_number": label,
                    "games": len(bucket),
                    "game_ids": [game["game_id"] for game in bucket],
                    "window": bucket_window,
                    "drafted_first": _selection_metric(bucket, bucket_first, bucket_window),
                    "blue_side": _selection_metric(bucket, bucket_blue, bucket_window),
                    "combinations": _selection_combinations(bucket, bucket_window),
                },
                len(bucket),
            )
        )

    game_ids = [game["game_id"] for game in games]
    team_name = team_id
    if game_ids:
        game_filter, parameters = _game_filter("p.game_id", game_ids)
        row = con.execute(
            f"""SELECT arg_max(p.team_name, g.scheduled_start)
                FROM picks p JOIN games g ON g.game_id = p.game_id
                WHERE {game_filter} AND p.team_id = ? AND p.team_name IS NOT NULL""",
            [*parameters, team_id],
        ).fetchone()
        if row and row[0]:
            team_name = _trim_name(row[0])

    return _with_confidence(
        {
            "games": len(games),
            "game_ids": game_ids,
            "window": window,
            "drafted_first": _selection_metric(games, drafted_first, window),
            "blue_side": _selection_metric(games, blue_side, window),
            "combinations": combinations,
            "by_game_number": by_game_number,
            "summary": _selection_summary(team_name, games),
        },
        len(games),
    )


def _latest_team_game(con, team_id: str, game_ids: list[str]):
    game_filter, parameters = _game_filter("g.game_id", game_ids)
    if not game_filter:
        return None
    return con.execute(
        f"""SELECT g.game_id, g.scheduled_start
            FROM games g
            WHERE {game_filter} AND (g.blue_team_id = ? OR g.red_team_id = ?)
            ORDER BY g.scheduled_start DESC NULLS LAST,
                     g.game_number DESC NULLS LAST, g.game_id DESC
            LIMIT 1""",
        [*parameters, team_id, team_id],
    ).fetchone()


def _current_roster(con, team_id: str, game_ids: list[str]) -> set[str]:
    latest_game = _latest_team_game(con, team_id, game_ids)
    if latest_game is None:
        return set()
    return {
        row[0]
        for row in con.execute(
            """SELECT DISTINCT player_id FROM picks
               WHERE game_id = ? AND team_id = ? AND player_id IS NOT NULL""",
            [latest_game[0], team_id],
        ).fetchall()
    }


def get_player_pools(con, team_id: str, game_ids: list[str]) -> list[dict]:
    game_filter, parameters = _game_filter("p.game_id", game_ids)
    if not game_filter:
        return []

    rows = con.execute(
        f"""SELECT p.game_id, p.player_id, p.player_name, p.role, p.champion,
                   p.won, g.scheduled_start, g.game_number
            FROM picks p JOIN games g ON g.game_id = p.game_id
            WHERE {game_filter} AND p.team_id = ? AND p.player_id IS NOT NULL
            ORDER BY g.scheduled_start, g.game_number NULLS FIRST,
                     g.game_id, p.player_id, p.champion""",
        [*parameters, team_id],
    ).fetchall()
    current_roster = _current_roster(con, team_id, game_ids)
    players = {}
    for game_id, player_id, player_name, role, champion, won, played_at, game_number in rows:
        player = players.setdefault(
            player_id,
            {
                "player_id": player_id,
                "player_name": None,
                "role": None,
                "games": set(),
                "champions": defaultdict(lambda: {"games": set(), "wins": set()}),
                "first_played_at": played_at,
                "last_played_at": played_at,
                "latest_order": None,
            },
        )
        order = (played_at, game_number if game_number is not None else -1, game_id)
        if player["latest_order"] is None or order >= player["latest_order"]:
            player["latest_order"] = order
            player["last_played_at"] = played_at
            if _trim_name(player_name):
                player["player_name"] = _trim_name(player_name)
            if role:
                player["role"] = role
        if played_at < player["first_played_at"]:
            player["first_played_at"] = played_at
        player["games"].add(game_id)
        if champion is not None:
            champion_stats = player["champions"][champion]
            champion_stats["games"].add(game_id)
            if won:
                champion_stats["wins"].add(game_id)

    result = []
    for player in players.values():
        game_list = sorted(player["games"])
        games_count = len(game_list)
        date_range = {
            "start": _iso(player["first_played_at"]),
            "end": _iso(player["last_played_at"]),
        }
        last_game_date = _iso(player["last_played_at"])
        if last_game_date:
            last_game_date = last_game_date.split("T", 1)[0]
        champions = []
        for champion, stats in sorted(
            player["champions"].items(),
            key=lambda item: (-len(item[1]["games"]), item[0]),
        ):
            champion_games = sorted(stats["games"])
            champion_wins = stats["wins"]
            count = len(champion_games)
            champions.append(
                _with_confidence(
                    {
                        "champion": champion,
                        "games": count,
                        "wins": len(champion_wins),
                        "win_rate": len(champion_wins) / count if count else 0.0,
                        "game_ids": champion_games,
                        "window": date_range,
                    },
                    count,
                )
            )
        result.append(
            _with_confidence(
                {
                    "player_id": player["player_id"],
                    "player_name": player["player_name"],
                    "role": player["role"],
                    "current": player["player_id"] in current_roster,
                    "last_game_date": last_game_date,
                    "games": games_count,
                    "game_ids": game_list,
                    "window": date_range,
                    "champions": champions,
                },
                games_count,
            )
        )
    return sorted(
        result,
        key=lambda player: (
            not player["current"],
            player["role"] or "",
            player["player_name"] or "",
            player["player_id"],
        ),
    )


def get_by_game_number(con, team_id: str, game_ids: list[str]) -> list[dict]:
    game_filter, parameters = _game_filter("g.game_id", game_ids)
    if not game_filter:
        return []

    rows = con.execute(
        f"""SELECT CASE WHEN g.game_number >= 4 THEN '4+'
                           ELSE cast(g.game_number AS VARCHAR) END AS game_number,
                   count(DISTINCT g.game_id) AS games,
                   count(DISTINCT g.game_id) FILTER (WHERE g.winner_team_id = ?) AS wins,
                   list(DISTINCT g.game_id ORDER BY g.game_id) AS game_ids
            FROM games g
            WHERE {game_filter} AND (g.blue_team_id = ? OR g.red_team_id = ?)
                AND g.game_number >= 1
            GROUP BY game_number
            ORDER BY CASE game_number WHEN '1' THEN 1 WHEN '2' THEN 2
                     WHEN '3' THEN 3 ELSE 4 END""",
        [team_id, *parameters, team_id, team_id],
    ).fetchall()
    return [
        _with_confidence(
            {
                "game_number": row[0],
                "games": row[1],
                "wins": row[2],
                "win_rate": row[2] / row[1] if row[1] else 0.0,
                "game_ids": row[3],
            },
            row[1],
        )
        for row in rows
    ]


_GAME_NUMBER_LABELS = ("1", "2", "3", "4+")


def _game_number_label(game_number) -> str | None:
    if game_number is None or game_number < 1:
        return None
    return str(game_number) if game_number < 4 else "4+"


def _fearless_buckets(rows: list[dict], window: dict) -> list[dict]:
    buckets = {label: [] for label in _GAME_NUMBER_LABELS}
    for row in rows:
        buckets[row["game_number"]].append(row)

    date_range = {"start": _iso(window["start"]), "end": _iso(window["end"])}
    result = []
    for label, bucket in buckets.items():
        n = len(bucket)
        pocket_picks = sum(row["pocket_pick"] for row in bucket)
        wins = sum(bool(row["won"]) for row in bucket)
        result.append(
            _with_confidence(
                {
                    "game_number": label,
                    "picks_analysed": n,
                    "pocket_picks": pocket_picks,
                    "pocket_pick_share": pocket_picks / n if n else 0.0,
                    "wins": wins,
                    "win_rate": wins / n if n else 0.0,
                    "window": date_range,
                },
                n,
            )
        )
    return result


def _player_fearless_summary(
    rows: list[dict], window: dict, current_roster: set[str]
) -> list[dict]:
    players = defaultdict(list)
    for row in rows:
        if row["champion"] is not None and row["game_number"] is not None:
            players[row["player_id"]].append(row)

    date_range = {"start": _iso(window["start"]), "end": _iso(window["end"])}
    result = []
    for player_id, player_rows in players.items():
        champion_rows = defaultdict(list)
        for row in player_rows:
            champion_rows[row["champion"]].append(row)
        top_champions = sorted(
            champion_rows.items(), key=lambda item: (-len(item[1]), item[0])
        )[:5]
        top_names = {champion for champion, _ in top_champions}

        top_items = []
        for champion, champion_games in top_champions:
            count = len(champion_games)
            top_items.append(
                _with_confidence(
                    {
                        "champion": champion,
                        "games": count,
                        "window": date_range,
                    },
                    count,
                )
            )

        by_game_number = []
        for label in _GAME_NUMBER_LABELS:
            bucket = [row for row in player_rows if row["game_number"] == label]
            games_by_id = {row["game_id"]: row for row in bucket}
            prior_picks = [row["previous_champions"] for row in games_by_id.values()]
            n = len(games_by_id)
            available_counts = [
                sum(champion not in burned for champion in top_names)
                for burned in prior_picks
            ]
            burned_counts = Counter(
                champion
                for burned in prior_picks
                for champion in top_names
                if champion in burned
            )
            most_often_burned = []
            for champion, times in sorted(
                burned_counts.items(), key=lambda item: (-item[1], item[0])
            ):
                most_often_burned.append(
                    _with_confidence(
                        {
                            "champion": champion,
                            "times": times,
                            "window": date_range,
                        },
                        times,
                    )
                )
            top1 = top_champions[0][0] if top_champions else None
            top1_burned = sum(top1 in burned for burned in prior_picks) if top1 else 0
            by_game_number.append(
                _with_confidence(
                    {
                        "game_number": label,
                        "games": n,
                        "avg_top5_available": (
                            sum(available_counts) / n if n else 0.0
                        ),
                        "share_games_top1_burned": top1_burned / n if n else 0.0,
                        "most_often_burned": most_often_burned,
                        "window": date_range,
                    },
                    n,
                )
            )

        player_name = next(
            (row["player_name"] for row in reversed(player_rows) if row["player_name"]),
            None,
        )
        role = next((row["role"] for row in reversed(player_rows) if row["role"]), None)
        player_games = len({row["game_id"] for row in player_rows})
        result.append(
            _with_confidence(
                {
                    "player_id": player_id,
                    "player_name": player_name,
                    "role": role,
                    "current": player_id in current_roster,
                    "games": player_games,
                    "top_champions": top_items,
                    "by_game_number": by_game_number,
                    "window": date_range,
                },
                player_games,
            )
        )
    return sorted(result, key=lambda player: (player["role"] or "", player["player_id"]))


def get_fearless_report(
    con,
    team_id: str,
    window: dict,
    include_evidence: bool = False,
    include_former: bool = False,
) -> dict:
    """Compare pocket picks with the league and show comfort picks used in series."""
    analysis_game_ids = set(window["game_ids"])
    current_roster = _current_roster(con, team_id, window["game_ids"])
    if not analysis_game_ids:
        empty_window = {"start": None, "end": None}
        buckets = _fearless_buckets([], empty_window)
        report = {
            "team_id": team_id,
            "team_name": team_id,
            "window": empty_window,
            "by_game_number": buckets,
            "league_baseline": _fearless_buckets([], empty_window),
            "players": [],
            "summary": f"There is not enough recent player data to compare {team_id} with the league.",
        }
        if include_evidence:
            report["evidence"] = {"game_ids": []}
        return report

    rows = con.execute(
        """SELECT g.game_id, g.series_id, g.game_number, g.scheduled_start,
                  p.team_id, p.player_id, p.player_name, p.role, p.champion,
                  p.won, p.team_name
           FROM picks p
           JOIN games g ON g.game_id = p.game_id
           WHERE p.player_id IS NOT NULL AND g.scheduled_start IS NOT NULL
             AND (
                 g.scheduled_start >= ?
                 OR g.series_id IN (
                     SELECT DISTINCT series_id FROM games
                     WHERE scheduled_start >= ? AND scheduled_start <= ?
                 )
             )
           ORDER BY p.player_id, g.scheduled_start, g.series_id,
                    g.game_number NULLS FIRST, g.game_id""",
        [window["start"] - timedelta(days=180), window["start"], window["end"]],
    ).fetchall()

    series_game_picks = defaultdict(lambda: defaultdict(set))
    for row in rows:
        series_id, game_number, champion = row[1], row[2], row[8]
        if series_id is not None and game_number is not None and champion is not None:
            series_game_picks[series_id][game_number].add(champion)

    previous_series_picks = {}
    for series_id, games in series_game_picks.items():
        burned = set()
        for game_number in sorted(games):
            previous_series_picks[(series_id, game_number)] = frozenset(burned)
            burned.update(games[game_number])

    history_by_player = defaultdict(deque)
    champion_history = defaultdict(Counter)
    aggregate_rows = []
    team_rows = []
    team_names = []

    for (
        game_id,
        series_id,
        game_number,
        played_at,
        row_team_id,
        player_id,
        player_name,
        role,
        champion,
        won,
        team_name,
    ) in rows:
        player_name = _trim_name(player_name)
        team_name = _trim_name(team_name)
        history = history_by_player[player_id]
        champ_counts = champion_history[player_id]
        cutoff = played_at - timedelta(days=180)
        while history and history[0][0] < cutoff:
            _, _, old_champion = history.popleft()
            if old_champion is not None:
                champ_counts[old_champion] -= 1
                if champ_counts[old_champion] <= 0:
                    del champ_counts[old_champion]

        label = _game_number_label(game_number)
        previous_champions = previous_series_picks.get((series_id, game_number), frozenset())
        if game_id in analysis_game_ids and label is not None and champion is not None:
            row = {
                "game_id": game_id,
                "series_id": series_id,
                "game_number": label,
                "team_id": row_team_id,
                "player_id": player_id,
                "player_name": player_name,
                "role": role,
                "champion": champion,
                "won": won,
                "team_name": team_name,
                "previous_champions": previous_champions,
            }
            if len(history) >= 15:
                row["pocket_pick"] = champ_counts[champion] <= 1
                aggregate_rows.append(row)
            if row_team_id == team_id:
                team_rows.append(row)
                if team_name:
                    team_names.append((played_at, team_name))

        history.append((played_at, game_id, champion))
        if champion is not None:
            champ_counts[champion] += 1

    team_metric_rows = [row for row in aggregate_rows if row["team_id"] == team_id]
    team_name = _trim_name(
        max(team_names, default=(None, team_id), key=lambda item: item[0])[1]
    )
    team_buckets = _fearless_buckets(team_metric_rows, window)
    league_buckets = _fearless_buckets(aggregate_rows, window)
    players = _player_fearless_summary(team_rows, window, current_roster)
    if not include_former:
        players = [player for player in players if player["current"]]

    team_game_ids = sorted({row["game_id"] for row in team_rows})
    game_one = next(item for item in team_buckets if item["game_number"] == "1")
    game_three = next(item for item in team_buckets if item["game_number"] == "3")
    league_three = next(item for item in league_buckets if item["game_number"] == "3")
    if game_one["n"] and game_three["n"] and league_three["n"]:
        difference = game_three["pocket_pick_share"] - league_three["pocket_pick_share"]
        comparison = "above" if difference > 0 else "below" if difference < 0 else "matching"
        summary = (
            f"{team_name}'s pocket-pick share changes from "
            f"{game_one['pocket_pick_share']:.0%} in Game 1 to "
            f"{game_three['pocket_pick_share']:.0%} in Game 3, "
            f"{comparison} the league average of "
            f"{league_three['pocket_pick_share']:.0%} in Game 3."
        )
    else:
        summary = (
            f"There is not enough recent player data to compare {team_name}'s "
            "pocket-pick share in Games 1 and 3 with the league."
        )

    game_three_players = [
        (player, next(bucket for bucket in player["by_game_number"] if bucket["game_number"] == "3"))
        for player in players
    ]
    game_three_players = [
        (player, bucket) for player, bucket in game_three_players if bucket["n"]
    ]
    if game_three_players:
        player, game_three_summary = min(
            game_three_players,
            key=lambda item: (
                item[1]["avg_top5_available"],
                item[0]["player_name"] or "",
                item[0]["player_id"],
            ),
        )
        summary += (
            f" {player['player_name'] or player['player_id']} has on average "
            f"{game_three_summary['avg_top5_available']:.1f} of their top-5 champions "
            "left by Game 3."
        )

    report = {
        "team_id": team_id,
        "team_name": team_name,
        "window": {"start": _iso(window["start"]), "end": _iso(window["end"])},
        "by_game_number": team_buckets,
        "league_baseline": league_buckets,
        "players": players,
        "summary": summary,
    }
    if include_evidence:
        report["evidence"] = {"game_ids": team_game_ids}
    return report