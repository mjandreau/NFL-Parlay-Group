from datetime import date
import pytest
from brolay_stats import (Leg, Week, Season, NFL_TEAMS, split_pick, to_decimal, implied_prob, decimal_to_american,
                          fmt_american, current_streak, longest_streak, HIT, MISS, PUSH)


def leg(person, odds, result=None):
    return Leg(person, f"{person} pick", "spread", odds, result)


def test_odds_conversions():
    assert to_decimal(-110) == pytest.approx(1.9091, abs=1e-4)
    assert to_decimal(150) == 2.5
    assert implied_prob(-110) == pytest.approx(0.5238, abs=1e-4)
    assert implied_prob(150) == pytest.approx(0.4)
    assert decimal_to_american(2.5) == 150
    assert decimal_to_american(1.9091) == -110
    assert fmt_american(150) == "+150" and fmt_american(-110) == "-110"


def test_week1_parlay_price():
    w = Week(1, date(2026, 9, 13), [leg("Matt", -105), leg("Dad", -104),
                                    leg("Nick", -113), leg("Dan", -110)], 40)
    assert w.status == "pending"
    assert w.combined_decimal == pytest.approx(13.781, abs=0.01)
    assert w.combined_american == 1278
    assert w.potential_payout == pytest.approx(551.25, abs=0.5)
    assert w.payout is None and w.net is None


def test_won_lost_push_void():
    won = Week(1, date(2026, 9, 13), [leg("A", -110, HIT), leg("B", 100, HIT)], 40)
    assert won.status == "won"
    assert won.payout == pytest.approx(40 * 1.9091 * 2, abs=0.05)
    lost = Week(2, date(2026, 9, 20), [leg("A", -110, HIT), leg("B", 100, MISS), leg("C", 100, None)], 40)
    assert lost.status == "lost" and lost.payout == 0 and lost.net == -40
    assert [a.person for a in lost.anchors] == ["B"]
    pushed = Week(3, date(2026, 9, 27), [leg("A", -110, HIT), leg("B", 100, PUSH)], 40)
    assert pushed.status == "won"
    assert pushed.payout == pytest.approx(40 * 1.9091, abs=0.05)
    void = Week(4, date(2026, 10, 4), [leg("A", -110, PUSH), leg("B", 100, PUSH)], 40)
    assert void.status == "void" and void.net == 0


def test_mvp_and_blown_layup():
    w = Week(1, date(2026, 9, 13), [leg("A", -200, HIT), leg("B", 250, HIT),
                                    leg("C", -150, MISS), leg("D", 120, MISS)], 40)
    assert w.mvp.person == "B"   # longest odds that hit
    assert w.blown_layup.person == "C"  # safest pick that missed


def test_split_pick():
    assert split_pick("Denver Broncos -2.5") == ("Denver Broncos", -2.5)
    assert split_pick("San Francisco 49ers +6") == ("San Francisco 49ers", 6.0)
    assert split_pick("Buffalo Bills ML") == ("Buffalo Bills", None)
    assert split_pick("Chiefs PK") == ("Chiefs", 0.0)
    assert split_pick("Detroit Lions") == ("Detroit Lions", None)
    assert len(NFL_TEAMS) == 32


def tleg(person, pick, result, opponent="vs Somebody"):
    return Leg(person, pick, "spread", -110, result, opponent)


