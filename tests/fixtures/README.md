# Fixture payloads

- `league_info.json` — real payload captured from the SSR tier (Premier League
  overview page `https://www.fotmob.com/leagues/47/overview`).
- `team.json` — real payload captured from the SSR tier (Arsenal overview page
  `https://www.fotmob.com/teams/9825/overview`).
- `player.json` — real payload captured from the SSR tier (player 664500
  overview page `https://www.fotmob.com/players/664500/overview`).

Standings and fixtures are subtrees of the league payload
(`table[0].data.table.all` and `fixtures.allMatches`). Search and the stats
endpoints have no SSR page, so no fixture files were created for them.
