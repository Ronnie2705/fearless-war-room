"""Ingest GRID League of Legends feeds into DuckDB tables for Fearless War Room.

Reads every lol/events_*_grid.jsonl.zst file from the GRID starter repo (kept OUTSIDE
this project) and writes derived tables to an ignored local database:

    games         one row per game: series, game number, patch, sides, winner, duration
    draft         one row per pick/ban, in draft order, with phase and team
    picks         one row per player per game: champion, inferred role, final stats
    objectives    early neutral objectives (scuttles, grubs, drakes, herald, baron) with game clock

Usage:
    python pipeline/ingest.py                       # data repo at ../stl-hackathon-2026-grid-starter
    STL_DATA_DIR=/path/to/repo python pipeline/ingest.py

The output database (.cache/warroom.duckdb) contains licensed data. It is gitignored:
never commit it.
"""
from __future__ import annotations

import csv
import json
import os
import pathlib
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import duckdb
import zstandard

DATA_DIR = pathlib.Path(os.environ.get("STL_DATA_DIR", "../stl-hackathon-2026-grid-starter")).resolve()
OUT_DIR = pathlib.Path(__file__).resolve().parent.parent / ".cache"
DB_PATH = OUT_DIR / "warroom.duckdb"

# Role inference window (game clock seconds): laning phase, before roams/rotations blur positions.
ROLE_WINDOW = (120, 420)
OBJECTIVE_PREFIXES = ("voidGrub", "riftHerald", "baron", "riftScuttler")


def trim_name(value):
    return value.strip() if isinstance(value, str) else value


def zone(x: float, y: float) -> str:
    """Classify a Summoner's Rift position (blue base bottom-left, ~0..15000 units)."""
    if (x < 4200 and y < 4200) or (x > 10600 and y > 10600):
        return "base"
    if (x < 2600 and y > 4200) or (y > 12200 and x < 10600):
        return "top"
    if (y < 2600 and x > 4200) or (x > 12200 and y < 10600):
        return "bot"
    if abs(x - y) < 1700:
        return "mid"
    return "jungle"


def draft_phase(seq: int) -> str:
    # Standard pro draft: B B B B B B | P P P P P P | B B B B | P P P P
    if seq <= 6:
        return "ban1"
    if seq <= 12:
        return "pick1"
    if seq <= 16:
        return "ban2"
    return "pick2"


def read_series(path: pathlib.Path):
    """Yield (session_index, envelope) for a feed file; sessions split on grid-started-feed."""
    session = 0
    with zstandard.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            env = json.loads(line)
            if any(e["type"] == "grid-started-feed" for e in env["events"]):
                session += 1
            yield max(session, 1), env


