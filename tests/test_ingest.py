from pathlib import Path

from pipeline import ingest


def test_process_series_trims_player_and_team_names(monkeypatch):
    game = {
        "id": "game-1",
        "finished": True,
        "teams": [
            {
                "id": "team-1",
                "name": " Team One ",
                "side": "blue",
                "won": True,
                "players": [{"id": "player-1", "name": " Loki ", "character": {"name": "Ahri"}}],
            },
            {
                "id": "team-2",
                "name": " Team Two ",
                "side": "red",
                "won": False,
                "players": [{"id": "player-2", "name": " Opponent ", "character": {"name": "Orianna"}}],
            },
        ],
        "draftActions": [],
    }
    envelope = {
        "events": [
            {
                "type": "series-state",
                "includesFullState": True,
                "seriesState": {"games": [game]},
            }
        ]
    }
    monkeypatch.setattr(ingest, "read_series", lambda _path: iter([(1, envelope)]))

    result = ingest.process_series(Path("events_series-1_grid.jsonl.zst"))

    assert result["picks"][0]["team_name"] == "Team One"
    assert result["picks"][0]["player_name"] == "Loki"