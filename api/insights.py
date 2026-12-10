from collections import Counter, defaultdict, deque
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


def _player_fearless_summary(rows: list[dict], window: dict) -> list[dict]:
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
    con, team_id: str, window: dict, include_evidence: bool = False
) -> dict:
    """Compare pocket picks with the league and show comfort picks used in series."""
    analysis_game_ids = set(window["game_ids"])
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
    team_name = max(team_names, default=(None, team_id), key=lambda item: item[0])[1]
    team_buckets = _fearless_buckets(team_metric_rows, window)
    league_buckets = _fearless_buckets(aggregate_rows, window)
    players = _player_fearless_summary(team_rows, window)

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