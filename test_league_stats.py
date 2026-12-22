from datetime import date

import pytest

from brolay_stats import HIT, MISS, Leg, Season, Week, spread_bucket
from league_stats import Game, League, rate, tally

BUF, NYJ, MIA, KC = "Buffalo Bills", "New York Jets", "Miami Dolphins", "Kansas City Chiefs"


def game(week, home, away, hs, as_, spread, total=44.5, kickoff="2026-09-13T13:00", neutral=False):
    return Game(week, str(week), kickoff, home, away, hs, as_, spread, total, neutral)


@pytest.fixture
def league():
    return League(2026, [
        game(1, BUF, NYJ, 27, 20, -3.5),                      # BUF fav covers (+3.5), over
        game(2, NYJ, BUF, 17, 20, 3.0),                       # BUF road fav by 3: push; under
        game(3, MIA, BUF, 31, 10, 10.5, kickoff="2026-09-27T20:20"),  # BUF -10.5 at MIA, dog wins outright
        game(4, KC, NYJ, 24, 21, -7.0, neutral=True),         # neutral site, KC fav fails to cover
    ])


def test_rate_and_tally():
    assert tally([1, -1, 0, 1]) == (2, 1, 1)
    assert rate((2, 1, 1)) == pytest.approx(2 / 3) and rate((0, 0, 3)) is None


def test_game_ats_and_sides(league):
    g1, g2, g3, g4 = league.games
    assert g1.favorite == BUF and g1.underdog == NYJ and g1.ats(BUF) == 1 and g1.ats(NYJ) == -1
    assert g2.favorite == BUF and g2.ats(BUF) == 0                      # won by exactly 3
    assert g3.favorite == BUF and g3.spread_for(BUF) == -10.5 and g3.ats(MIA) == 1
    assert g1.over == 1 and g2.over == -1
    assert g3.size == "10+" and g1.size == "3.5-6.5" and g2.size == "0-3" and g4.size == "7-9.5"
    assert g1.divisional and not g4.divisional
    assert spread_bucket(3) == "0-3" and spread_bucket(-7) == "7-9.5" and spread_bucket(None) is None


def test_team_board(league):
    b = {r["team"]: r for r in league.team_board()}
    assert b[BUF]["su"] == (2, 1, 0) and b[BUF]["ats"] == (1, 1, 1)
    assert b[BUF]["home"] == (1, 0, 0) and b[BUF]["away"] == (0, 1, 1)
    assert b[BUF]["fav"] == (1, 1, 1) and b[BUF]["dog"] == (0, 0, 0)
    assert b[BUF]["vs_line"] == pytest.approx((3.5 + 0 - 31.5) / 3)
    # neutral-site game counts for neither home nor away
    assert b[KC]["home"] == (0, 0, 0) and b[KC]["away"] == (0, 0, 0) and b[KC]["ats"] == (0, 1, 0)
    assert len(b) == 32 and b["Detroit Lions"]["games"] == 0


def test_buckets_situations_headline(league):
    big = next(r for r in league.spread_buckets() if r["bucket"] == "10+")
    assert big["games"] == 1 and big["fav_ats"] == (0, 1, 0) and big["fav_su"] == (0, 1, 0)
    sit = {r["label"]: r["rec"] for r in league.situations()}
    assert sit["Favorites"] == (1, 2, 1) and sit["Underdogs"] == (2, 1, 1)
    assert sit["Home teams"] == (2, 0, 1)            # neutral game excluded
    assert sit["Road favorites"] == (0, 1, 1)
    assert sit["Prime-time underdogs"] == (1, 0, 0)
    h = league.headline()
    assert h["upsets"] == 1 and h["fav_games"] == 4


def test_with_picks(league):
    legs = [Leg("Matt", "Buffalo Bills -3.5", "spread", -110, HIT, "vs New York Jets"),
            Leg("Dan", "Miami Dolphins +10.5", "spread", -110, HIT, "vs Buffalo Bills")]
    s = Season(2026, 10, ["Matt", "Dan"], [Week(1, date(2026, 9, 13), legs, 20)])
    b = {r["team"]: r for r in league.with_picks(s)}
    assert b[BUF]["backed"] == 1 and b[BUF]["faded"] == 1 and b[BUF]["backed_rec"] == (1, 0, 0)
    us = {r["label"]: r for r in league.us_vs_league(s)}
    assert us["Backing favorites"]["us"] == (1, 0, 0) and us["Backing underdogs"]["us"] == (1, 0, 0)
