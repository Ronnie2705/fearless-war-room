from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from api.insights import get_player_pools, get_window


class DraftAction(BaseModel):
    team_id: str
    champion: str


class SeriesGame(BaseModel):
    game_number: int = Field(ge=1)
    picks: list[DraftAction] = Field(default_factory=list)
    bans: list[DraftAction] = Field(default_factory=list)


class SeriesSimulationRequest(BaseModel):
    opponent_team_id: str
    our_team_id: str = "47351"
    format: Literal["bo3", "bo5"] = "bo3"
    games: list[SeriesGame] = Field(default_factory=list)
    current_game: int | None = Field(default=None, ge=1)


def get_champions(con) -> list[str]:
    rows = con.execute(
        """SELECT trim(champion) AS champion FROM picks
           WHERE champion IS NOT NULL AND trim(champion) <> ''
           UNION
           SELECT trim(champion) AS champion FROM draft
           WHERE champion IS NOT NULL AND trim(champion) <> ''
           ORDER BY champion"""
    ).fetchall()
    return [row[0] for row in rows]


def _invalid(message: str):
    raise HTTPException(status_code=422, detail=message)


def _game_entries(request: dict, team_ids: set[str], max_games: int) -> dict[int, dict]:
    games = {}
    for game in request.get("games", []):
        game_number = game.get("game_number")
        if not isinstance(game_number, int) or isinstance(game_number, bool):
            _invalid("Each game needs an integer game_number.")
        if game_number < 1 or game_number > max_games:
            _invalid(f"Game numbers must be between 1 and {max_games} for this format.")
        if game_number in games:
            _invalid(f"Game {game_number} is listed more than once.")

        picks = game.get("picks", [])
        bans = game.get("bans", [])
        for action in [*picks, *bans]:
            team_id = action.get("team_id")
            champion = action.get("champion")
            if team_id not in team_ids:
                _invalid("Every pick and ban must belong to one of the selected teams.")
            if not isinstance(champion, str) or not champion.strip():
                _invalid("Every pick and ban needs a champion name.")
        pick_champions = [action["champion"].strip().casefold() for action in picks]
        ban_champions = [action["champion"].strip().casefold() for action in bans]
        if len(pick_champions) != len(set(pick_champions)):
            _invalid(f"A champion cannot be picked twice in Game {game_number}.")
        if set(pick_champions).intersection(ban_champions):
            _invalid(f"A champion cannot be both picked and banned in Game {game_number}.")
        games[game_number] = {
            "picks": picks,
            "bans": bans,
        }
    return games


def _status(
    champion: str,
    burns: dict[str, dict],
    current_picks: set[str],
    current_bans: set[str],
):
    key = champion.casefold()
    if key in burns:
        burn = burns[key]
        return "burned", burn["game_number"]
    if key in current_picks:
        return "picked", None
    if key in current_bans:
        return "banned_now", None
    return "available", None


def _name_for_team(con, team_id: str, game_ids: list[str]) -> str:
    if not game_ids:
        return team_id
    placeholders = ", ".join("?" for _ in game_ids)
    row = con.execute(
        f"""SELECT arg_max(trim(p.team_name), g.scheduled_start)
            FROM picks p JOIN games g ON g.game_id = p.game_id
            WHERE p.team_id = ? AND p.team_name IS NOT NULL
              AND p.game_id IN ({placeholders})""",
        [team_id, *game_ids],
    ).fetchone()
    return row[0].strip() if row and row[0] and row[0].strip() else team_id


def _summary(team_name: str, players: list[dict], current_game_number: int) -> str:
    if not players:
        return "No current-roster player histories are available in the last 180 days."

    target = min(
        players,
        key=lambda player: (
            player["comfort_left"],
            (player["player_name"] or player["player_id"]).casefold(),
            player["role"] or "",
        ),
    )
    role = (target["role"] or "unassigned-role").replace("_", " ")
    return (
        f"{target['player_name']} ({team_name}'s {role}) has the fewest comfort picks left: "
        f"{target['comfort_left']} of {target['comfort_total']} known top-five champions "
        f"remain available, based on n={target['n']} recent games for Game {current_game_number}."
    )


