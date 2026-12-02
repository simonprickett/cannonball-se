# Known Issues

## Leaderboard: the "Top 10" tables are empty until there are two or more games

Found 2026-12-02. On the Leaderboard dashboard, each of the six "hero" boards (highest scores, longest clean
streak, most vehicles overtaken, most crashes, slowest crash, fewest off-road incidents) shows rank 1 in the gold
tiles and lists only ranks 2 to 10 in the table below (`rn BETWEEN 2 AND HERO_TOP_N` in `dashboards/generate.py`).
With a single finished game in the time range (default `now/d`), the tiles show it but all six tables are blank,
which looks broken. The data and queries are fine: the live dashboard matches `leaderboard_dashboard.json`, and
every tile query returns the game when run against live Loki.

Options when we fix it (decision pending):
1. Leave it; it fills as games are played.
2. List ranks 1 to `HERO_TOP_N` in the tables (`BETWEEN 1 AND 10`), so rank 1 appears in both the tile and the table.
3. Hide the tables, or show a message, until there is a rank 2.

Planned for the next regular update of the project, after the 2026-12-02 demo. No change has been made.
