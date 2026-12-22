"""Odds math and season statistics for the Brolay tracker.

Pure functions over the JSON data. No PDF code here so it can be tested alone.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

HIT, MISS, PUSH = "hit", "miss", "push"
NIGHT = "Night (SNF/MNF)"


# ---------------------------------------------------------------- odds math
def to_decimal(odds: int) -> float:
    """American odds to decimal multiplier (stake included)."""
    return 1 + odds / 100 if odds > 0 else 1 + 100 / abs(odds)


def implied_prob(odds: int) -> float:
    return 100 / (odds + 100) if odds > 0 else abs(odds) / (abs(odds) + 100)


def decimal_to_american(dec: float) -> int:
    if dec >= 2:
        return round((dec - 1) * 100)
    return -round(100 / (dec - 1))


def fmt_american(odds: int) -> str:
    return f"+{odds}" if odds > 0 else str(odds)


# -------------------------------------------------------------------- teams
NFL_DIVISIONS = {
    "AFC East": ["Buffalo Bills", "Miami Dolphins", "New England Patriots", "New York Jets"],
    "AFC North": ["Baltimore Ravens", "Cincinnati Bengals", "Cleveland Browns", "Pittsburgh Steelers"],
    "AFC South": ["Houston Texans", "Indianapolis Colts", "Jacksonville Jaguars", "Tennessee Titans"],
    "AFC West": ["Denver Broncos", "Kansas City Chiefs", "Las Vegas Raiders", "Los Angeles Chargers"],
    "NFC East": ["Dallas Cowboys", "New York Giants", "Philadelphia Eagles", "Washington Commanders"],
    "NFC North": ["Chicago Bears", "Detroit Lions", "Green Bay Packers", "Minnesota Vikings"],
    "NFC South": ["Atlanta Falcons", "Carolina Panthers", "New Orleans Saints", "Tampa Bay Buccaneers"],
    "NFC West": ["Arizona Cardinals", "Los Angeles Rams", "San Francisco 49ers", "Seattle Seahawks"],
}
NFL_TEAMS = sorted(t for teams in NFL_DIVISIONS.values() for t in teams)
DIVISION_OF = {t: d for d, teams in NFL_DIVISIONS.items() for t in teams}
_LINE = re.compile(r"^(?:[+-]?\d+(?:\.\d+)?|ML|PK|PICK)$", re.IGNORECASE)


def split_pick(pick: str) -> tuple[str, float | None]:
    """"Denver Broncos -2.5" -> ("Denver Broncos", -2.5); "Bills ML" -> ("Bills", None)."""
    head, _, last = pick.strip().rpartition(" ")
    if not head or not _LINE.match(last):
        return pick.strip(), None
    up = last.upper()
    return head, (0.0 if up in ("PK", "PICK") else None if up == "ML" else float(last))


SLOTS = ["Morning (intl)", "1 PM", "4 PM", NIGHT, "Thursday night", "Saturday", "Other"]
SPREAD_BUCKETS = [(0, 3, "0-3"), (3.5, 6.5, "3.5-6.5"), (7, 9.5, "7-9.5"), (10, 99, "10+")]


def kickoff_slot(kickoff: str | None) -> str | None:
    """Eastern kickoff "2026-10-11T13:00" -> 1 PM, 4 PM, Night (SNF/MNF), Morning (intl), Thursday night..."""
    if not kickoff:
        return None
    ko = datetime.fromisoformat(kickoff)
    day = ko.strftime("%a")
    if day == "Sun":
        return "Morning (intl)" if ko.hour < 12 else "1 PM" if ko.hour < 16 else "4 PM" if ko.hour < 19 else NIGHT
    return {"Mon": NIGHT, "Thu": "Thursday night", "Sat": "Saturday"}.get(day, "Other")


def spread_bucket(points: float | None) -> str | None:
    """Size of a spread regardless of side: 0-3, 3.5-6.5, 7-9.5, 10+."""
    if points is None:
        return None
    a = abs(points)
    return next(label for lo, hi, label in SPREAD_BUCKETS if a <= hi)


def short_team(team: str) -> str:
    """Nickname only: "San Francisco 49ers" -> "49ers"."""
    return team.split()[-1]


# ------------------------------------------------------------------- models
@dataclass
class Leg:
    person: str
    pick: str
    type: str
    odds: int
    result: str | None  # hit | miss | push | None (pending)
    opponent: str = ""  # "at New York Jets" / "vs Seattle Seahawks"
    score: str | None = None  # final score of the game, None until it ends
    kickoff: str | None = None  # Eastern time, "2026-10-11T13:00"
    neutral: bool = False  # neutral-site game (e.g. international): neither home nor away

    @property
    def slot(self) -> str | None:
        return kickoff_slot(self.kickoff)

    @property
    def size(self) -> str | None:
        return spread_bucket(self.line)

    @property
    def points(self) -> str | None:
        """Getting points (+), laying points (-), or pick'em."""
        if self.line is None:
            return None
        return "+ points" if self.line > 0 else "- points" if self.line < 0 else "Pick'em"

    @property
    def decimal(self) -> float:
        return to_decimal(self.odds)

    @property
    def implied(self) -> float:
        return implied_prob(self.odds)

    @property
    def settled(self) -> bool:
        return self.result in (HIT, MISS)

    @property
    def team(self) -> str:
        """The team backed: the pick with any trailing line ("-3.5", "+6", "ML") dropped."""
        return split_pick(self.pick)[0]

    @property
    def line(self) -> float | None:
        """Spread on the pick, or None for a moneyline / unparsed pick."""
        return split_pick(self.pick)[1]

    @property
    def venue(self) -> str | None:
        if self.neutral:
            return "Neutral site"
        return {True: "Home", False: "Away"}.get(self.home)

    @property
    def home(self) -> bool | None:
        if self.neutral:
            return None
        if self.opponent.startswith("vs "):
            return True
        if self.opponent.startswith("at "):
            return False
        return None


