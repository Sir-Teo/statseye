"""A night replayed as one page: the numbers it shows, and what each of them rests on."""

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from statseye import Ledger
from statseye.engine.future import EventKey, Unsupported
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.season import dashboard, synthetic
from statseye.engine.season.__main__ import main
from statseye.engine.season.change import SeasonComparison
from statseye.engine.season.night import archived, invented
from statseye.engine.season.outlook import SeasonFuture
from statseye.engine.season.page import render
from statseye.engine.season.providers import Matchup
from statseye.engine.season.questions import next_games, rooting, wanted, ways
from statseye.engine.season.story import Attacks
from statseye.engine.trajectory import Attack, Possessions, play

DATA = Path(os.environ.get("STATSEYE_DATA", ".data"))
DRAWS = 600


def when(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


class Replayed:
    """Two games at once of a small invented season, projected every two minutes."""

    def __init__(self, path, until=None, **how):
        self.ledger = Ledger(path)
        self.night = invented(self.ledger, synthetic.four(), games=2)
        self.projector = self.night.projector(draws=DRAWS, seed=5, keep=4)
        for at in self.night.times(120)[:until]:
            self.projector.at(at)
        self.body = dashboard.gather(self.night, self.projector, **how)


@pytest.fixture(scope="module")
def shown(tmp_path_factory):
    held = Replayed(tmp_path_factory.mktemp("night") / "n.sqlite")
    yield held
    held.ledger.close()


# The night itself.


def test_the_same_records_give_the_same_document(shown, tmp_path):
    again = Replayed(tmp_path / "n.sqlite")
    again.ledger.close()
    assert again.body == shown.body
    other = Replayed(tmp_path / "o.sqlite", focus="Corran", together=list(shown.night.games[:1]))
    other.ledger.close()
    assert other.body["focus"] == "corran" and other.body["id"] != shown.body["id"]
    assert other.body["moments"][0]["together"]["games"] == list(shown.night.games[:1])


def test_another_process_gives_the_same_document(tmp_path):
    """Nothing in it goes by the order of a set, which each process has its own."""
    ids = set()
    for salt in ("1", "2", "3", "4"):
        told = subprocess.run(
            [sys.executable, "-m", "statseye.engine.season", "night", "--size", "four",
             "--draws", "60", "--every", "900", "--out", str(tmp_path / salt)],
            env={**os.environ, "PYTHONHASHSEED": salt,
                 "PYTHONPATH": str(Path(dashboard.__file__).parents[3])},
            capture_output=True, text=True,
        )  # fmt: skip
        assert told.returncode == 0, told.stderr
        ids.add(json.loads((tmp_path / salt / "dashboard.json").read_text())["id"])
    assert len(ids) == 1


def test_what_was_shown_early_does_not_depend_on_what_came_later(shown, tmp_path):
    early = Replayed(tmp_path / "n.sqlite", until=34)
    early.ledger.close()
    assert early.body["projections"] == shown.body["projections"][:34]
    for team, held in shown.body["chances"].items():
        for what, told in held.items():
            assert early.body["chances"][team][what] == told[:34]
    last = when(early.body["projections"][-1]["at"])
    for id, game in shown.body["games"].items():
        then = [r for r in game["rows"] if when(r["at"]) <= last]
        kept = early.body["games"][id]["rows"]
        # Which possession an action was in is told with all the game in hand.
        bare = lambda rows: [{k: v for k, v in r.items() if k != "unit"} for r in rows]  # noqa: E731
        assert bare(kept) == bare(then)
    assert not early.body["found"] and shown.body["found"]


def test_each_game_stands_at_a_projection_where_its_last_arrival_left_it(shown):
    seen = 0
    for p in shown.body["projections"]:
        for id, live in p["live"].items():
            rows = [r for r in shown.body["games"][id]["rows"] if when(r["at"]) <= when(p["at"])]
            home, away, period, clock, chance, _, last = live
            row = rows[-1]
            assert (row["home"], row["away"], row["period"], row["clock"]) == (
                home, away, period, clock,
            )  # fmt: skip
            assert row["chance"] == pytest.approx(chance, abs=1e-5)
            assert last is not None
            seen += 1
    assert seen > 60


def test_every_chance_is_the_projections_own(shown):
    ties = 0
    for n, p in enumerate(shown.projector.projections):
        for team in shown.night.records.competition.ids:
            for what in shown.body["main"]:
                told = shown.body["chances"][team][what][n]
                if p.refused:
                    assert told is None
                else:
                    chance, unresolved = told if isinstance(told, list) else (told, 0)
                    own = p.answer(team, what)
                    assert chance == pytest.approx(own.probability, abs=1e-5)
                    assert unresolved == pytest.approx(own.unresolved, abs=1e-5)
                    ties += bool(unresolved)
    assert ties


def test_what_was_made_to_go_wrong_is_seen(shown):
    body, (first, second) = shown.body, shown.night.games
    assert len(body["planned"]) == 3
    kinds = {(f[0], f[1]) for p in body["projections"] for f in p["flags"]}
    assert ("quiet", second) in kinds
    refused = [p for p in body["projections"] if p["refused"]]
    assert refused and all(second in p["refused"] for p in refused)
    assert not body["projections"][-1]["refused"]  # The result came, and it went on.
    assert [(f["fixture"], f["matters"]) for f in body["found"]] == [(first, True), (first, False)]
    said = [i for r in body["games"][first]["rows"] for i in r["items"] if i["said"] == "corrected"]
    assert len(said) == 2 and {i["points"] for i in said} == {0, 2}
    assert ["another name"] in [i.get("who") for i in said]
    changed = [r for r in body["games"][first]["rows"] if any(i in said for i in r["items"])]
    assert when(changed[0]["at"]) > when(said[0]["happened"]) + timedelta(minutes=14)


def test_a_night_goes_into_a_ledger_of_its_own_and_has_games_enough(tmp_path):
    with Ledger(tmp_path / "n.sqlite") as ledger:
        with pytest.raises(Unsupported, match="not 3 games left that no team plays two of"):
            invented(ledger, synthetic.four(), games=3)
        with pytest.raises(Unsupported, match="not 0 games"):
            invented(ledger, synthetic.four(), games=0)
        assert not ledger.watermark
        night = invented(ledger, synthetic.four())
        assert len(night.games) == 1
        with pytest.raises(ValueError, match="a new ledger of its own"):
            invented(ledger, synthetic.four())
        with pytest.raises(ValueError, match="a new ledger of its own"):
            archived(ledger, "2026-04-12", data="none", plays="none")
        with pytest.raises(ValueError, match="above zero"):
            night.times(0)
        times = night.times(600)
        assert times[0] < night.start < night.end < times[-1]
        assert times == sorted(set(times))
        projector = night.projector(draws=50)
        with pytest.raises(Unsupported, match="no projection"):
            dashboard.gather(night, projector)
        projector.at(times[0])
        with pytest.raises(ValueError, match="first and a last"):
            dashboard.gather(night, projector, moments=1)


# What the moments answer.


def test_what_each_game_is_worth_is_what_rooting_says(shown):
    place = shown.body["moments"][0]
    future = shown.projector.future(shown.projector.projections[place["projection"]])
    for team in future.competition.ids:
        told = rooting(future, team)
        for r in told:
            worth = place["worth"][r.fixture]["by"][team]["champion"]
            assert worth["swing"] == pytest.approx(r.swing, abs=1e-5)
            assert worth["error"] == pytest.approx(r.standard_error, abs=1e-5)
            assert worth["want"] == list(r.want)
        # And one set of seasons answers any number of questions as one set for each does.
        target = future.team(team).champion
        others = [id for id in next_games(future) if team not in future.season.fixture(id).sides]
        assert wanted(future, target, ways(future, others)) == told


def test_games_put_in_together_are_the_seasons_played_with_them(shown):
    moment = shown.body["moments"][1]
    future = shown.projector.future(shown.projector.projections[moment["projection"]])
    told, teams = moment["together"], moment["together"]["teams"]
    assert len(told["sets"]) == 3 ** len(told["games"]) and told["played"] == 2 ** len(
        told["games"]
    )
    sets = {tuple(s["way"]): s for s in told["sets"]}
    open_ = sets[(None, None)]
    assert open_["share"] == 1 and set(open_["champion"][1]) == {0}
    for t, team in enumerate(teams):
        assert open_["champion"][0][t] == pytest.approx(
            future.estimate(future.team(team).champion).probability, abs=1e-5
        )
    games = [future.season.fixture(id) for id in told["games"]]
    # A game under way that is put in keeps what is known of its margin, which can settle a tie.
    laws = future.plan.live
    assert set(laws) == {f.id for f in games}
    for way in ((0, 0), (0, 1), (1, 0), (1, 1)):
        force = {f.id: f.sides[w] for f, w in zip(games, way, strict=True)}
        after = future.season.scenario(force=force).simulate(
            DRAWS, seed=5, provider=future.provider, live=laws
        )
        both = SeasonComparison(future, after)
        for t, team in enumerate(teams):
            told = both.probability(after.team(team).champion)
            chance, error = (held[t] for held in sets[way]["champion"])
            assert chance == pytest.approx(told.after, abs=1e-5)
            assert error == pytest.approx(told.standard_error, rel=0.01, abs=1e-5)
    # One left open is as often each way as it was, and the ways add up.
    assert sum(sets[w]["share"] for w in ((0, 0), (0, 1), (1, 0), (1, 1))) == pytest.approx(
        1, abs=1e-5
    )
    assert sets[(0, None)]["share"] == pytest.approx(
        sets[(0, 0)]["share"] + sets[(0, 1)]["share"], abs=2e-6
    )
    first = future._outcome(future._place[games[0].id]) < 0
    assert sets[(1, None)]["share"] == pytest.approx(first.mean(), abs=1e-6)


def test_a_game_that_is_out_of_reach_is_not_put_in_the_other_way(shown):
    """It can go one way only, and the laboratory offers what is open."""
    projector, game = shown.projector, shown.night.games[1]
    good = [p for p in projector.projections if not p.refused]
    over = [p for p in good if p.record["live"].get(game, {}).get("chance") in (0.0, 1.0)]
    future = projector.future(over[0])
    assert future.season.fixture(game).status == "in_progress"
    held = ways(future)
    assert len(held[game]) == 1
    moment = dashboard._moment(future, shown.body["main"], None)
    assert moment["together"]["games"] == [shown.night.games[0]]
    assert not any(moment["worth"][game]["by"].values())
    named = dashboard._moment(future, shown.body["main"], [game])
    assert named["together"] is None


def test_what_each_game_moved_adds_up(shown):
    seen = 0
    for part in shown.body["why"]:
        for held in (part["then"], part.get("now")):
            if held is None:
                continue
            for team in held["champion"]:
                e = held["champion"][team]
                whole = e["after"] - e["before"]
                assert sum(e["forward"]) + e["residual"] == pytest.approx(whole, abs=1e-4)
                seen += len(e["forward"])
            assert set(held["games"]) <= set(shown.night.games)
        one, two = (shown.body["projections"][part[k]] for k in ("from", "to"))
        assert part["then"]["simulations"] == [one["simulation"], two["simulation"]]
    assert seen
    assert any("now" in part for part in shown.body["why"])  # One rested on what was corrected.


def test_many_explanations_are_each_the_one_asked_for_alone(shown):
    projector, good = shown.projector, [p for p in shown.projector.projections if not p.refused]
    since, until = good[2].at, good[30].at
    for by in ("kind", "game"):
        told = projector.explanations("champion", since=since, until=until, by=by)
        assert set(told) == set(shown.night.records.competition.ids)
        for e in told.values():
            assert sum(e.forward.values()) + e.residual == pytest.approx(e.after - e.before)
    one = projector.explain("corran", "champion", since=since, until=until)
    assert one == projector.explanations("champion", since=since, until=until)["corran"]
    with pytest.raises(ValueError, match="by"):
        projector.explanations("champion", since=since, until=until, by="day")


@pytest.mark.parametrize(
    ("wins", "unknown", "word", "why"),
    [
        (0, 0, "thin", "no season has it"),
        (20_000, 0, "thin", "every season has it"),
        (99, 0, "thin", "only 99 seasons are with it"),
        (19_901, 0, "thin", "only 99 seasons are without it"),
        (100, 0, "enough", "within sampling error"),
        (10_000, 500, "thin", "ties leave 2.5%"),
        (10_000, 300, "enough", "within sampling error"),
    ],
)
def test_an_answer_is_said_to_be_thin_when_it_is(monkeypatch, wins, unknown, word, why):
    future = synthetic.four().simulate(20_000, seed=1)
    known = 20_000 - unknown
    wins = min(wins, known)
    p = wins / known
    real = future.estimate(future.team("corran").champion)
    told = real._replace(
        probability=p, standard_error=float(np.sqrt(p * (1 - p) / known)),
        successes=wins, draws=known, unresolved=unknown / 20_000,
    )  # fmt: skip
    monkeypatch.setattr(SeasonFuture, "estimate", lambda self, event: told)
    held = dashboard.standing(future, None)
    assert held["word"] == word and why in held["why"]


def test_too_few_seasons_are_thin_and_no_answer_is_none(monkeypatch):
    future = synthetic.four().simulate(1_000, seed=1)
    likely = max(future.competition.ids, key=lambda t: future.championship_odds()[t].probability)
    held = dashboard.standing(future, future.team(likely).champion)
    assert held["word"] == "thin" and "sampling error is above 1 points" in held["why"]

    def refuse(self, event):
        raise Unsupported("it was never asked")

    monkeypatch.setattr(SeasonFuture, "estimate", refuse)
    assert dashboard.standing(future, None)["word"] == "none"


# The chances under it.


def test_a_quick_look_at_a_game_is_the_whole_working_out():
    policy = Possessions(Attack(0.41, 0.11, 0.13), Attack(0.38, 0.13, 0.12))
    key, extra, checked = EventKey("basketball", "nba", "2027", "x"), 0, 0
    draws = iter(range(400))
    while extra < 2:
        story = play(BASKETBALL_RULES, policy, key, seed=3, draw=next(draws))
        overtime = story.state.period > 4
        if not overtime and checked:
            continue
        state, last = BASKETBALL_RULES.initial(), None
        for n, a in enumerate([None, *story.actions]):
            if a is not None:
                last = replace(a, groups={})
                state = BASKETBALL_RULES.apply(state, last)
            if n % 23 and state.period < 5 and (last is None or last.kind != "period_end"):
                continue
            for now in (state, replace(state, clock=max(0.0, (state.clock or 0.4) - 0.4))):
                now = state if state.phase != "live" else now
                quick, whole = policy.wins(now, last), policy.law(now, last).wins()
                assert quick == pytest.approx(whole, abs=1e-12)
                checked += 1
        extra += overtime
    assert checked > 60
    assert policy.wins() == pytest.approx(policy.law().wins(), abs=1e-12)


def test_ratings_become_possessions_that_win_by_as_much():
    provider = Attacks.rated({"a": 6.0, "b": 0.0, "c": -4.0}, home=2.5, note="made up")
    margin = lambda h, a, neutral=False: float(  # noqa: E731
        (lambda law: law.chance @ law.margin)(
            provider.policy(Matchup(h, a, "regular", neutral=neutral)).law()
        )
    )
    assert margin("b", "b", True) == pytest.approx(0, abs=1e-9)
    assert margin("b", "b") == pytest.approx(2.5, abs=0.1)
    assert margin("a", "b", True) == pytest.approx(6, abs=0.3)
    assert margin("a", "c") == pytest.approx(12.5, abs=0.6)
    assert provider.note == "made up"


# The page.


def test_the_page_asks_no_network_and_holds_the_document(shown, tmp_path):
    files = dashboard.save(shown.body, tmp_path / "page")
    page = files["page"].read_text(encoding="utf-8")
    assert json.loads(files["json"].read_text(encoding="utf-8")) == shown.body
    assert "default-src 'none'" in page and "__DATA__" not in page and "__TITLE__" not in page
    code = re.sub(r'<script type="application/json".*?</script>', "", page, flags=re.S)
    reached = set(re.findall(r"https?://[^\"'\s)]+", code)) - {"http://www.w3.org/2000/svg"}
    assert not reached
    assert not re.search(r"\b(fetch|XMLHttpRequest|WebSocket|import)\s*\(|<link|src=", code)
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", code)
    held = re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)
    assert json.loads(held.group(1)) == shown.body


