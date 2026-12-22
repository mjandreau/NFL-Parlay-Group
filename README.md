# Pine Meadow Brolay Tracker

Weekly NFL parlay report for Matt, Dan, Dad and Nick: $10 each, one leg each, every Sunday.

The season lives in one JSON file. A script turns it into a PDF with the group's record,
bankroll, leaderboard, awards, betting trends and a page for every week.

**Latest report:** https://mjandreau.github.io/NFL-Parlay-Group/

## Setup

Python 3.12 or 3.13.

```
pip install reportlab matplotlib pytest tzdata
```

`tzdata` is only needed on Windows. For the logo on page 1, put `nfl_logo.png` next to the
scripts. It isn't in the repo, and without it the title prints on its own.

## Weekly routine

1. **Before kickoff:** add the week to `brolay_data.json`, with `"result": null` and
   `"score": null` on every leg.
2. **After the games:** fill in each leg's `result` and `score`.
3. **Update league results** (needs internet, takes a minute or two): `python fetch_league.py`
4. **Build the PDF** (close it first if it's open): `python build_report.py`
5. **Publish:** commit the PDF and both JSON files, then push to `main`. The site updates
   a minute or two later.

Or paste the picks and results to Claude in this folder and have it do steps 1-4.

## Data format

`brolay_data.json` has one entry per week and one leg per person:

```json
{
  "season": 2026,
  "stake_per_person": 10,
  "members": ["Matt", "Dan", "Dad", "Nick"],
  "weeks": [
    {
      "week": 2,
      "date": "2026-09-20",
      "legs": [
        {
          "person": "Matt",
          "pick": "Green Bay Packers -3.5",
          "opponent": "at New York Jets",
          "kickoff": "2026-09-20T13:00",
          "type": "spread",
          "odds": -110,
          "result": "miss",
          "score": "Packers 20, Jets 17 (OT)"
        }
      ]
    }
  ]
}
```

**Leg fields.** Any other key stops the build.

| Field | Required | Value |
|---|---|---|
| `person` | yes | Must match a name in `members`, or the leg is left off the leaderboard. |
| `pick` | yes | Full team name, then the line: `"Green Bay Packers -3.5"` or `"Green Bay Packers ML"`. Team stats depend on this format. |
| `type` | yes | Label such as `"spread"` or `"moneyline"`. Not used in the math. |
| `odds` | yes | American odds as a whole number: `-110`, `150`. |
| `result` | yes | `"hit"`, `"miss"`, `"push"`, or `null` while the game is open. |
| `opponent` | no | `"at New York Jets"` or `"vs Seattle Seahawks"`. Sets home or away. |
| `score` | no | Final score, or `null` until the game ends. |
| `kickoff` | no | Eastern time, `"2026-09-20T13:00"`. Legs without it are left out of the kickoff splits. |
| `neutral` | no | `true` for a neutral-site game, which counts as neither home nor away. |

**Optional week fields**

- `stake`: total wagered that week, if it isn't the usual $40.
- `note`: small print at the bottom of that week's page.

## Scoring rules

- **Price:** the product of each leg's decimal odds. Payout is the week's stake times that price.
- **Push:** the leg drops out and the rest still pay. If every leg pushes, the week is void
  and the stake comes back.
- **Loss:** the week is lost as soon as any leg misses, even with other legs still open.
- **Open week:** "Pays" assumes every open leg hits.
- **Leaderboard:** ranked by hit rate, then total hits. Pushes and open legs don't count
  toward hit rate or streaks.
- **Net and bankroll:** settled weeks only.
- **MVP:** the longest-odds leg that hit.
- **Blown Layup:** the safest-odds leg that missed.
- **Sole anchor:** the only miss in a losing week.

## What's in the report

| Section | Shows |
|---|---|
| Summary | Parlay record, money in and out, leaderboard, bankroll chart |
| Who picks well | Actual hit rate vs. what the odds implied, risk ranking, awards |
| Season picks | Every pick on one grid, colored by result |
| Who we bet on | Most-backed teams, each person's habits, divisions, teams nobody has backed |
| Betting splits | Hit rate by points, venue, spread size and kickoff window, vs. the 52.4% break-even at -110 |
| Team board* | All 32 teams' records against the spread, and how often we backed or faded each |
| League trends* | How favorites, home teams, overs and other situations have done |
| You vs. the board* | Our hit rate next to the league's on the same kinds of bet |
| Weekly pages | Each week's legs, price, payout and verdict, newest first |

\* Landscape pages built from `nfl_games.json`. Without that file the report skips them.

## Files

| File | Purpose |
|---|---|
| `brolay_data.json` | The season's picks and results |
| `nfl_games.json` | League scores and closing lines, written by `fetch_league.py` |
| `build_report.py` | Builds `Brolay_<season>.pdf` |
| `fetch_league.py` | Downloads finished regular-season games and DraftKings closing lines from ESPN |
| `brolay_stats.py` | Odds math and season stats |
| `league_stats.py` | Against-the-spread math for the league pages |
| `test_*.py` | Tests. Run with `python -m pytest -q` |
| `.github/workflows/pages.yml` | Publishes the newest committed PDF to GitHub Pages. It doesn't rebuild it. |