@dataclass
class Week:
    week: int
    date: date
    legs: list[Leg]
    stake: float
    note: str = ""

    @property
    def status(self) -> str:
        """won | lost | pending | void (every leg pushed)."""
        results = [l.result for l in self.legs]
        if MISS in results:
            return "lost"
        if None in results:
            return "pending"
        if all(r == PUSH for r in results):
            return "void"
        return "won"

    @property
    def combined_decimal(self) -> float:
        """Pushed legs drop out; pending legs count as if they hit."""
        dec = 1.0
        for l in self.legs:
            if l.result != PUSH:
                dec *= l.decimal
        return dec

    @property
    def combined_american(self) -> int:
        return decimal_to_american(self.combined_decimal)

    @property
    def potential_payout(self) -> float:
        return self.stake * self.combined_decimal

    @property
    def payout(self) -> float | None:
        if self.status == "won":
            return self.potential_payout
        if self.status == "void":
            return self.stake
        if self.status == "lost":
            return 0.0
        return None

    @property
    def net(self) -> float | None:
        return None if self.payout is None else self.payout - self.stake

    @property
    def anchors(self) -> list[Leg]:
        return [l for l in self.legs if l.result == MISS]

    @property
    def mvp(self) -> Leg | None:
        hits = [l for l in self.legs if l.result == HIT]
        return min(hits, key=lambda l: l.implied) if hits else None

    @property
    def blown_layup(self) -> Leg | None:
        misses = [l for l in self.legs if l.result == MISS]
        return max(misses, key=lambda l: l.implied) if misses else None