def test_a_name_from_a_source_cannot_break_out_of_the_page(shown):
    bad = "</script><script>alert(1)</script>&<!--"
    body = {**shown.body, "title": bad, "planned": [bad]}
    page = render(body, "dashboard.html")
    assert "<script>alert" not in page and page.count("</script>") == 2
    held = re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)
    assert json.loads(held.group(1))["planned"] == [bad]


@pytest.mark.skipif(shutil.which("osascript") is None, reason="reads the script with macOS's own")
def test_the_script_of_the_page_can_be_read(tmp_path):
    page = (Path(dashboard.__file__).parent / "dashboard.html").read_text(encoding="utf-8")
    code = page.split("<script>")[1].split("</script>")[0]
    source = tmp_path / "check.js"
    source.write_text(f"new Function({json.dumps(code)}); 'read'", encoding="utf-8")
    told = subprocess.run(
        ["osascript", "-l", "JavaScript", str(source)], capture_output=True, text=True
    )
    assert told.stdout.strip() == "read", told.stderr


def test_the_night_can_be_made_from_the_command_line(tmp_path, capsys):
    out = tmp_path / "night"
    how = ["night", "--size", "four", "--draws", "60", "--every", "900", "--out", str(out)]
    assert main(how) == 0
    text = capsys.readouterr().out
    assert "An invented night, 2 games" in text and "wrote" in text
    assert {p.name for p in out.iterdir()} == {"dashboard.json", "dashboard.html"}
    assert main([*how, "--focus", "Nobody"]) == 2
    told = capsys.readouterr()
    assert "refused" in told.err and "projected" not in told.out  # Before the work, not after.
    (tmp_path / "file").write_text("in the way")
    assert main([*how[:-1], str(tmp_path / "file")]) == 2
    told = capsys.readouterr()
    assert "refused" in told.err and not told.out


