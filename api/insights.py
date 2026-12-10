from datetime import timedelta


def _game_filter(column: str, game_ids: list[str]) -> tuple[str, list[str]]:
    if not game_ids:
        return "", []
    placeholders = ", ".join("?" for _ in game_ids)
    return f"{column} IN ({placeholders})", game_ids


def _iso(value):
    return value.isoformat() if value is not None else None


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
            "team_name": row[1],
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


def get_first_picks(con, team_id: str, game_ids: list[str]) -> list[dict]:
    game_filter, parameters = _game_filter("d.game_id", game_ids)
    if not game_filter:
        return []

    rows = con.execute(
        f"""SELECT d.champion,
                   count(DISTINCT d.game_id) AS pick_count,
                   list(DISTINCT d.game_id ORDER BY d.game_id) AS game_ids
            FROM draft d
            JOIN games g ON g.game_id = d.game_id AND g.blue_team_id = d.team_id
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


def get_player_pools(con, team_id: str, game_ids: list[str]) -> list[dict]:
    game_filter, parameters = _game_filter("p.game_id", game_ids)
    if not game_filter:
        return []

    rows = con.execute(
        f"""SELECT p.player_id, p.player_name, p.role, p.champion,
                   count(DISTINCT p.game_id) AS games,
                   count(DISTINCT p.game_id) FILTER (WHERE p.won) AS wins,
                   list(DISTINCT p.game_id ORDER BY p.game_id) AS game_ids
            FROM picks p
            WHERE {game_filter} AND p.team_id = ? AND p.champion IS NOT NULL
            GROUP BY p.player_id, p.player_name, p.role, p.champion
            ORDER BY p.role, games DESC, p.player_id, p.champion""",
        [*parameters, team_id],
    ).fetchall()
    return [
        _with_confidence(
            {
                "player_id": row[0],
                "player_name": row[1],
                "role": row[2],
                "champion": row[3],
                "games": row[4],
                "wins": row[5],
                "win_rate": row[5] / row[4] if row[4] else 0.0,
                "game_ids": row[6],
            },
            row[4],
        )
        for row in rows
    ]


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