"""A whole season replayed: every day's answer is its own, and every change is accounted for."""

import gzip
import json
import os
import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pytest
from test_engine_season_parity import javascript

from statseye import Ledger
from statseye.engine.future import Unsupported
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.season import chronicle, synthetic
from statseye.engine.season.__main__ import main
from statseye.engine.season.change import SeasonComparison
from statseye.engine.season.chronicle import SWINGS, archived, gather, invented, save
from statseye.engine.season.page import render
from statseye.engine.season.questions import opponents
from statseye.engine.season.refresh import refresh
from statseye.engine.season.snapshot import Result
from statseye.engine.season.streams import normal, normals, uniforms
from statseye.engine.season.timeline import _asked, _plays
from statseye.engine.semantics import readings

DRAWS, SEED = 400, 5
DATA = Path(os.environ.get("STATSEYE_DATA", ".data"))


class Held:
    def __init__(self, path):
        self.ledger = Ledger(path)
        self.year = invented(self.ledger)
        self.projector = self.year.projector(draws=DRAWS, seed=SEED, keep=2)
        self.body = gather(self.year, self.projector)
        self.good = [n for n, p in enumerate(self.body["projections"]) if not p["refused"]]
        self.teams = self.body["teams"]

    def season(self, n: int):
        p = self.projector.projections[n]
        return self.year.records.read(p.at, p.record["watermarks"]).season

    def alone(self, season):
        """The season simulated from the records, and from nothing the replay worked out."""
        return season.simulate(DRAWS, seed=SEED, provider=self.year.provider(season))

    def chance(self, team, what, n):
        v = self.body["chances"][team][what][n]
        return v[0] if isinstance(v, list) else v


@pytest.fixture(scope="module")
def held(tmp_path_factory):
    found = Held(tmp_path_factory.mktemp("year") / "y.sqlite")
    yield found
    found.ledger.close()


def told(future, team, what):
    q = future.estimate(_asked(future, team)[what])
    return q.probability


def test_every_day_is_the_answer_of_that_day_alone(held):
    for n in held.good[::4]:
        future = held.alone(held.season(n))
        wins = {r["team"]: r["wins"] for r in future.standings()}
        for t in held.teams:
            for what in held.body["questions"]:
                assert held.chance(t, what, n) == pytest.approx(told(future, t, what), abs=1.1e-6)
            assert held.body["table"][t]["wins"][n] == pytest.approx(wins[t], abs=1.1e-6)


