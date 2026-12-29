"""Leak-free per-game features for the draft win-probability model.

Every feature for a game is computed only from games played BEFORE it (ordered by
series start time, then game number), so the model never sees the future.

Features are expressed as BLUE minus RED, and the target is "blue side won".
"""
from __future__ import annotations

import math
import pathlib
from collections import defaultdict, deque

import duckdb
import pandas as pd

DB = pathlib.Path(__file__).resolve().parent.parent / ".cache" / "warroom.duckdb"

ELO_START, ELO_K = 1500.0, 32.0
CHAMP_PRIOR_GAMES = 20          # shrink champion win rates toward 50% with this many pseudo-games
COMFORT_DAYS = 180


def load(con) -> tuple[pd.DataFrame, pd.DataFrame]:
    games = con.execute("""
        SELECT g.game_id, g.series_id, g.game_number, g.scheduled_start, g.patch, g.event,
               g.blue_team_id, g.red_team_id, g.winner_team_id,
               (SELECT d.team_id FROM draft d WHERE d.game_id = g.game_id AND d.seq = 7) AS first_pick_team_id
        FROM games g
        ORDER BY g.scheduled_start, g.series_id, g.game_number
    """).df()
    picks = con.execute("SELECT game_id, team_id, player_id, champion, role, won FROM picks").df()
    return games, picks


def build(con=None) -> pd.DataFrame:
    con = con or duckdb.connect(str(DB), read_only=True)
    games, picks = load(con)
    picks_by_game = {gid: grp for gid, grp in picks.groupby("game_id")}

    elo = defaultdict(lambda: ELO_START)
    champ_games, champ_wins = defaultdict(int), defaultdict(int)
    player_hist = defaultdict(deque)        # player_id -> deque[(time, champion)]

    rows = []
    for g in games.itertuples(index=False):
        gp = picks_by_game.get(g.game_id)
        if gp is None or len(gp) < 10:
            continue
        t = g.scheduled_start
        feats = {"game_id": g.game_id, "series_id": g.series_id, "game_number": g.game_number,
                 "scheduled_start": t, "event": g.event, "patch": g.patch,
                 "blue_team_id": g.blue_team_id, "red_team_id": g.red_team_id,
                 "blue_won": int(g.winner_team_id == g.blue_team_id),
                 "blue_first_pick": int(g.first_pick_team_id == g.blue_team_id)}

        # Team strength (Elo before this game)
        eb, er = elo[g.blue_team_id], elo[g.red_team_id]
        feats["elo_diff"] = (eb - er) / 100.0

        side_vals = {}
        for side, team in (("blue", g.blue_team_id), ("red", g.red_team_id)):
            tp = gp[gp.team_id == team]
            champ_logit, comfort, pockets = 0.0, 0.0, 0
            for p in tp.itertuples(index=False):
                n, w = champ_games[p.champion], champ_wins[p.champion]
                wr = (w + 0.5 * CHAMP_PRIOR_GAMES) / (n + CHAMP_PRIOR_GAMES)
                champ_logit += math.log(wr / (1 - wr))
                hist = player_hist[p.player_id]
                while hist and (t - hist[0][0]).days > COMFORT_DAYS:
                    hist.popleft()
                prior_n = sum(1 for _, c in hist if c == p.champion)
                comfort += math.log1p(prior_n)
                pockets += int(prior_n <= 1)
            side_vals[side] = (champ_logit, comfort, pockets)
        feats["champ_strength_diff"] = side_vals["blue"][0] - side_vals["red"][0]
        feats["comfort_diff"] = side_vals["blue"][1] - side_vals["red"][1]
        feats["pocket_diff"] = side_vals["blue"][2] - side_vals["red"][2]
        rows.append(feats)

        # ---- update state AFTER recording features (no leakage) ----
        exp_b = 1 / (1 + 10 ** ((er - eb) / 400))
        s = feats["blue_won"]
        elo[g.blue_team_id] = eb + ELO_K * (s - exp_b)
        elo[g.red_team_id] = er - ELO_K * (s - exp_b)
        for p in gp.itertuples(index=False):
            champ_games[p.champion] += 1
            champ_wins[p.champion] += int(bool(p.won))
            player_hist[p.player_id].append((t, p.champion))
    return pd.DataFrame(rows)


if __name__ == "__main__":
    df = build()
    print(df.shape)
    print(df.describe().T[["mean", "std", "min", "max"]])