# A real night, from files.

PLAYS = DATA / "realtime" / "plays"


@pytest.mark.skipif(
    not (DATA / "nba").exists() or not PLAYS.exists(), reason="the local archive is not here"
)
def test_a_real_night_is_put_together_from_files(tmp_path):
    with Ledger(tmp_path / "n.sqlite") as ledger:
        night = archived(ledger, "2026-04-12", data=DATA / "nba", plays=PLAYS)
        assert len(night.games) == 15 and not night.invented and not night.planned
        assert night.records.sources[0].mode == "historical"
        projector = night.projector(draws=200, seed=1)
        first = projector.at(night.start - timedelta(minutes=5))
        middle = projector.at(datetime(2026, 4, 12, 23, 0, tzinfo=UTC))
        last = projector.at(night.end + timedelta(minutes=5))
        assert not any(p.refused for p in (first, middle, last))
        assert not first.record["live"] and len(middle.record["live"]) == 7
        season = projector.future(last).season
        assert all(season.fixture(id).status == "settled" for id in night.games)
        assert all(
            projector.future(first).season.fixture(id).status != "settled" for id in night.games
        )
        # What it knew of teams and players was over before the night.
        assert night.teams.cutoff < night.start and night.players.cutoff < night.start
        assert not {e.event for e in (*night.teams, *night.players)} & set(night.games)
        for e in night.teams:
            assert e.counts["margin"] == e.counts["pts"] - e.counts["their_pts"]
        with pytest.raises(ValueError, match="a new ledger"):
            archived(ledger, "2026-04-12", data=DATA / "nba", plays=PLAYS)
    with Ledger(tmp_path / "o.sqlite") as ledger, pytest.raises(Unsupported, match="no game"):
        archived(ledger, "2026-07-12", data=DATA / "nba", plays=PLAYS)