def test_team_table_dispersion_and_habits():
    w1 = Week(1, date(2026, 9, 13), [tleg("A", "Washington Commanders -3", HIT),
                                     tleg("B", "Chicago Bears +2.5", MISS, "at X")], 40)
    w2 = Week(2, date(2026, 9, 20), [tleg("A", "Washington Commanders +1", MISS, "at X"),
                                     tleg("B", "Chicago Bears -1", HIT)], 40)
    w3 = Week(3, date(2026, 9, 27), [tleg("A", "Washington Commanders -7", HIT),
                                     tleg("B", "Detroit Lions -4", PUSH)], 40)
    s = Season(2026, 10, ["A", "B"], [w1, w2, w3])
    table = s.team_table()
    assert [(r["team"], r["legs"], r["hits"], r["misses"]) for r in table] == [
        ("Washington Commanders", 3, 2, 1), ("Chicago Bears", 2, 1, 1), ("Detroit Lions", 1, 0, 0)]
    assert table[0]["by_person"] == {"A": 3}
    d = s.dispersion(top_n=2)
    assert d["teams_backed"] == 3 and len(d["never_backed"]) == 29
    assert d["top_share"] == pytest.approx(5 / 6)
    a = s.habits("A")
    assert a["teams"] == 1 and a["repeats"] == 2
    assert a["go_to"] == [dict(team="Washington Commanders", legs=3, hits=2, misses=1)]
    assert a["fav_share"] == pytest.approx(2 / 3) and a["home_share"] == pytest.approx(2 / 3)
    assert [g["team"] for g in s.habits("B")["go_to"]] == ["Chicago Bears"]
    # no repeats -> no go-to team; ties -> all of them, most recent first
    w4 = Week(4, date(2026, 10, 4), [tleg("C", "Bills -3", HIT), tleg("C", "Jets +3", MISS)], 40)
    w5 = Week(5, date(2026, 10, 11), [tleg("C", "Jets -1", HIT), tleg("C", "Bills +2", MISS)], 40)
    assert Season(2026, 10, ["C"], [w4]).habits("C")["go_to"] == []
    assert [g["team"] for g in Season(2026, 10, ["C"], [w4, w5]).habits("C")["go_to"]] == ["Bills", "Jets"]
    divs = {r["division"]: r["legs"] for r in s.division_table()}
    assert divs["NFC East"] == 3 and divs["NFC North"] == 3 and divs["AFC West"] == 0


def kleg(person, pick, result, kickoff, opponent="vs X", neutral=False):
    return Leg(person, pick, "spread", -110, result, opponent, None, kickoff, neutral)


def test_slots_points_and_venue():
    assert kleg("A", "Bills -3", HIT, "2026-09-13T13:00").slot == "1 PM"
    assert kleg("A", "Bills -3", HIT, "2026-09-13T16:25").slot == "4 PM"
    assert kleg("A", "Bills -3", HIT, "2026-09-13T20:20").slot == "Night (SNF/MNF)"
    assert kleg("A", "Bills -3", HIT, "2026-09-14T20:15").slot == "Night (SNF/MNF)"  # Monday
    assert kleg("A", "Bills -3", HIT, "2026-10-04T09:30").slot == "Morning (intl)"
    assert kleg("A", "Bills -3", HIT, "2026-09-10T20:20").slot == "Thursday night"
    assert kleg("A", "Bills -3", HIT, None).slot is None
    assert kleg("A", "Bills +3", HIT, None).points == "+ points"
    assert kleg("A", "Bills -3", HIT, None).points == "- points"
    assert kleg("A", "Bills ML", HIT, None).points is None
    assert kleg("A", "Bills -3", HIT, None, "at Y").venue == "Away"
    n = kleg("A", "Bills -3", HIT, None, "vs Y", neutral=True)
    assert n.venue == "Neutral site" and n.home is None


def test_splits():
    w1 = Week(1, date(2026, 9, 13), [kleg("A", "Bills +3", HIT, "2026-09-13T13:00"),
                                     kleg("B", "Jets -3", MISS, "2026-09-13T16:05", "at Z")], 40)
    w2 = Week(2, date(2026, 9, 20), [kleg("A", "Bills +1", MISS, "2026-09-20T13:00", "at Z"),
                                     kleg("B", "Jets -2", PUSH, "2026-09-21T20:15")], 40)
    rows = {(r["group"], r["label"]): r for r in Season(2026, 10, ["A", "B"], [w1, w2]).splits()}
    assert [k for k in rows] == [("Points", "+ points"), ("Points", "- points"), ("Venue", "Home"),
                                 ("Venue", "Away"), ("Spread size", "0-3"),
                                 ("Kickoff", "1 PM"), ("Kickoff", "4 PM"),
                                 ("Kickoff", "Night (SNF/MNF)")]
    plus = rows[("Points", "+ points")]
    assert (plus["hits"], plus["misses"], plus["rate"]) == (1, 1, 0.5)
    assert plus["by_person"] == {"A": (1, 1, 0), "B": (0, 0, 0)}
    minus = rows[("Points", "- points")]
    assert (minus["misses"], minus["pushes"], minus["rate"]) == (1, 1, 0.0)
    assert rows[("Kickoff", "Night (SNF/MNF)")]["rate"] is None  # only a push: no settled legs


def test_streaks():
    legs = [leg("A", -110, HIT), leg("A", -110, HIT), leg("A", -110, MISS), leg("A", -110, HIT)]
    assert current_streak(legs) == "W1"
    assert longest_streak(legs, HIT) == 2
    assert current_streak([]) == "-"
    assert current_streak(legs[:3]) == "L1"
