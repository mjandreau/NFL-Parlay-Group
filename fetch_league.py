"""Download every finished regular-season NFL game, with closing lines, into nfl_games.json.

Usage:  python fetch_league.py [season]       (default: the season in brolay_data.json)

Source: ESPN's public scoreboard API for scores, kickoff and venue, and ESPN's odds feed
for the DraftKings closing spread and total. Run it after each week's games, then
`python build_report.py`. The report itself never touches the network.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).parent
OUT = HERE / "nfl_games.json"
ET = ZoneInfo("America/New_York")
SCOREBOARD = ("https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"
              "?dates={season}&seasontype=2&week={week}")
ODDS = ("https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/events/{id}"
        "/competitions/{id}/odds")
WEEKS = range(1, 19)


def get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "brolay-report"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            if attempt == 2:
                raise
            time.sleep(1.5 * (attempt + 1))


def _num(x) -> float | None:
    try:
        return float(str(x).replace("+", ""))
    except (TypeError, ValueError):
        return None


def closing_lines(event_id: str) -> tuple[float | None, float | None]:
    """(home closing spread, closing total) from the first odds provider, or Nones."""
    items = get(ODDS.format(id=event_id)).get("items", [])
    if not items:
        return None, None
    it = items[0]
    spread = _num(it.get("homeTeamOdds", {}).get("close", {}).get("pointSpread", {}).get("american"))
    if spread is None:  # fall back to the current line if no close is recorded
        spread = _num(it.get("spread"))
    total_close = it.get("close", {}).get("total", {})
    total = _num(total_close.get("american") or total_close.get("alternateDisplayValue"))
    if total is None:
        total = _num(it.get("overUnder"))
    return spread, total


def fetch(season: int) -> list[dict]:
    games = []
    for week in WEEKS:
        board = get(SCOREBOARD.format(season=season, week=week))
        for ev in board.get("events", []):
            c = ev["competitions"][0]
            if c["status"]["type"]["name"] != "STATUS_FINAL":
                continue
            side = {x["homeAway"]: x for x in c["competitors"]}
            spread, total = closing_lines(ev["id"])
            games.append(dict(
                week=week, id=ev["id"],
                kickoff=datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(ET)
                .strftime("%Y-%m-%dT%H:%M"),
                home=side["home"]["team"]["displayName"], away=side["away"]["team"]["displayName"],
                home_score=int(side["home"]["score"]), away_score=int(side["away"]["score"]),
                home_spread=spread, total=total,
                neutral=bool(c.get("neutralSite")), ot=c["status"].get("period", 4) > 4,
            ))
        print(f"week {week}: {sum(g['week'] == week for g in games)} final games", flush=True)
    return games


if __name__ == "__main__":
    season = int(sys.argv[1]) if len(sys.argv) > 1 else json.loads(
        (HERE / "brolay_data.json").read_text(encoding="utf-8"))["season"]
    games = fetch(season)
    OUT.write_text(json.dumps(dict(season=season, source="ESPN scoreboard + DraftKings closing lines",
                                   fetched=datetime.now(ET).strftime("%Y-%m-%d %H:%M ET"),
                                   games=games), indent=1) + "\n", encoding="utf-8")
    missing = sum(g["home_spread"] is None for g in games)
    print(f"wrote {OUT.name}: {len(games)} games, {missing} without a closing spread")
