"""One question, one answer.

The rule every release keeps: the same sporting question, asked with the
same information, assumptions and random seed, gets the same answer from
the engine, the interface, the projector, the dashboard and the reports.
Each test asks one question everywhere it can be asked.
"""

import csv
import json
import re
import shutil
import subprocess
from dataclasses import replace
from itertools import combinations
from pathlib import Path

import pytest

from statseye import Ledger
from statseye.engine import Engine
from statseye.engine.season import Matrix, chronicle, dashboard, synthetic
from statseye.engine.season.__main__ import main
from statseye.engine.season.change import SeasonComparison, leverage, replay
from statseye.engine.season.explore import explain, save
from statseye.engine.season.night import invented
from statseye.engine.season.page import render
from statseye.engine.season.questions import brief, rooting
from statseye.engine.season.refresh import refresh
from statseye.engine.season.timeline import _asked

DRAWS, SEED = 600, 5
PLACES = 1.1e-6
"""Documents keep six places."""


class Asked:
    """A night, its dashboard, and the season of each of its moments simulated on its own."""

    def __init__(self, path):
        self.ledger = Ledger(path)
        self.night = invented(self.ledger, synthetic.four(), games=2)
        self.projector = self.night.projector(draws=DRAWS, seed=SEED, keep=4)
        for at in self.night.times(120):
            self.projector.at(at)
        self.body = dashboard.gather(self.night, self.projector, together=self.night.games)
        self.teams = self.night.records.competition.ids
        self.made = [self.alone(m["projection"]) for m in self.body["moments"]]

    def alone(self, n: int):
        """The season of a projection read and simulated from the records, and from nothing else."""
        p = self.projector.projections[n]
        reading = self.night.records.read(p.at, p.record["watermarks"])
        live = self.projector._live(reading, self.night.provider)[0]
        return reading.season.simulate(DRAWS, seed=SEED, provider=self.night.provider, live=live)


@pytest.fixture(scope="module")
def asked(tmp_path_factory):
    held = Asked(tmp_path_factory.mktemp("parity") / "n.sqlite")
    yield held
    held.ledger.close()


def same(told, right):
    assert told == (None if right is None else pytest.approx(right, abs=PLACES))


def told_by(point):
    return point if isinstance(point, list) else [point, 0.0]


def test_how_likely_it_is(asked, tmp_path):
    """The engine, the interface, the projector, the dashboard, the report and its tables."""
    rules, checked = asked.night.records.competition, 0
    for moment, future in zip(asked.body["moments"], asked.made, strict=True):
        n = moment["projection"]
        p = asked.projector.projections[n]
        assert p.record["simulation"] == future.id == asked.projector.future(p).id
        # Through the interface, from the same ledger as it then stood.
        eye = Engine()
        feeds = asked.night.records.read(p.at, p.record["watermarks"]).feeds
        eye.register_season(rules, feeds, provider=asked.night.provider)
        season = eye.season(rules.key, rules.season, as_of=p.at)
        assert season.id == future.season.id
        other = season.simulate(DRAWS, seed=SEED, live=future.plan.live)
        assert other.id == future.id
        body = explain(future)
        paths = save(body, tmp_path / str(n))
        report = json.loads(paths["season.json"].read_text())["looks"][0]
        with paths["standings.csv"].open() as file:
            rows = {row["team"]: row for row in csv.DictReader(file)}
        for team in asked.teams:
            for what, event in _asked(future, team).items():
                right = future.estimate(event)
                checked += 1
                assert other.estimate(_asked(other, team)[what]) == right
                answer = p.answer(team, what)
                assert answer.probability == right.probability
                assert answer.unresolved == right.unresolved
                point = told_by(asked.body["chances"][team][what][n])
                same(point[0], right.probability)
                same(point[1], right.unresolved)
                name = what.replace("reaches ", "in:")
                same(report["chances"][team][name]["p"], right.probability)
                same(report["chances"][team][name]["unresolved"], right.unresolved)
                same(float(rows[team][name]), right.probability)
                if what in asked.body["main"]:
                    standing = moment["standing"][team][what]
                    same(standing["error"], right.standard_error)
                    assert standing["seasons"] == right.successes
                    if moment["together"]:
                        first = next(s for s in moment["together"]["sets"] if not any(
                            w is not None for w in s["way"]))  # fmt: skip
                        at = moment["together"]["teams"].index(team)
                        same(first[what][0][at], right.probability)
                        same(first[what][2][at], right.unresolved)
            first = next(iter(brief(future, team).answers.values()))
            assert first == ("probability", future.estimate(future.team(team).champion))
    assert checked > 50