@dataclass
class Season:
    year: int
    stake_per_person: float
    members: list[str]
    weeks: list[Week] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path) -> "Season":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        members = raw["members"]
        stake = raw["stake_per_person"] * len(members)
        weeks = []
        for w in raw["weeks"]:
            legs = [Leg(**l) for l in w["legs"]]
            weeks.append(Week(w["week"], date.fromisoformat(w["date"]), legs,
                              w.get("stake", stake), w.get("note", "")))
        weeks.sort(key=lambda w: w.week)
        return cls(raw["season"], raw["stake_per_person"], members, weeks)

    # ---- group totals
    @property
    def settled_weeks(self) -> list[Week]:
        return [w for w in self.weeks if w.status in ("won", "lost", "void")]

    def record(self) -> dict:
        wins = sum(w.status == "won" for w in self.weeks)
        losses = sum(w.status == "lost" for w in self.weeks)
        pending = sum(w.status == "pending" for w in self.weeks)
        wagered = sum(w.stake for w in self.weeks)
        paid = sum(w.payout for w in self.settled_weeks)
        settled_stake = sum(w.stake for w in self.settled_weeks)
        return dict(wins=wins, losses=losses, pending=pending, wagered=wagered,
                    paid_out=paid, net=paid - settled_stake,
                    at_risk=wagered - settled_stake)

    def cumulative_net(self) -> list[tuple[int, float]]:
        total, out = 0.0, []
        for w in self.weeks:
            if w.net is None:
                break
            total += w.net
            out.append((w.week, total))
        return out

    # ---- per person
    def legs_for(self, person: str) -> list[Leg]:
        return [l for w in self.weeks for l in w.legs if l.person == person]

    def person_stats(self, person: str) -> dict:
        legs = self.legs_for(person)
        hits = sum(l.result == HIT for l in legs)
        misses = sum(l.result == MISS for l in legs)
        pushes = sum(l.result == PUSH for l in legs)
        pending = sum(l.result is None for l in legs)
        settled = [l for l in legs if l.settled]
        rate = hits / len(settled) if settled else None
        avg_implied = sum(l.implied for l in legs) / len(legs) if legs else None
        avg_odds = decimal_to_american(sum(l.decimal for l in legs) / len(legs)) if legs else None
        mvps = sum(1 for w in self.weeks if w.mvp and w.mvp.person == person)
        blown_layups = sum(1 for w in self.weeks
                           if w.blown_layup and w.blown_layup.person == person)
        anchors = sum(1 for w in self.weeks if w.status == "lost"
                      and [a.person for a in w.anchors] == [person])
        return dict(person=person, hits=hits, misses=misses, pushes=pushes,
                    pending=pending, rate=rate, avg_implied=avg_implied,
                    avg_odds=avg_odds, mvps=mvps, blown_layups=blown_layups, sole_anchors=anchors,
                    current_streak=current_streak(settled),
                    longest_hit_streak=longest_streak(settled, HIT))

    # ---- who we bet on
    @property
    def all_legs(self) -> list[Leg]:
        return [l for w in self.weeks for l in w.legs]

    def team_table(self) -> list[dict]:
        """One row per team backed: legs, record, and who backed it. Most-backed first."""
        rows: dict[str, dict] = {}
        for l in self.all_legs:
            r = rows.setdefault(l.team, dict(team=l.team, legs=0, hits=0, misses=0, pushes=0,
                                             by_person=Counter()))
            r["legs"] += 1
            r["hits"] += l.result == HIT
            r["misses"] += l.result == MISS
            r["pushes"] += l.result == PUSH
            r["by_person"][l.person] += 1
        return sorted(rows.values(), key=lambda r: (-r["legs"], -r["hits"], r["team"]))

    def dispersion(self, top_n: int = 5) -> dict:
        """How spread out the picks are across the league."""
        table = self.team_table()
        n = len(self.all_legs)
        backed = {r["team"] for r in table}
        top = sum(r["legs"] for r in table[:top_n])
        return dict(legs=n, teams_backed=len(backed), league=len(NFL_TEAMS),
                    never_backed=[t for t in NFL_TEAMS if t not in backed],
                    top_n=top_n, top_share=top / n if n else None,
                    even_top_share=min(top_n / len(NFL_TEAMS), 1.0),
                    most_backed=table[0] if table else None)

    def habits(self, person: str) -> dict:
        """A person's picking tendencies: variety, go-to team, favorites, home teams."""
        legs = self.legs_for(person)
        counts = Counter(l.team for l in legs)
        # go-to teams: every team tied for most-backed, if any was backed twice. Most recent first.
        go_to = []
        top = max(counts.values(), default=0)
        if top > 1:
            for team in dict.fromkeys(l.team for l in reversed(legs) if counts[l.team] == top):
                mine = [l for l in legs if l.team == team]
                go_to.append(dict(team=team, legs=top, hits=sum(l.result == HIT for l in mine),
                                  misses=sum(l.result == MISS for l in mine)))
        lined = [l for l in legs if l.line is not None]
        sided = [l for l in legs if l.home is not None]
        return dict(person=person, legs=len(legs), teams=len(counts), repeats=len(legs) - len(counts),
                    go_to=go_to,
                    fav_share=sum(l.line < 0 for l in lined) / len(lined) if lined else None,
                    home_share=sum(l.home for l in sided) / len(sided) if sided else None)

    def splits(self) -> list[dict]:
        """Records by situation: points, venue, kickoff window.

        One row per bucket that has legs, grouped and in a fixed order:
        dict(group, label, legs, hits, misses, pushes, rate, by_person={name: (hits, misses, pushes)}).
        """
        groups = [("Points", "points", ["+ points", "- points", "Pick'em"]),
                  ("Venue", "venue", ["Home", "Away", "Neutral site"]),
                  ("Spread size", "size", [b[2] for b in SPREAD_BUCKETS]),
                  ("Kickoff", "slot", SLOTS)]
        out = []
        for group, attr, order in groups:
            for label in order:
                ls = [l for l in self.all_legs if getattr(l, attr) == label]
                if not ls:
                    continue
                rec = lambda xs: (sum(x.result == HIT for x in xs), sum(x.result == MISS for x in xs),
                                  sum(x.result == PUSH for x in xs))
                h, m, p = rec(ls)
                out.append(dict(group=group, label=label, legs=len(ls), hits=h, misses=m, pushes=p,
                                rate=h / (h + m) if h + m else None,
                                by_person={pp: rec([l for l in ls if l.person == pp]) for pp in self.members}))
        return out

    def division_table(self) -> list[dict]:
        n = len(self.all_legs)
        out = []
        for div in NFL_DIVISIONS:
            ls = [l for l in self.all_legs if DIVISION_OF.get(l.team) == div]
            out.append(dict(division=div, legs=len(ls), share=len(ls) / n if n else None,
                            hits=sum(l.result == HIT for l in ls), misses=sum(l.result == MISS for l in ls)))
        return sorted(out, key=lambda r: (-r["legs"], r["division"]))

    def leaderboard(self) -> list[dict]:
        rows = [self.person_stats(p) for p in self.members]
        return sorted(rows, key=lambda r: (-(r["rate"] if r["rate"] is not None else -1),
                                           -r["hits"], r["person"]))


# ------------------------------------------------------------------ streaks
def current_streak(settled: list[Leg]) -> str:
    """Return W3, L1 or a dash, over settled legs in week order."""
    if not settled:
        return "-"
    last = settled[-1].result
    n = 0
    for l in reversed(settled):
        if l.result != last:
            break
        n += 1
    return f"{'W' if last == HIT else 'L'}{n}"


def longest_streak(settled: list[Leg], kind: str) -> int:
    best = run = 0
    for l in settled:
        run = run + 1 if l.result == kind else 0
        best = max(best, run)
    return best