def simulate_series(con, request: dict) -> dict:
    opponent_team_id = str(request.get("opponent_team_id", "")).strip()
    our_team_id = str(request.get("our_team_id", "47351")).strip()
    series_format = request.get("format", "bo3")
    if not opponent_team_id or not our_team_id:
        _invalid("Both opponent_team_id and our_team_id are required.")
    if opponent_team_id == our_team_id:
        _invalid("Choose two different teams for the series.")
    if series_format not in {"bo3", "bo5"}:
        _invalid("format must be 'bo3' or 'bo5'.")

    team_ids = {opponent_team_id, our_team_id}
    for team_id in team_ids:
        exists = con.execute(
            """SELECT 1 FROM games
               WHERE blue_team_id = ? OR red_team_id = ? LIMIT 1""",
            [team_id, team_id],
        ).fetchone()
        if exists is None:
            raise HTTPException(status_code=404, detail=f"Team {team_id} was not found.")

    max_games = 3 if series_format == "bo3" else 5
    games = _game_entries(request, team_ids, max_games)
    current_game_number = request.get("current_game", request.get("current_game_number"))
    if current_game_number is None:
        current_game_number = max(games, default=1)
    if not isinstance(current_game_number, int) or isinstance(current_game_number, bool):
        _invalid("current_game_number must be an integer.")
    if current_game_number < 1 or current_game_number > max_games:
        _invalid(f"current_game_number must be between 1 and {max_games}.")
    if games and current_game_number not in games:
        _invalid("current_game_number must match one of the submitted games.")

    earlier_picks = set()
    for game_number in sorted(
        number for number in games if number <= current_game_number
    ):
        for pick in games[game_number]["picks"]:
            champion_key = pick["champion"].strip().casefold()
            if champion_key in earlier_picks:
                _invalid(
                    f"{pick['champion'].strip()} was picked in an earlier game and is burned."
                )
            earlier_picks.add(champion_key)

    burns = {}
    for game_number in sorted(number for number in games if number < current_game_number):
        for pick in games[game_number]["picks"]:
            champion = pick["champion"].strip()
            burns.setdefault(
                champion.casefold(),
                {
                    "champion": champion,
                    "game_number": game_number,
                    "team_id": pick["team_id"],
                },
            )
    current_game = games.get(current_game_number, {"picks": [], "bans": []})
    current_picks = {
        pick["champion"].strip().casefold() for pick in current_game["picks"]
    }
    current_bans = {
        ban["champion"].strip().casefold() for ban in current_game["bans"]
    }

    window = get_window(con, 180)
    game_ids = window["game_ids"]
    all_player_pools = get_player_pools(con, opponent_team_id, game_ids)
    player_pools = [player for player in all_player_pools if player["current"]]
    api_window = {
        "days": 180,
        "start": window["start"].isoformat() if window["start"] else None,
        "end": window["end"].isoformat() if window["end"] else None,
    }

    opponent_players = []
    likely_next_picks = []
    evidence_game_ids = set()
    for player in player_pools:
        player_name = (player["player_name"] or player["player_id"]).strip()
        top_champions = []
        for pool in player["champions"][:5]:
            status, burned_in = _status(
                pool["champion"], burns, current_picks, current_bans
            )
            top_champions.append(
                {
                    "champion": pool["champion"],
                    "games": pool["games"],
                    "n": pool["n"],
                    "low_confidence": pool["low_confidence"],
                    "game_ids": pool["game_ids"],
                    "window": api_window,
                    "status": status,
                    "burned_in_game": burned_in,
                }
            )
            evidence_game_ids.update(pool["game_ids"])

        player_recommendations = []
        for pool in player["champions"]:
            status, burned_in = _status(
                pool["champion"], burns, current_picks, current_bans
            )
            if status != "available":
                continue
            recommendation = {
                "player_id": player["player_id"],
                "player_name": player_name,
                "role": player["role"],
                "champion": pool["champion"],
                "games": pool["games"],
                "n": pool["n"],
                "low_confidence": pool["low_confidence"],
                "game_ids": pool["game_ids"],
                "window": api_window,
                "status": status,
                "burned_in_game": burned_in,
            }
            player_recommendations.append(recommendation)
            evidence_game_ids.update(pool["game_ids"])
        player_recommendations = player_recommendations[:3]
        likely_next_picks.extend(player_recommendations)
        opponent_players.append(
            {
                "player_id": player["player_id"],
                "player_name": player_name,
                "role": player["role"],
                "current": True,
                "games": player["games"],
                "n": player["n"],
                "low_confidence": player["low_confidence"],
                "game_ids": player["game_ids"],
                "window": api_window,
                "top_champions": top_champions,
                "comfort_left": sum(
                    champion["status"] == "available" for champion in top_champions
                ),
                "comfort_total": len(top_champions),
                "likely_next_picks": player_recommendations,
            }
        )

    opponent_players.sort(key=lambda player: (player["role"] or "", player["player_name"]))
    likely_next_picks.sort(
        key=lambda pick: (pick["role"] or "", pick["player_name"], -pick["games"], pick["champion"])
    )
    team_name = _name_for_team(con, opponent_team_id, game_ids)
    return {
        "opponent_team_id": opponent_team_id,
        "opponent_team_name": team_name,
        "our_team_id": our_team_id,
        "format": series_format,
        "current_game_number": current_game_number,
        "window": api_window,
        "evidence": {"game_ids": sorted(evidence_game_ids)},
        "burned": [burns[key] for key in sorted(burns, key=lambda key: (burns[key]["game_number"], key))],
        "opponent_players": opponent_players,
        "likely_next_picks": likely_next_picks,
        "summary": _summary(team_name, opponent_players, current_game_number),
    }