def test_what_a_result_would_do(asked):
    """A scenario, a replay, a refresh, the rooting guide, the laboratory and the report."""
    for moment, future in zip(asked.body["moments"], asked.made, strict=True):
        lab = moment["together"]
        for id, worth in moment["worth"].items():
            for winner in worth["results"]:
                season = future.season.scenario(force={id: winner})
                plan = future.plan
                after = replay(future, season)
                quick, _ = refresh(
                    future, season, provider=plan.provider, live=plan.live, play=plan.play
                )
                through = future.scenario(force={id: winner})
                assert after.id == quick.id == through.id
                both = SeasonComparison(future, after)
                report = explain(future, scenario=after)["scenario"]
                for team in asked.teams:
                    for what in asked.body["main"]:
                        event = _asked(future, team)[what]
                        right = both.probability(event)
                        for other in (quick, through):
                            assert future.compare(other).probability(event) == right
                        by = worth["by"][team].get(what)
                        if by is not None:
                            same(by["options"][winner], right.after)
                        if what == "champion":
                            same(report["champion"][team]["after"], right.after)
                            same(report["champion"][team]["standard_error"], right.standard_error)
                            if by is not None:
                                lever = leverage(future, event, fixtures=[id], intervene=True)[0]
                                then = {b.winner: b.then for b in lever.branches}
                                assert then[winner] == right.after
                        if lab and id in lab["games"]:
                            way = [None] * len(lab["games"])
                            way[lab["games"].index(id)] = int(winner != worth["home"])
                            row = next(s for s in lab["sets"] if s["way"] == way)
                            at = lab["teams"].index(team)
                            same(row[what][0][at], right.after)
                            same(row[what][1][at], right.standard_error)


def test_whom_to_want_to_win(asked):
    moment, future = asked.body["moments"][0], asked.made[0]
    seen = 0
    for team in asked.teams:
        target = future.team(team).champion
        told = {r.fixture: r for r in rooting(future, team, target)}
        for question, (_, held) in brief(future, team, target, top=99).answers.items():
            if question.startswith("Whom"):
                assert {r.fixture: r for r in held} == told
        for id, r in told.items():
            by = moment["worth"][id]["by"][team]["champion"]
            assert by["want"] == list(r.want)
            same(by["swing"], r.swing)
            same(by["error"], r.standard_error)
            seen += 1
    assert seen


def test_any_results_together(asked):
    """Every setting of the laboratory is the season played with just those results put in."""
    checked = 0
    for n in (0, 2):
        lab, future = asked.body["moments"][n]["together"], asked.made[n]
        games = [future.season.fixture(id) for id in lab["games"]]
        assert len(games) == 2 and len(lab["sets"]) == lab["played"] == 9
        laws = future.plan.live
        for row in lab["sets"]:
            force = {g.id: g.sides[w] for g, w in zip(games, row["way"], strict=True)
                     if w is not None}  # fmt: skip
            season = future.season.scenario(force=force) if force else future.season
            after = season.simulate(DRAWS, seed=SEED, provider=future.provider, live=laws)
            for g, w in zip(games, row["way"], strict=True):
                if w is None:
                    # One left open keeps all it had, its margin too.
                    at = future._place[g.id]
                    assert (after._outcome(at) == future._outcome(at)).all()
            for what in asked.body["main"]:
                for t, team in enumerate(lab["teams"]):
                    right = future.compare(after).probability(_asked(after, team)[what])
                    same(row[what][0][t], right.after)
                    same(row[what][1][t], right.standard_error)
                    same(row[what][2][t], after.estimate(_asked(after, team)[what]).unresolved)
                    checked += 1
    assert checked == 2 * 9 * 2 * 4


