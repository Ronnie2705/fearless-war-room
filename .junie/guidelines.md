# Junie guidelines: Fearless War Room

Project: a League of Legends draft-preparation tool for Cloud9's coaches (Cloud9 x JetBrains
"Sky's The Limit" hackathon, Category 2). The user is not a League expert, so every insight the
app shows must be explained in plain words and carry its evidence.

## Hard rule: never commit the data
- GRID data lives OUTSIDE this repo, at `$STL_DATA_DIR` (default `../stl-hackathon-2026-grid-starter`).
- Never copy, commit or stage `.zst`, `.jsonl`, `.duckdb`, `.parquet`, `meta/` CSVs, or anything in `.cache/`.
- Before any commit, run `git diff --cached --name-only` and check nothing derived from the data is staged.
  Never use `git add -A` or `git add .`.

## Architecture
- `pipeline/ingest.py`: streams GRID feeds into `.cache/warroom.duckdb` (tables: games, draft, picks, objectives, series).
- `api/`: FastAPI service that queries DuckDB read-only. One module per feature (tendencies, fearless, simulator, winprob).
- `web/`: React + TypeScript (Vite). Calls the API only; no data files in the frontend.
- `model/`: win-probability training and evaluation scripts. Models are saved to `.cache/`.

## Conventions
- Join on IDs (team_id, player_id, game_id), never names. Team names change over time.
- Every insight returned by the API includes `n` (sample size), the time window and the games it came from.
- Use a 180-day lookback by default and weight recent patches more heavily.
- Roles come from `picks.role`; it is inferred, so don't add logic that assumes it is perfect.
- Draft order: seq 1-6 ban1, 7-12 pick1, 13-16 ban2, 17-20 pick2. Since 2026, side (blue/red) and draft order (first/second pick) are separate choices; never infer draft order from side. The team making seq 1 (and seq 7) drafts first.
- Fearless: a champion picked earlier in a series can't be picked again by either team in that series.
- Write tests for every query that produces an insight, using small hand-made DuckDB fixtures (never real data).
