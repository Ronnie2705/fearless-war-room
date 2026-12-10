from fastapi import Depends, FastAPI, Query

from api.db import connect_db
from api.insights import (
    get_by_game_number,
    get_first_phase_bans,
    get_first_picks,
    get_player_pools,
    get_sample,
    get_teams,
    get_window,
)

app = FastAPI(title="Fearless War Room API")


def get_db():
    con = connect_db()
    try:
        yield con
    finally:
        con.close()


@app.get("/teams")
def teams(con=Depends(get_db)):
    window = get_window(con, 365)
    return get_teams(con, window)


@app.get("/opponents/{team_id}/report")
def opponent_report(team_id: str, days: int = Query(default=180, ge=1), con=Depends(get_db)):
    window = get_window(con, days)
    sample = get_sample(con, team_id, window["game_ids"])
    team_game_ids = sample["game_ids"]
    return {
        "team_id": team_id,
        "sample": sample,
        "window": {
            "days": days,
            "start": window["start"].isoformat() if window["start"] else None,
            "end": window["end"].isoformat() if window["end"] else None,
        },
        "evidence": {"game_ids": team_game_ids},
        "first_phase_bans": get_first_phase_bans(
            con, team_id, team_game_ids, sample["game_count"]
        ),
        "first_picks": get_first_picks(con, team_id, team_game_ids),
        "player_pools": get_player_pools(con, team_id, team_game_ids),
        "by_game_number": get_by_game_number(con, team_id, team_game_ids),
    }