def process_series(path_str: str) -> dict:
    path = pathlib.Path(path_str)
    series_id = path.name.split("_")[1]
    final_games: dict[str, dict] = {}          # game_id -> latest full game state (session 1)
    rolled_back: set[str] = set()
    zone_counts = defaultdict(lambda: defaultdict(int))   # (game, player) -> zone -> samples
    scuttles = defaultdict(int)                           # (game, player) -> early scuttle kills
    objectives = []
    series_format = None

    for session, env in read_series(path):
        if session != 1:
            continue  # second sessions are invalid fragments (see starter README caveats)
        for e in env["events"]:
            t = e["type"]
            ss = e.get("seriesState") or {}
            if t == "series-!started-game":
                gid = (e.get("target") or {}).get("id")
                if gid:
                    rolled_back.add(gid)
            if e.get("includesFullState") and ss:
                series_format = ss.get("format") or series_format
                for g in ss.get("games") or []:
                    final_games[g["id"]] = g
            for g in ss.get("games") or []:
                clock = ((g.get("clock") or {}).get("currentSeconds")) or 0
                if ROLE_WINDOW[0] <= clock <= ROLE_WINDOW[1]:
                    for tm in g.get("teams") or []:
                        for p in tm.get("players") or []:
                            pos = p.get("position")
                            if pos and "x" in pos:
                                zone_counts[(g["id"], p["id"])][zone(pos["x"], pos["y"])] += 1
                if t.startswith("player-killed-") and t.endswith("NPC"):
                    npc = (e.get("target") or {}).get("id", "")
                    actor = e.get("actor") or {}
                    team_id = None
                    for tm in g.get("teams") or []:
                        if any(p.get("id") == actor.get("id") for p in tm.get("players") or []):
                            team_id = tm["id"]
                    if npc.startswith("riftScuttler") and clock <= 600:
                        scuttles[(g["id"], actor.get("id"))] += 1
                    if npc.startswith(OBJECTIVE_PREFIXES) or npc.endswith("Drake"):
                        objectives.append({
                            "series_id": series_id, "game_id": g["id"], "objective": npc,
                            "player_id": actor.get("id"), "team_id": team_id, "clock_s": clock,
                        })

    games, draft, picks = [], [], []
    for gid, g in final_games.items():
        if gid in rolled_back or not g.get("finished"):
            continue
        teams = g.get("teams") or []
        if len(teams) != 2:
            continue
        for tm in teams:
            players = tm.get("players") or []
            roles = infer_roles(gid, players, zone_counts, scuttles)
            for p in players:
                picks.append({
                    "series_id": series_id, "game_id": gid, "team_id": tm["id"], "team_name": trim_name(tm.get("name")),
                    "side": tm.get("side"), "won": bool(tm.get("won")), "player_id": p["id"],
                    "player_name": trim_name(p.get("name")), "champion": (p.get("character") or {}).get("name"),
                    "role": roles.get(p["id"], "unknown"), "kills": p.get("kills"), "deaths": p.get("deaths"),
                    "gold": p.get("totalMoneyEarned"), "vision_score": p.get("visionScore"),
                })
        for a in g.get("draftActions") or []:
            seq = a.get("sequenceNumber") or 0
            draft.append({
                "series_id": series_id, "game_id": gid, "seq": seq, "phase": draft_phase(seq),
                "action": a.get("type"), "team_id": (a.get("drafter") or {}).get("id"),
                "champion": (a.get("draftable") or {}).get("name"),
            })
        games.append({
            "series_id": series_id, "game_id": gid, "format": (series_format or {}).get("nameShortened")
            if isinstance(series_format, dict) else series_format,
            "duration_s": parse_duration(g.get("duration")), "patch": None,
            "blue_team_id": next((t["id"] for t in teams if t.get("side") == "blue"), None),
            "red_team_id": next((t["id"] for t in teams if t.get("side") == "red"), None),
            "winner_team_id": next((t["id"] for t in teams if t.get("won")), None),
        })
    objectives = [o for o in objectives if o["game_id"] in {g["game_id"] for g in games}]
    return {"games": games, "draft": draft, "picks": picks, "objectives": objectives}


def infer_roles(gid, players, zone_counts, scuttles) -> dict[str, str]:
    """Assign top/jungle/mid/bot/support within one team from laning-phase positions."""
    if len(players) != 5:
        return {}
    frac = {}
    for p in players:
        c = zone_counts.get((gid, p["id"]), {})
        total = sum(v for k, v in c.items() if k != "base") or 1
        frac[p["id"]] = {z: c.get(z, 0) / total for z in ("top", "mid", "bot", "jungle")}
    remaining = {p["id"]: p for p in players}
    roles = {}
    jg = max(remaining, key=lambda pid: frac[pid]["jungle"] + 0.15 * scuttles.get((gid, pid), 0))
    roles[jg] = "jungle"; remaining.pop(jg)
    for lane in ("top", "mid"):
        pid = max(remaining, key=lambda q: frac[q][lane])
        roles[pid] = lane; remaining.pop(pid)
    # Two players left share bot lane: the one with less gold is the support.
    bot_pair = sorted(remaining.values(), key=lambda p: p.get("totalMoneyEarned") or 0)
    roles[bot_pair[0]["id"]] = "support"
    roles[bot_pair[-1]["id"]] = "bot"
    return roles