def test_what_comes_later_changes_no_earlier_answer(held):
    """The replay stopped half way is the beginning of the whole one, word for word."""
    half = held.good[len(held.good) // 2]
    projector = held.year.projector(draws=DRAWS, seed=SEED, keep=2)
    body = gather(held.year, projector, until=held.projector.projections[half].at)
    assert len(body["projections"]) == half + 1
    assert body["projections"] == held.body["projections"][: half + 1]
    for t in held.teams:
        for what, row in body["chances"][t].items():
            assert row == held.body["chances"][t][what][: half + 1]
        assert body["table"][t]["wins"] == held.body["table"][t]["wins"][: half + 1]
    assert body["steps"] == [s for s in held.body["steps"] if s["projection"] <= half]
    whole = {m["projection"]: m for m in held.body["looks"]}
    assert all(m == whole[m["projection"]] for m in body["looks"] if m["projection"] in whole)
    assert sum(m["projection"] in whole for m in body["looks"]) >= 3


def test_the_parts_of_a_change_add_up_to_it(held):
    """What each piece of news did, from any day to any other, is the whole of the change."""
    moved = 0
    for before, after in zip(held.good, held.good[1:], strict=False):
        steps = [s for s in held.body["steps"] if s["projection"] == after]
        assert len(steps) == 1 and steps[0]["from"] == held.body["projections"][before]["at"]
        for what in held.body["main"]:
            sums = dict.fromkeys(range(len(held.teams)), 0)
            for x in steps[0]["steps"]:
                for i, table, learned, *_ in x["by"][what]:
                    sums[i] += table + learned
                    moved += 1
            for i, t in enumerate(held.teams):
                change = held.chance(t, what, after) - held.chance(t, what, before)
                assert sums[i] / 1e6 == pytest.approx(change, abs=1e-5)
    assert moved > 60


def test_a_games_part_is_what_its_result_alone_does(held):
    """The first of a day's results, put in by hand: to the table, the other way, and learned."""
    seen = 0
    for step in held.body["steps"]:
        x, n = next(iter(step["steps"]), None), step["projection"]
        if x is None or x["kind"] != "results":
            continue
        before = held.season(held.good[held.good.index(n) - 1])
        after, provider = held.season(n), held.year.provider(before)
        f = next(f for f in after.fixtures if f.id == x["fixture"])

        def put(result, f=f, before=before, after=after):
            rest = [g for g in before.fixtures if g.id != f.id]
            return replace(before, cutoff=after.cutoff, fixtures=(*rest, replace(f, result=result)))

        was = before.simulate(DRAWS, seed=SEED, provider=provider)
        real = put(f.result)
        table = real.simulate(DRAWS, seed=SEED, provider=provider)
        other = put(Result.score(f.result.away, f.result.home))
        other = other.simulate(DRAWS, seed=SEED, provider=provider)
        end = real.simulate(DRAWS, seed=SEED, provider=held.year.provider(real))
        rows = {held.teams[r[0]]: r[1:] for r in x["by"]["champion"]}
        for t in held.teams:
            one, two, three, four = (told(q, t, "champion") for q in (was, table, end, other))
            row = rows.get(t, [0, 0, 0, 0, 0])
            assert row[:3] == pytest.approx(
                [1e6 * (two - one), 1e6 * (three - two), 1e6 * (four - one)], abs=1.1
            )
            seen += any(row[:3])
            if any(row[:3]):  # Each error is that of the two seasons it lies between, paired.
                event = _asked(was, t)["champion"]
                for error, pair in ((row[3], (was, end)), (row[4], (other, table))):
                    right = SeasonComparison(*pair).probability(event).standard_error
                    assert error == pytest.approx(1e6 * right, abs=1.1)
    assert seen > 30


def test_what_goes_wrong_is_kept_and_said(held):
    body = held.body
    assert len(body["planned"]) == 4
    refused = [p["refused"] for p in body["projections"] if p["refused"]]
    assert len(refused) == 2 and all("nothing heard since" in r for r in refused)
    assert all(r is None or r["refused"] is None or
               all(body["chances"][t]["champion"][n] is None for t in held.teams)
               for n, r in enumerate(body["projections"]))  # fmt: skip
    wrong, out = body["found"]
    assert wrong["matters"] and len(wrong["projections"]) == 4
    assert [len(body["games"][f["fixture"]]["results"]) for f in (wrong, out)] == [2, 2]
    first, then = (r[1] for r in body["games"][wrong["fixture"]]["results"])
    assert first == then[::-1]
    moved = [g for g in body["games"].values() if len(g.get("dates", ())) > 1]
    assert len(moved) == 1 and moved[0]["starts"] == moved[0]["dates"][-1][1]
    corrected = [x for s in body["steps"] for x in s["steps"] if x["kind"] == "revisions"]
    assert {x["fixture"] for x in corrected} == {wrong["fixture"], out["fixture"]}


def test_an_answer_told_again_is_that_of_the_day_with_the_truth(held):
    assert set(held.body["now"]) == {str(n) for f in held.body["found"] for n in f["projections"]}
    truth = {f.id: f for f in held.season(held.good[-1]).fixtures}
    for n, now in held.body["now"].items():
        season = held.season(int(n))
        right = [truth[f.id] if f.status == "settled" else f for f in season.fixtures]
        assert right != list(season.fixtures)
        future = held.alone(replace(season, fixtures=tuple(right)))
        for t in held.teams:
            for what in held.body["main"]:
                assert now[t][what] == pytest.approx(told(future, t, what), abs=1.1e-6)
    a = held.teams[0]
    n = str(held.body["found"][0]["projections"][0])
    assert held.body["now"][n][a]["champion"] != held.chance(a, "champion", int(n))


def test_the_season_is_played_to_its_end_by_its_rules(held, tmp_path):
    last = held.good[-1]
    chances = sorted(held.chance(t, "champion", last) for t in held.teams)
    assert chances == [0, 0, 0, 1]
    late = [g for g in held.body["games"].values() if g["stage"] == "playoffs"]
    assert 6 <= len(late) <= 9 and all(g["results"] for g in late)
    with Ledger(tmp_path / "again.sqlite") as ledger:
        again = invented(ledger)
        projector = again.projector(draws=DRAWS, seed=SEED, keep=2)
        assert gather(again, projector, workers=1)["id"] == held.body["id"]


def test_possessions_account_for_the_whole_game(held, monkeypatch):
    monkeypatch.setattr(chronicle, "SWINGS", 10_000)
    season = held.season(held.good[-1])
    for f in [f for f in season.fixtures if f.status == "settled"][::5]:
        n = max(k for k in held.good if held.projector.projections[k].at <= f.starts)
        provider = held.year.possessions(held.year.provider(held.season(n)))
        actions = held.year.games(f.id)
        all = chronicle._decided(season, provider, f, actions)
        assert all["score"] == [f.result.home, f.result.away]
        assert len(all["swings"]) == all["possessions"]
        end = float(f.result.winner > 0)
        assert sum(w["by"] for w in all["swings"]) == pytest.approx(end - all["opened"], abs=1e-9)
        kept = held.body["games"][f.id]["told"]
        assert kept["opened"] == pytest.approx(all["opened"], abs=1.1e-5)
        assert len(kept["swings"]) == SWINGS
        least = min(abs(w["by"]) for w in kept["swings"])
        rest = sorted((abs(w["by"]) for w in all["swings"]), reverse=True)
        assert least == pytest.approx(rest[SWINGS - 1], abs=1.1e-5)
        # Each is the chance from where it left the game, worked out on its own.
        policy = _plays(provider, season, f)
        rows = {r.action.name: r for r in readings(BASKETBALL_RULES, actions.actions)}
        assert all["opened"] == policy.wins(BASKETBALL_RULES.initial())
        assert {i["key"] for w in kept["swings"] for i in w["items"]} <= set(rows)


def test_opponents_are_those_of_the_simulated_seasons(held):
    future = held.alone(held.season(held.good[3]))
    for t in held.teams:
        found = opponents(future, t)
        for round, met in found.items():
            assert met.reaches == pytest.approx(sum(p for _, p, _ in met.by))
            for other, p, _ in met.by:
                pair = future.matchup(t, other, round=round)
                assert p == pytest.approx(pair.chance.probability)
            through = sum(p * w for _, p, w in met.by)
            assert met.through == pytest.approx(through)
        assert found["final"].through == pytest.approx(told(future, t, "champion"))


def test_news_goes_in_in_the_order_it_was_told(held):
    several = 0
    for step in held.body["steps"]:
        kinds = [x["kind"] for x in step["steps"]]
        assert "other" not in kinds[:-1]
        told = [x["at"] for x in step["steps"] if x["kind"] != "other"]
        assert told == sorted(told) and all(step["from"] < t for t in told)
        several += len(set(told)) > 1
    assert several


def test_a_change_that_no_result_made_is_counted_too(held):
    """Games moved to the other side's floor: no result came in, and the chances moved."""
    season = held.season(held.good[2])
    open_ = [f for f in season.fixtures if f.status == "upcoming"]
    turned = {f.id: replace(f, home=f.away, away=f.home) for f in open_ if f.away == "dunmere"}
    moved = replace(season, fixtures=tuple(turned.get(f.id, f) for f in season.fixtures))
    before, after = held.alone(season), held.alone(moved)
    (other,) = chronicle._steps(before, after, held.year.provider, ["champion"])["steps"]
    assert other["kind"] == "other" and other["fixture"] is None and other["news"]
    for t in held.teams:
        change = told(after, t, "champion") - told(before, t, "champion")
        assert sum(other["by"]["champion"].get(t, [0, 0])[:2]) == pytest.approx(change)
    assert len(other["by"]["champion"]) >= 2


def test_the_example_is_the_first_season_with_the_title(held):
    look = held.body["looks"][1]
    future = held.alone(held.season(look["projection"]))
    for t, example in look["example"].items():
        paths = (future.path(d) for d in range(DRAWS))
        path = next(p for p in paths if any(s.round == "final" and s.winner == t for s in p.series))
        assert example["draw"] == path.draw
        assert [s[0] for s in example["series"]] == ["semifinals", "final"]
        for round, other, won, lost, _ in example["series"]:
            told = next(s for s in path.series if s.round == round and t in (s.a, s.b))
            assert other in (told.a, told.b) and other != t
            assert won == 2 and won + lost == len(told.games)


def test_days_keep_the_competitions_clock(held):
    zone = ZoneInfo("America/New_York")
    records = held.year.records
    assert records.competition.zone == "UTC" or records.competition.zone
    year = replace(
        held.year,
        start=datetime(2026, 10, 30, 12, tzinfo=zone).astimezone(UTC),
        end=datetime(2026, 11, 4, 12, tzinfo=zone).astimezone(UTC),
    )

    class Rules:
        competition = type("C", (), {"zone": "America/New_York"})

    days = replace(year, records=Rules).days()
    assert [d.astimezone(zone).hour for d in days] == [12] * 6  # The clocks go back on the first.
    assert [d.hour for d in days] == [16, 16, 17, 17, 17, 17]
    assert replace(year, records=Rules).days(4) == [days[0], days[4], days[5]]
    with pytest.raises(ValueError, match="one or more"):
        year.days(0)


def test_numbers_read_again_are_the_same_numbers():
    where = ("basketball", "four", "2027")
    asks = [(3, where, "a", "outcome", 10, 50), (3, where, "b", "outcome", 10, 50),
            (4, where, "a", "outcome", 10, 50), (3, where, "a", "strength", 10, 50),
            (3, where, "a", "outcome", 60, 50), (3, where, "a", "outcome", 10, 40),
            (3, where[:2] + ("2028",), "a", "outcome", 10, 50)]  # fmt: skip
    for _ in range(2):
        for ask in asks:
            one = normals(*ask)
            assert np.array_equal(one, normal(uniforms(*ask)))
            with pytest.raises(ValueError, match="read-only"):
                one[0] = 0


def test_what_it_will_not_do(held, tmp_path):
    with pytest.raises(ValueError, match="new ledger"):
        invented(held.ledger)
    with pytest.raises(ValueError, match="projected nothing"):
        gather(held.year, held.projector)
    with Ledger(tmp_path / "a.sqlite") as ledger, pytest.raises(Unsupported, match="no game play"):
        invented(ledger, synthetic.four())
    with Ledger(tmp_path / "b.sqlite") as ledger:
        year = invented(ledger)
        with pytest.raises(ValueError, match="one or more"):
            gather(year, year.projector(draws=50, seed=1), look=0)


# The page.


def script(body, ask: str) -> str:
    """The page's own reading of the document, without the page around it."""
    page = render(body, "chronicle.html")
    start, end = (
        page.index("const P=D.projections"),
        page.index("// Where a number comes from.\nfunc"),
    )
    end = page.index("// Where a number comes from.", start)
    stubs = (
        'const C=D.competition,T=C.teams,named=x=>x,match=g=>g.home,Intl={DateTimeFormat:function(){'
        "this.format=String}};"
        "function last(list,t){let a=0,b=list.length;while(a<b){const m=a+b>>1;"
        "list[m].t<=t?a=m+1:b=m}return a-1}"
    )  # fmt: skip
    return f"const D={json.dumps(body)};{stubs}{page[start:end]}{ask}"


def test_the_page_adds_up_the_same_parts(held, tmp_path):
    a, b = held.good[0], held.good[-1]
    ask = (
        f"return JSON.stringify(ids.map(t=>D.main.map(w=>[moves(t,w,{a},{b})"
        f".reduce((v,x)=>v+x.sum,0),p0(t,w,{b})-p0(t,w,{a})])))"
    )
    for team in json.loads(javascript(script(held.body, ask), tmp_path)):
        for parts, change in team:
            assert parts == pytest.approx(change, abs=2e-5)


def test_the_page_tells_no_day_of_a_later_one(held, tmp_path):
    """Results, records and dates on each day are those the season read that day has."""
    ask = (
        "return JSON.stringify(P.map(p=>[Object.keys(D.games).map(g=>[g,result(g,p.t),"
        "new Date(starts(g,p.t)).toISOString()]),ids.map(t=>record(t,p.t))]))"
    )
    days = json.loads(javascript(script(held.body, ask), tmp_path))
    for n, (games, records) in enumerate(days):
        season = held.season(n)
        known = {f.id: f for f in season.fixtures}
        for id, score, starts in games:
            f = known.get(id)
            result = f and f.result
            assert (score and score[1:]) == (
                result and [[result.home, result.away], result.winner]), (n, id)  # fmt: skip
            if f:
                assert datetime.fromisoformat(starts) == f.starts, (n, id)
        for t, (won, lost) in zip(held.teams, records, strict=True):
            mine = [
                f for f in season.fixtures if f.status == "settled" and f.counts and t in f.sides
            ]
            wins = sum((f.result.winner > 0) == (f.home == t) for f in mine)
            assert [won, lost] == [wins, len(mine) - wins]


def test_a_record_that_begins_late_has_the_results_there_were(held):
    late = replace(held.year, start=held.projector.projections[held.good[-3]].at)
    games = gather(late, late.projector(draws=50, seed=SEED, keep=2))["games"]
    n = held.good[-3]
    before = [f for f in held.season(n).fixtures if f.result]
    assert len(before) > 5
    for f in before:
        at, score, winner = games[f.id]["results"][0]
        assert (score, winner) == ([f.result.home, f.result.away], f.result.winner)
        assert at <= held.body["projections"][n]["at"]


def test_a_game_with_no_play_list_is_named_also_where_only_its_winner_was_told():
    row = {"starts": "2026-11-01T00:00:00Z", "results": [["x", None, -1]]}
    (text,) = chronicle._untold({"a": row})
    assert "one game on 2026-11-01" in text
    assert chronicle._untold({"a": {**row, "gone": True}, "b": {**row, "told": {}},
                              "c": {**row, "results": [["x", None, None]]}}) == []  # fmt: skip


def test_the_page_says_from_which_day_it_asks(held, tmp_path):
    """Full questions from the last day they were asked by then, and marks only once found."""
    ask = (
        "return JSON.stringify(P.map((p,n)=>[D.looks[look(n)].projection,good(n),"
        "marks(n,p.t).length,marks(n,T1).length]))"
    )
    rows = json.loads(javascript(script(held.body, ask), tmp_path))
    looks = [m["projection"] for m in held.body["looks"]]
    for n, (look, good, then, since) in enumerate(rows):
        assert look == max(k for k in looks if k <= n)
        assert good == max(k for k in held.good if k <= n)
        assert then == 0  # Nothing was marked on the day itself.
        assert since == sum(n in f["projections"] for f in held.body["found"])
    assert sum(row[3] for row in rows) == 5


def test_what_a_result_was_worth_on_the_page(held, tmp_path):
    """The home side winning against losing, whoever won: what a possession is weighed by."""
    ids = [x["fixture"] for s in held.body["steps"] for x in s["steps"] if x["kind"] == "results"]
    ask = f"return JSON.stringify({json.dumps(ids)}.map(g=>ids.map(t=>stake(g,t,'champion').v)))"
    worth = json.loads(javascript(script(held.body, ask), tmp_path))
    checked = 0
    for step in held.body["steps"]:
        x, n = next(iter(step["steps"]), None), step["projection"]
        if x is None or x["kind"] != "results":
            continue
        before = held.season(held.good[held.good.index(n) - 1])
        f = next(f for f in held.season(n).fixtures if f.id == x["fixture"])
        was = before.simulate(DRAWS, seed=SEED, provider=held.year.provider(before))
        high, low = max(f.result.home, f.result.away), min(f.result.home, f.result.away)
        ways = []
        for result in (Result.score(high, low), Result.score(low, high)):
            rest = [g for g in before.fixtures if g.id != f.id]
            season = replace(before, fixtures=(*rest, replace(f, result=result)))
            ways.append(refresh(was, season, provider=was.provider)[0])
        for t, v in zip(held.teams, worth[ids.index(f.id)], strict=True):
            home, away = (told(w, t, "champion") for w in ways)
            assert v == pytest.approx(home - away, abs=3e-6)
            checked += v != 0
    assert checked > 20


def test_the_page_holds_everything_it_needs(held, tmp_path):
    paths = save(held.body, tmp_path)
    page = paths["page"].read_text()
    assert json.loads(paths["json"].read_text())["id"] == held.body["id"]
    assert not re.search(r"__[A-Z_]+__", page)
    assert not re.search(r"(src|href)=|@import|url\(|fetch\(|innerHTML", page)
    body = held.body | {"title": "</script><b>"}
    assert "</script><b>" not in render(body, "chronicle.html")


def test_from_the_command_line(tmp_path, capsys):
    out = tmp_path / "year"
    how = ["--draws", "60", "--every", "9", "--look", "20", "--until", "2026-11-12"]
    assert main(["year", "--out", str(out), "--focus", "Corran", *how]) == 0
    body = json.loads((out / "season.json").read_text())
    assert body["focus"] == "corran" and body["draws"] == 60 and (out / "season.html").exists()
    last = datetime.fromisoformat(body["projections"][-1]["at"])
    assert last <= datetime(2026, 11, 13, tzinfo=UTC) and len(body["projections"]) == 3
    assert "An invented season" in capsys.readouterr().out


# Real files, where there are any.


real = pytest.mark.skipif(
    not (DATA / "nba" / "schedule-2026.parquet").exists()
    or not (DATA / "realtime" / "plays").exists(),
    reason="local NBA archive and play lists",
)


@real
def test_a_real_season_read_as_it_was(tmp_path):
    from statseye.engine.season import nba

    with Ledger(tmp_path / "r.sqlite") as ledger:
        plays = DATA / "realtime" / "plays"
        year = archived(ledger, 2026, data=DATA / "nba", plays=plays)
        days = year.days()
        assert len(days) > 200 and days[-1].date() > datetime(2026, 6, 10).date()
        for at in days[::40]:
            mine = {f.id: f.result for f in year.records.read(at).season.fixtures if f.result}
            theirs = nba.archive(DATA / "nba", 2026, as_of=at)
            assert mine == {f.id: f.result for f in theirs.fixtures if f.result}
        projector = year.projector(draws=60, seed=1, keep=2)
        body = gather(year, projector, until=days[0] + timedelta(days=2, hours=1))
    assert not body["invented"] and len(body["lacks"]) == 4  # Every list is there so early on.
    over = [g for g in body["games"].values() if g["results"]]
    assert over and all("told" in g or "unreadable" in g for g in over)
    swings = [i for g in over for w in g["told"]["swings"] for i in w["items"]]
    assert all(i["key"].isdigit() for i in swings) and any(i.get("who") for i in swings)


@real
def test_play_lists_kept_in_several_folders(tmp_path):
    """One game that only the second folder has, and one that both have, read from the first."""
    plays, some = DATA / "realtime" / "plays", tmp_path / "some"
    names = {"20251021": json.loads(gzip.decompress((plays / "20251021.gz").read_bytes()))}
    ids = [e["id"] for e in names["20251021"]["events"]]
    some.mkdir()
    (some / "20251021.gz").write_bytes(
        gzip.compress(json.dumps({"events": [{"id": ids[0]}]}).encode())
    )
    (some / f"{ids[0]}.gz").write_bytes((plays / f"{ids[0]}.gz").read_bytes())
    held = {}
    for name, folders in {"one": some, "both": [some, plays], "none": [], "all": plays}.items():
        with Ledger(tmp_path / f"{name}.sqlite") as ledger:
            year = archived(ledger, 2026, data=DATA / "nba", plays=folders)
            season = year.records.read(year.end).season
            first = [f.id for f in season.fixtures if f.starts < year.start + timedelta(hours=16)]
            held[name] = {id: year.games(id) for id in first}
    found = {name: sum(g is not None for g in games.values()) for name, games in held.items()}
    assert found == {"one": 1, "both": len(ids), "none": 0, "all": len(ids)}
    assert held["both"] == held["all"]