def test_an_answer_no_season_has_is_not_an_answer_of_none():
    """Two games at once that leave a tie nobody can settle leave no champion to speak of."""
    s = synthetic.four()
    f, g, *others = s.remaining
    s = replace(
        s, fixtures=tuple(replace(t, starts=f.starts) if t.id == g.id else t for t in s.fixtures)
    )
    s = s.scenario(force={t.id: t.home for t in others})
    future = s.simulate(500, provider=Matrix({}, default=0.5))
    moment = dashboard._moment(future, ["champion"], None)
    lab, none, some = moment["together"], 0, 0
    sides = [s.fixture(id).sides for id in lab["games"]]
    for row in lab["sets"]:
        force = {id: pair[w] for id, pair, w in zip(lab["games"], sides, row["way"], strict=True)
                 if w is not None}  # fmt: skip
        after = replay(future, s.scenario(force=force)) if force else future
        p, error, left = row["champion"]
        assert left == [pytest.approx(after.unresolved)] * 4
        if after.unresolved == pytest.approx(1):
            assert p == error == [None] * 4
            none += 1
        else:
            assert sum(p) == pytest.approx(1)
            some += 1
    assert none and some


def test_the_page_of_a_whole_season(tmp_path):
    """Its chances, next games, settings and places, against the season simulated on its own."""
    with Ledger(tmp_path / "y.sqlite") as ledger:
        year = chronicle.invented(ledger)
        projector = year.projector(draws=DRAWS, seed=SEED, keep=2)
        body = chronicle.gather(year, projector, every=3, look=3)
        asked = 0
        for look in body["looks"]:
            n = look["projection"]
            p = projector.projections[n]
            season = year.records.read(p.at, p.record["watermarks"]).season
            provider = year.provider(season)
            future = season.simulate(DRAWS, seed=SEED, provider=provider)
            for t in body["teams"]:
                for what, event in _asked(future, t).items():
                    v = body["chances"][t][what][n]
                    right = future.estimate(event).probability
                    assert (v[0] if isinstance(v, list) else v) == pytest.approx(right, abs=PLACES)
                for place, share in look["places"][t].items():
                    right = future.team(t).seed_distribution().get(int(place), 0.0)
                    assert share == pytest.approx(right, abs=PLACES)
            lab = look["together"]
            forces = [({id: w}, by) for id, worth in look["worth"].items()
                      for w in worth["results"] for by in [worth["by"]]]  # fmt: skip
            for force, by in forces:
                after = replay(future, season.scenario(force=force))
                ((id, winner),) = force.items()
                for t in body["teams"]:
                    right = after.estimate(_asked(future, t)["champion"]).probability
                    assert by[t]["champion"]["options"][winner] == pytest.approx(right, abs=PLACES)
                    asked += 1
                    if lab and id in lab["games"]:
                        side = season.fixture(id).sides.index(winner)
                        way = [side if g == id else None for g in lab["games"]]
                        row = next(s for s in lab["sets"] if s["way"] == way)
                        got = row["champion"][0][lab["teams"].index(t)]
                        assert got == pytest.approx(right, abs=PLACES)
        assert asked > 30


def javascript(source: str, folder: Path) -> str:
    """What a script returns, run by whichever engine is to hand."""
    file = folder / "run.js"
    if shutil.which("node"):
        file.write_text(f"process.stdout.write(String((()=>{{{source}}})()))")
        command = ["node", str(file)]
    elif shutil.which("osascript"):
        file.write_text(f"(()=>{{{source}}})()")
        command = ["osascript", "-l", "JavaScript", str(file)]
    else:
        pytest.skip("nothing here runs JavaScript")
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()