def parse_duration(d) -> float | None:
    # GRID durations are ISO-8601 like "PT31M12.4S"
    if not isinstance(d, str) or not d.startswith("PT"):
        return None
    total, num = 0.0, ""
    for ch in d[2:]:
        if ch.isdigit() or ch == ".":
            num += ch
        else:
            total += float(num or 0) * {"H": 3600, "M": 60, "S": 1}.get(ch, 0)
            num = ""
    return total


def main() -> None:
    lol_dir = DATA_DIR / "lol"
    if not lol_dir.is_dir():
        sys.exit(f"GRID data not found at {DATA_DIR}. Clone the starter repo next to this project "
                 f"or set STL_DATA_DIR.")
    files = sorted(str(p) for p in lol_dir.glob("events_*_grid.jsonl.zst"))
    print(f"Ingesting {len(files)} series from {lol_dir} ...")
    tables = defaultdict(list)
    with ProcessPoolExecutor() as pool:
        for i, result in enumerate(pool.map(process_series, files, chunksize=4), 1):
            for k, rows in result.items():
                tables[k].extend(rows)
            if i % 100 == 0:
                print(f"  {i}/{len(files)}")

    OUT_DIR.mkdir(exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()
    con = duckdb.connect(str(DB_PATH))
    import pandas as pd
    for name, rows in tables.items():
        con.register("tmp", pd.DataFrame(rows))
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM tmp")
        con.unregister("tmp")
    # Enrich from the starter repo's index tables (event, stage, date, game number, patch).
    con.execute(f"""CREATE TABLE series AS SELECT * FROM read_csv_auto('{lol_dir / "series.csv"}', all_varchar=true)""")
    con.execute(f"""CREATE TABLE meta_games AS SELECT * FROM read_csv_auto('{DATA_DIR / "meta" / "games.csv"}', all_varchar=true)
                    WHERE title = 'lol' AND session = '1'""")
    con.execute("""
        CREATE OR REPLACE TABLE games AS
        SELECT g.* EXCLUDE (patch), m.patch, CAST(m.game_number AS INT) AS game_number,
               s.event, s.stage, CAST(s.scheduled_start AS TIMESTAMP) AS scheduled_start
        FROM games g
        LEFT JOIN meta_games m ON m.game_id = g.game_id
        LEFT JOIN series s ON s.series_id = g.series_id
    """)
    # Lane swaps (e.g. top and bot trading lanes early) fool position-based detection for a game.
    # Pros rarely change role, so use each player's career-majority role when they have enough games
    # and it doesn't collide with a teammate in that game; otherwise keep the per-game inference.
    con.execute("""
        CREATE OR REPLACE TABLE picks AS
        WITH modal AS (
            SELECT player_id, arg_max(role, n) AS modal_role, sum(n) AS games
            FROM (SELECT player_id, role, count(*) n FROM picks WHERE role <> 'unknown' GROUP BY ALL)
            GROUP BY player_id
        ), cand AS (
            SELECT p.*, CASE WHEN m.games >= 5 THEN m.modal_role ELSE p.role END AS role_candidate
            FROM picks p LEFT JOIN modal m USING (player_id)
        )
        SELECT * EXCLUDE (role, role_candidate),
               CASE WHEN count(*) OVER (PARTITION BY game_id, team_id, role_candidate) = 1
                    THEN role_candidate ELSE role END AS role,
               role AS role_game_inferred
        FROM cand
    """)
    for name in ("games", "draft", "picks", "objectives"):
        print(f"  {name}: {con.execute(f'SELECT count(*) FROM {name}').fetchone()[0]} rows")
    con.close()
    print(f"Done -> {DB_PATH}")


if __name__ == "__main__":
    main()
