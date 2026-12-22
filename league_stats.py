"""League-wide results against the spread, from nfl_games.json (see fetch_league.py).

Pure functions, no PDF code, so it can be tested alone. A record is a (wins, losses, pushes)
tuple; against the spread a "win" is a cover.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from brolay_stats import (DIVISION_OF, NFL_TEAMS, NIGHT, SPREAD_BUCKETS, Season, kickoff_slot,
                          spread_bucket)

COVER, PUSH_ATS, MISS_ATS = "cover", "push", "miss"
PRIME = {NIGHT, "Thursday night"}


def rate(rec: tuple[int, int, int]) -> float | None:
    w, l, _ = rec
    return w / (w + l) if w + l else None


def tally(results) -> tuple[int, int, int]:
    """Results are +1 (win/cover/over), -1 (loss/miss/under) or 0 (push/tie)."""
    results = list(results)
    return sum(r > 0 for r in results), sum(r < 0 for r in results), sum(r == 0 for r in results)


def sign(x: float) -> int:
    return (x > 0) - (x < 0)


@dataclass
class Game:
    week: int
    id: str
    kickoff: str
    home: str
    away: str
    home_score: int
    away_score: int
    home_spread: float | None
    total: float | None
    neutral: bool = False
    ot: bool = False

    def teams(self) -> tuple[str, str]:
        return self.home, self.away

    def opponent(self, team: str) -> str:
        return self.away if team == self.home else self.home

    def is_home(self, team: str) -> bool:
        return team == self.home

    def spread_for(self, team: str) -> float | None:
        if self.home_spread is None:
            return None
        return self.home_spread if self.is_home(team) else -self.home_spread

    def margin_for(self, team: str) -> int:
        m = self.home_score - self.away_score
        return m if self.is_home(team) else -m

    def ats_margin(self, team: str) -> float | None:
        """Points the team beat the spread by (negative: failed to cover)."""
        s = self.spread_for(team)
        return None if s is None else self.margin_for(team) + s

    def ats(self, team: str) -> int | None:
        """+1 cover, -1 miss, 0 push."""
        m = self.ats_margin(team)
        return None if m is None else sign(m)

    @property
    def favorite(self) -> str | None:
        if not self.home_spread:
            return None  # pick'em or no line
        return self.home if self.home_spread < 0 else self.away

    @property
    def underdog(self) -> str | None:
        f = self.favorite
        return None if f is None else self.opponent(f)

    @property
    def over(self) -> int | None:
        """+1 over, -1 under, 0 push."""
        if self.total is None:
            return None
        return sign(self.home_score + self.away_score - self.total)

    @property
    def slot(self) -> str | None:
        return kickoff_slot(self.kickoff)

    @property
    def size(self) -> str | None:
        return spread_bucket(self.home_spread)

    @property
    def divisional(self) -> bool:
        return DIVISION_OF.get(self.home) is not None and DIVISION_OF.get(self.home) == DIVISION_OF.get(self.away)


@dataclass
class League:
    season: int
    games: list[Game]
    fetched: str = ""

    @classmethod
    def load(cls, path: Path) -> "League":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(raw["season"], [Game(**g) for g in raw["games"]], raw.get("fetched", ""))

    @property
    def lined(self) -> list[Game]:
        return [g for g in self.games if g.home_spread is not None]

    def games_for(self, team: str) -> list[Game]:
        return [g for g in self.games if team in g.teams()]

    # ---- one row per team
    def team_board(self) -> list[dict]:
        rows = []
        for t in NFL_TEAMS:
            gs = self.games_for(t)
            lined = [g for g in gs if g.home_spread is not None]
            ats = lambda pred: tally(g.ats(t) for g in lined if pred(g))
            margins = [g.ats_margin(t) for g in lined]
            rows.append(dict(
                team=t, games=len(gs),
                su=tally(sign(g.margin_for(t)) for g in gs),
                ats=ats(lambda g: True),
                home=ats(lambda g: not g.neutral and g.is_home(t)),
                away=ats(lambda g: not g.neutral and not g.is_home(t)),
                fav=ats(lambda g: g.favorite == t),
                dog=ats(lambda g: g.underdog == t),
                vs_line=sum(margins) / len(margins) if margins else None,
                ou=tally(g.over for g in gs if g.over is not None),
            ))
        for r in rows:
            r["cover_rate"] = rate(r["ats"])
        return sorted(rows, key=lambda r: (-(r["cover_rate"] or 0), -(r["vs_line"] or 0), r["team"]))

    # ---- by spread size
    def spread_buckets(self) -> list[dict]:
        out = []
        for _, _, label in SPREAD_BUCKETS:
            gs = [g for g in self.lined if g.size == label and g.favorite]
            out.append(dict(
                bucket=label, games=len(gs),
                fav_ats=tally(g.ats(g.favorite) for g in gs),
                fav_su=tally(sign(g.margin_for(g.favorite)) for g in gs),
                avg_margin=sum(g.margin_for(g.favorite) for g in gs) / len(gs) if gs else None,
                avg_spread=sum(abs(g.home_spread) for g in gs) / len(gs) if gs else None,
            ))
        return out

    # ---- situations, from the side named in each row
    def situations(self) -> list[dict]:
        L = self.lined
        fav = lambda gs: tally(g.ats(g.favorite) for g in gs if g.favorite)
        dog = lambda gs: tally(g.ats(g.underdog) for g in gs if g.underdog)
        site = [g for g in L if not g.neutral]
        prime = [g for g in L if g.slot in PRIME]
        rows = [
            ("Who covers", "Favorites", fav(L)),
            ("Who covers", "Underdogs", dog(L)),
            ("Who covers", "Home teams", tally(g.ats(g.home) for g in site)),
            ("Who covers", "Road teams", tally(g.ats(g.away) for g in site)),
            ("Favorite by venue", "Home favorites", fav([g for g in site if g.favorite == g.home])),
            ("Favorite by venue", "Road favorites", fav([g for g in site if g.favorite == g.away])),
            ("Favorite by venue", "Home underdogs", dog([g for g in site if g.underdog == g.home])),
            ("Favorite by venue", "Road underdogs", dog([g for g in site if g.underdog == g.away])),
            ("Spot", "Prime-time favorites", fav(prime)),
            ("Spot", "Prime-time underdogs", dog(prime)),
            ("Spot", "Division-game underdogs", dog([g for g in L if g.divisional])),
            ("Totals", "Overs", tally(g.over for g in self.games if g.over is not None)),
            ("Totals", "Prime-time overs", tally(g.over for g in self.games if g.over is not None and g.slot in PRIME)),
        ]
        return [dict(group=a, label=b, rec=r, rate=rate(r)) for a, b, r in rows]

    def headline(self) -> dict:
        L = self.lined
        favs = [g for g in L if g.favorite]
        return dict(
            games=len(self.games),
            fav_ats=tally(g.ats(g.favorite) for g in favs),
            home_ats=tally(g.ats(g.home) for g in L if not g.neutral),
            overs=tally(g.over for g in self.games if g.over is not None),
            upsets=sum(g.margin_for(g.underdog) > 0 for g in favs),
            fav_games=len(favs),
        )

    def key_margins(self) -> list[tuple[str, int, int]]:
        """(label, games, total) for how close games finish."""
        n = len(self.games)
        m = [abs(g.home_score - g.away_score) for g in self.games]
        return [("Exactly 3", sum(x == 3 for x in m), n), ("Exactly 7", sum(x == 7 for x in m), n),
                ("3 or fewer", sum(x <= 3 for x in m), n), ("14 or more", sum(x >= 14 for x in m), n),
                ("Overtime", sum(g.ot for g in self.games), n)]

    # ---- our picks against the board
    def with_picks(self, season: Season) -> list[dict]:
        """Team board rows plus how often we backed or faded each team, and our record on them."""
        legs = season.all_legs
        out = []
        for r in self.team_board():
            backed = [l for l in legs if l.team == r["team"]]
            faded = [l for l in legs if l.opponent.endswith(r["team"])]
            out.append(dict(r, backed=len(backed), faded=len(faded),
                            backed_rec=(sum(l.result == "hit" for l in backed),
                                        sum(l.result == "miss" for l in backed),
                                        sum(l.result == "push" for l in backed))))
        return out

    def us_vs_league(self, season: Season) -> list[dict]:
        """Our leg record next to the league's for the same kind of bet."""
        legs = [l for l in season.all_legs if l.result in ("hit", "miss", "push")]
        ours = lambda pred: tally({"hit": 1, "miss": -1, "push": 0}[l.result] for l in legs if pred(l))
        sit = {r["label"]: r["rec"] for r in self.situations()}
        big = tally(g.ats(g.favorite) for g in self.lined if g.favorite and abs(g.home_spread) >= 7)
        rows = [
            ("Backing favorites", ours(lambda l: l.line is not None and l.line < 0), sit["Favorites"]),
            ("Backing underdogs", ours(lambda l: l.line is not None and l.line > 0), sit["Underdogs"]),
            ("Backing home teams", ours(lambda l: l.venue == "Home"), sit["Home teams"]),
            ("Backing road teams", ours(lambda l: l.venue == "Away"), sit["Road teams"]),
            ("Laying 7 or more", ours(lambda l: l.line is not None and l.line <= -7), big),
            ("Prime-time favorites", ours(lambda l: l.slot in PRIME and l.line is not None and l.line < 0),
             sit["Prime-time favorites"]),
            ("Prime-time underdogs", ours(lambda l: l.slot in PRIME and l.line is not None and l.line > 0),
             sit["Prime-time underdogs"]),
        ]
        return [dict(label=a, us=u, us_rate=rate(u), league=g, league_rate=rate(g)) for a, u, g in rows]