def test_how_sure_a_change_between_two_moments_is(asked, tmp_path):
    """The page's own words, between any two moments, as known then and as corrected since."""
    page, body = render(asked.body, "dashboard.html"), asked.body
    function = page[page.index("function moved(a,b)") : page.index("draw.lab=")]
    pairs = list(combinations(range(len(body["moments"])), 2))
    asks = [(a, b, now, team, what) for a, b in pairs
            for now in (False, True) for team in asked.teams for what in body["main"]]  # fmt: skip
    stubs = """
const el=(tag,options,...children)=>children,card=(...x)=>x,name=x=>x,asks=x=>x;
const pct=v=>(100*v).toFixed(1)+"%",pts=d=>(100*d).toFixed(4);
const at=String,match=String,plural=String,sides=()=>null,asTable=()=>null,cells=()=>null;
"""
    source = (
        f"const D={json.dumps(body)},P=D.projections,S={{}},told=[];{stubs}{function}"
        f"for(const [a,b,now,team,what] of {json.dumps(asks)}){{Object.assign(S,{{now,team,what}});"
        "told.push(JSON.stringify(moved(a,b)))}return told.join('\\n')"
    )
    marks, apart = asked.projector.marks(), 0
    for ask, line in zip(asks, javascript(source, tmp_path).splitlines(), strict=True):
        a, b, now, team, what = ask
        ends = []
        for n in (a, b):
            p = asked.projector.projections[body["moments"][n]["projection"]]
            wrong = p.id in marks and marks[p.id].matters
            ends.append(asked.projector.retold(p) if now and wrong else asked.made[n])
            apart += now and wrong
        right = ends[0].compare(ends[1]).probability(_asked(ends[0], team)[what])
        found = re.search(r"points, give or take ([\d.]+)", line)
        assert float(found[1]) == pytest.approx(200 * right.standard_error, abs=0.0051), ask
        assert f"{100 * right.before:.1f}% to {100 * right.after:.1f}%" in line
    assert apart, "no moment of the night is told another way since"


def test_the_command_line_says_what_the_engine_says(tmp_path, capsys):
    assert main(["demo", "--size", "four", "--draws", "400", "--seed", "9",
                 "--out", str(tmp_path)]) == 0  # fmt: skip
    said = capsys.readouterr().out
    future = synthetic.four().simulate(400, seed=9)
    look = json.loads((tmp_path / "season.json").read_text())["looks"][-1]
    assert f"simulation {future.id}" in said
    for team, right in future.championship_odds().items():
        same(look["chances"][team]["champion"]["p"], right.probability)
        assert str(right) in said


def test_a_question_in_words_is_the_same_question(asked, tmp_path):
    """Typed, through the engine, in the dashboard, and from a service left running."""
    from statseye.engine.season.ask import World, ask
    from statseye.engine.season.service import rehearsal

    checked = 0
    for moment, future in zip(asked.body["moments"], asked.made, strict=True):
        world, n = World(future=future), moment["projection"]
        for row in ask(world, "chance of champion(team) for each team").rows:
            right = future.estimate(future.team(row["team"]).champion)
            assert (row["value"], row["error"]) == (right.probability, right.standard_error)
            same(told_by(asked.body["chances"][row["team"]]["champion"][n])[0], row["value"])
            checked += 1
        for game in future.season.remaining[:2]:
            team = asked.teams[0]
            told = ask(world, f"chance of champion({team}) if {game.id} = {game.home}").rows[0]
            after = future.scenario(force={game.id: game.home})
            right = SeasonComparison(future, after).probability(future.team(team).champion)
            assert (told["now"], told["value"], told["change_error"]) == (
                right.before, right.after, right.standard_error,
            )  # fmt: skip
            checked += 1
    assert checked >= 4 * len(asked.made) > 20
    # A service says what a projector alone would, from the records it had.
    service, night = rehearsal(tmp_path / "s", draws=80, seed=SEED)
    with service:
        service.run(night.start)
        p = service.projector.projections[-1]
        season = service.projector.records.read(p.at, p.record["watermarks"]).season
        live = service.projector._live(
            service.projector.records.read(p.at, p.record["watermarks"]), night.provider
        )[0]
        alone = season.simulate(80, seed=SEED, provider=night.provider, live=live,
                                play=tuple(p.record["play"]))  # fmt: skip
        assert alone.id == p.record["simulation"]
        for team in asked.teams:
            told = ask(World(future=alone), f"chance of champion({team})")
            assert told.value == p.chance(team)
