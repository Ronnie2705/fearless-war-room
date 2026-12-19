# Fearless War Room

Draft preparation for Cloud9's League of Legends coaches, built for the Cloud9 x JetBrains
*Sky's The Limit* Hackathon 2026 (Category 2: Macro Scouting & Draft Management).

Pick an opponent and get, in plain words with the evidence attached:
- what they ban and pick first, by side and draft phase
- each player's champion pool and how deep it is
- how their drafting changes in Games 3–5 of a Fearless series, as champions get used up
- a series simulator that tracks burned champions and predicts their likely remaining picks
- a win-probability estimate for the current draft, with its uncertainty

## Setup

1. Clone the GRID data repo **next to** this one, never inside it:
   ```
   hackathon/
   ├── stl-hackathon-2026-grid-starter/   (licensed data, never committed)
   └── c9-war-room/                       (this repo)
   ```
2. Install and ingest (about 3 minutes):
   ```bash
   python -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   python pipeline/ingest.py        # or STL_DATA_DIR=/path/to/data python pipeline/ingest.py
   ```
   This writes `.cache/warroom.duckdb` (gitignored).

## Run the API

After installing the requirements and ingesting the GRID data, start the API with:

```powershell
uvicorn api.main:app --reload
```

## Run the frontend

In a second terminal, start the Vite development server:

```powershell
cd web
npm install
npm run dev
```

The frontend expects the API at `http://localhost:8000`. Set `VITE_API_BASE_URL` if it is
running at a different address.

## Data notes
- Match data © GRID eSports GmbH and Riot Games, provided for the hackathon only. It is not in this repo.
- Player roles aren't in the GRID feed. They are inferred from laning-phase positions, then smoothed
  with each player's career-majority role to handle lane swaps.

## Built with JetBrains
PyCharm (pipeline, API, model), WebStorm (frontend), Junie and JetBrains Air (coding agents).
See `.junie/guidelines.md`.

## License
MIT for the code. See `LICENSE`.
