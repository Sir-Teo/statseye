"""Which questions were answered reliably: that the rule is the one written down, that every answer
is counted once and in its place, and that nothing is said of what was never looked at."""

import json
import os
import tempfile
from collections import Counter
from dataclasses import replace
from datetime import timedelta
from math import inf, isclose
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")

from test_engine_season_edition import _script, relied
from test_engine_season_predictions import STUBS
from test_engine_season_travel import DATA, four, refused, seen, soccer, travel
from test_engine_season_yardstick import SOCCER, TENNIS, cup, drawn

from statseye.core import instant, stamp
from statseye.engine.season import __main__ as command
from statseye.engine.season import places, replays, server, yardstick
from statseye.engine.season import trust as module
from statseye.engine.season.application import Application
from statseye.engine.season.ask import Mistake
from statseye.engine.season.blind import HIDES
from statseye.engine.season.competition import REGULAR
from statseye.engine.season.replays import read as record
from statseye.engine.season.soccer import LEAGUES
from statseye.engine.season.travel import Clock, clocked
from statseye.engine.season.workspace import Scenario

assert four and soccer
FULL = os.environ.get("STATSEYE_FULL_ARCHIVE")
LEAGUE, TABLE = ("invented", "basketball"), ("invented", "soccer")
DRAWS = 60
ROOT = Path(__file__).parents[1]


@pytest.fixture(scope="module")
def kept(tmp_path_factory):
    folder = tmp_path_factory.mktemp("kept")
    for recipe in (LEAGUE, TABLE):
        replays.run([recipe], folder, draws=DRAWS, workers=4)
    return folder


@pytest.fixture(scope="module")
def body(kept):
    return module.count([LEAGUE, TABLE], kept, draws=DRAWS)


@pytest.fixture(scope="module")
def cup_(tmp_path_factory):
    return drawn(tmp_path_factory.mktemp("cup"), "cup", cup())


# The rule.


def part(answers=100, score=0.2, plain=0.25, right=0.2, **more):
    return {"answers": answers, "score": score, "beside": {"alike": plain}, "right": right, **more}


def line(*seasons, question="winner", **more):
    """A line of some seasons, each as how far off the forecast was and the plain answer was."""
    told = part(**more)
    return {**told, "question": question, "group": None,
            "seasons": {str(2020 + n): part(score=a, plain=b) for n, (a, b) in enumerate(seasons)}}  # fmt: skip


NEAR, FAR = (0.2, 0.25), (0.25, 0.2)


@pytest.mark.parametrize(("seasons", "word"), [
    ([NEAR] * 3, "reliable"), ([NEAR] * 4, "reliable"), ([NEAR] * 2, "untold"), ([NEAR], "untold"),
    ([FAR], "untold"), ([FAR] * 2, "untold"), ([FAR] * 3, "plain"),
    ([NEAR, NEAR, FAR], "untold"), ([NEAR, FAR, FAR], "plain"),
    ([NEAR, NEAR, FAR, FAR], "plain"), ([NEAR, NEAR, NEAR, FAR], "untold"),
    ([(0.2, 0.2)] * 3, "plain"),  # As near is not nearer.
])  # fmt: skip
def test_the_word_goes_by_the_seasons_in_which_it_was_nearer(seasons, word):
    said, why = module.verdict(line(*seasons))
    assert said == word and why.endswith(".")
    near = seasons.count(NEAR)
    if word == "plain" and near:
        assert f"{near} of {len(seasons)} seasons" in why


def test_it_has_to_be_nearer_than_everything_plain():
    two = {"score": 0.2, "beside": {"alike": 0.25, "even": 0.19}}
    assert not module.nearer(two) and module.nearer(two | {"beside": {"alike": 0.25, "even": 0.21}})


def test_what_was_only_set_beside_its_own_answer_has_no_word():
    """That a result taken in brought it nearer does not make it better than a plain guess."""
    for seasons, near in (([NEAR] * 4, 4), ([NEAR, FAR, FAR], 1)):
        x = line(*seasons, question="put")
        assert module.verdict(x)[0] != "untold"
        told = x | {"beside": {"before": 0.25}}
        word, why = module.verdict(told)
        assert word == "untold" and "never set beside a plain guess" in why
        assert f"in {near} of {len(seasons)} seasons" in why
        assert module.verdict(x | {"beside": {"before": 0.25, "alike": 0.25}})[0] != "untold"
    for x in module.read()["competitions"][0]["lines"]:
        assert (set(x["beside"]) == {"before"}) is (x["question"] in ("given", "put"))


def test_few_answers_are_too_few_however_they_went():
    assert module.verdict(line(NEAR, NEAR, NEAR, answers=module.ROWS))[0] == "reliable"
    word, why = module.verdict(line(NEAR, NEAR, NEAR, answers=module.ROWS - 1))
    assert word == "untold" and str(module.ROWS - 1) in why


def test_what_happens_once_a_season_takes_more_seasons():
    for n, word in ((module.ONCE, "reliable"), (module.ONCE - 1, "untold"), (4, "untold"),
                    (1, "untold")):  # fmt: skip
        said, why = module.verdict(line(*[NEAR] * n, question="title"))
        assert said == word
        assert ("once a season" in why) is (word == "untold")
    assert [k for k, q in module.QUESTIONS.items() if q.once] == ["title"]


def test_chances_that_are_further_off_than_if_they_were_right_are_too_sure():
    """By five parts in a hundred, and from just over that."""
    limit = 0.2 * (1 + module.SLACK)
    assert module.verdict(line(NEAR, NEAR, NEAR, score=limit, right=0.2))[0] == "reliable"
    word, why = module.verdict(line(NEAR, NEAR, NEAR, score=limit * 1.01, right=0.2))
    assert word == "sure" and "6% further off" in why
    # What is too timid is nearer than it would say itself, and that is not held against it.
    assert module.verdict(line(NEAR, NEAR, NEAR, score=0.1, right=0.2))[0] == "reliable"
    # Being too sure is no excuse for being no better than something plain.
    assert module.verdict(line(FAR, FAR, FAR, score=0.4, right=0.2))[0] == "plain"


def test_ranges_that_hold_less_than_they_were_said_to_are_too_narrow():
    ranged = dict(below=10, above=10, width=3.0, said=0.85)
    for held, word in ((80, "reliable"), (79, "sure"), (95, "reliable")):
        said, why = module.verdict(line(NEAR, NEAR, NEAR, held=held, **ranged))
        assert said == word and f"hold 85% and held {held}%" in why
        assert ("too narrow" in why) is (word == "sure")


def test_every_question_stands_for_something_that_is_counted_and_all_that_is_counted_has_one():
    used = [k for q in module.QUESTIONS.values() for k in q.kinds]
    assert set(used) == set(replays.KINDS)
    # One kind is in several only where what is asked tells them apart.
    for k, n in Counter(used).items():
        assert n == 1 or all(q.sorts for q in module.QUESTIONS.values() if k in q.kinds)
    assert set(module.WEAKEST) == set(module.WORDS)
    assert not set(module.NEVER) & set(module.QUESTIONS)


# What is counted.


def test_every_answer_is_counted_once_under_its_question_and_distance(body, kept):
    """Held to a count of the same records made here in another way."""
    for c, recipe in zip(body["competitions"], (LEAGUE, TABLE), strict=True):
        folder = next(p for p in kept.glob(f"*/{c['sport']}-*") if p.is_dir())
        records = [record(p) for p in sorted(folder.glob("*.json.gz"))]
        place = yardstick.opened(recipe, kept)
        end = replays.end_of(place)
        rules, want = place.records.competition, Counter()
        hits, then = Counter(), {}
        for kind in replays.KINDS:
            found, left = replays.over(kind, records, end)
            if replays.KINDS[kind].once and kind != "later" and left[replays.OPEN]:
                continue
            for at, row, chances, way in found:
                if at not in then:
                    then[at] = clocked(place, Clock(instant(at), rules.zone)).read(instant(at))
                season = then[at].season
                key, far = kind, None
                if kind in ("season", "round"):
                    what = row["ask"]["what"]
                    key = {"champion": "title", f"reaches {rules.bracket and rules.bracket.field}":
                           "playoffs"}.get(what, "named" if kind == "season" else "rounds")  # fmt: skip
                key = {"game": "winner", "later": "winner", "week": "half", "wins": "soon",
                       "record": "wins"}.get(key, key)  # fmt: skip
                by = module.QUESTIONS[key].by
                if by == "days":
                    f = season.fixture(row["game"])
                    far = None
                    if f.stage == REGULAR:
                        days = (f.starts - season.cutoff) / timedelta(days=1)
                        far = sum(days > x for x in (1, 7, 30, 90))
                elif by == "games":
                    t = row.get("team") or row["ask"]["team"]
                    n = sum(t in f.sides for f in season.remaining if f.stage == REGULAR)
                    far = sum(n > x for x in (0, 10, 20, 40, 60))
                want[key, far] += 1
                if "yes" in chances[yardstick.FORECAST]:
                    hits[key, far] += way == "yes"
        ends = {"days": [1, 7, 30, 90, None], "games": [0, 10, 20, 40, 60, None]}
        got, came = Counter(), Counter()
        for x in c["lines"]:
            by, g = module.QUESTIONS[x["question"]].by, x["group"]
            far = None if g is None else ends[by].index(g[1] if g[1] is None or by == "days" or
                                                        g[1] in ends[by] else None)  # fmt: skip
            got[x["question"], far] += x["answers"]
            came[x["question"], far] += sum(b["came"] for b in x["bins"])
            assert x["answers"] == sum(s["answers"] for s in x["seasons"].values())
            assert sum(b["answers"] for b in x["bins"]) in (0, x["answers"])
        assert got == want and all(want.values())
        assert {k: v for k, v in came.items() if k in hits} == dict(hits)
        assert not set(c["lacks"]) & {k for k, _ in want}
        assert set(c["lacks"]) | {k for k, _ in want} == set(module.QUESTIONS)
        assert all(c["lacks"].values())


def test_how_far_off_it_was_is_what_replays_says(body, kept):
    """Where a question is one whole kind, its score is the one that the report of that has."""
    report = {}
    for p in kept.glob("*/*/season.json"):
        report[json.loads(p.read_text())["sport"]] = json.loads(p.read_text())["kinds"]
    if not report:  # Where it is kept may change. What it says is worked out again then.
        for recipe in (LEAGUE, TABLE):
            place = yardstick.opened(recipe, kept)
            folder = next(p for p in kept.glob(f"*/{place.sport}-*") if p.is_dir())
            records = [record(p) for p in folder.glob("*.json.gz")]
            report[place.sport] = replays.grade(records, place)["kinds"]
    looked = 0
    for c in body["competitions"]:
        for key in ("margin", "total", "play", "next", "half", "sweep", "soon", "meets"):
            (kind,) = module.QUESTIONS[key].kinds
            x = next((x for x in c["lines"] if x["question"] == key), None)
            told = report[c["sport"]][kind]
            if x is None:
                assert not told["scored"]
                continue
            assert told["scored"] == x["answers"]
            mean = told["score"] if "score" in told else told["scores"][yardstick.FORECAST]
            mean = mean["mean"] if isinstance(mean, dict) else mean
            assert isclose(mean, x["score"], rel_tol=1e-9)
            looked += 1
    assert looked >= 8


def test_the_seasons_are_counted_side_by_side_to_the_same_end(body, kept):
    assert module.count([LEAGUE, TABLE], kept, draws=DRAWS, workers=2) == body


def test_a_season_with_moments_missing_or_given_twice_is_refused(kept, tmp_path):
    import shutil

    with pytest.raises(ValueError, match="given twice"):
        module.count([LEAGUE, LEAGUE], kept, draws=DRAWS)
    copy = Path(shutil.copytree(kept, tmp_path / "copy"))
    next(copy.glob("*/basketball-*/*.json.gz")).unlink()
    with pytest.raises(ValueError, match="1 of .* moments are missing"):
        module.count([LEAGUE], copy, draws=DRAWS)


def test_seasons_replayed_at_different_times_are_counted_from_where_each_is(body, kept, tmp_path):
    """Each run stays under the name of its own code: none is put under another's."""
    import shutil

    (root,) = kept.glob("*-*-*")
    apart = []
    for n, sport in enumerate(("basketball", "soccer")):
        (where,) = root.glob(f"{sport}-*")
        code = str(n) * 64
        into = tmp_path / sport / f"{code[:12]}-{DRAWS}-42" / where.name
        shutil.copytree(where, into)
        for path in into.glob("*.json.gz"):
            replays.write(path, replays.read(path) | {"code": code})
        apart.append((tmp_path / sport, code[:12]))
    folders, codes = zip(*apart, strict=True)
    told = module.count([LEAGUE, TABLE], folders, draws=DRAWS, code=codes)
    assert told["code"] == ["0" * 64, "1" * 64]
    assert told | {"code": body["code"]} == body
    with pytest.raises(ValueError, match="no run of .* name it with --code"):
        module.count([LEAGUE, TABLE], folders, draws=DRAWS, code=codes[0])
    # The same season in two runs that are both named: which is meant is not guessed.
    (tmp_path / "basketball" / f"{'1' * 12}-{DRAWS}-42").symlink_to(
        tmp_path / "basketball" / f"{'0' * 12}-{DRAWS}-42")  # fmt: skip
    with pytest.raises(ValueError, match="several runs of"):
        module.count([LEAGUE], folders, draws=DRAWS, code=codes)
    with pytest.raises(ValueError, match="is of the code 000000000000, in a run of the code 1111"):
        module.count([LEAGUE], folders, draws=DRAWS, code=codes[1])


def test_a_range_holds_both_of_its_ends():
    said = [[2, 0.05], [3, 0.45], [4, 0.45], [5, 0.05]]
    chances = {module.FORECAST: said, **dict.fromkeys(("alike", "even"), said)}
    low, high, mass = module.replays.between(said)
    assert (low, high) == (3, 4)
    found = [module._scored("record", chances, way) for way in (2, 3, 4, 5)]
    assert [(x["below"], x["held"], x["above"]) for x in found] == [
        (True, False, False), (False, True, False), (False, True, False), (False, False, True)]  # fmt: skip
    assert all(x["mass"] == mass and x["width"] == 1 for x in found)


def test_how_far_off_right_chances_would_be_is_of_the_chances_and_not_of_what_came():
    chances = {module.FORECAST: {"yes": 0.8, "no": 0.2}, "alike": {"yes": 0.5, "no": 0.5},
               "even": {"yes": 0.5, "no": 0.5}}  # fmt: skip
    held = [{**module._scored("season", chances, way), "season": "1", "at": "a", "team": "x",
             "game": None} for way in ("yes", "no", "no")]  # fmt: skip
    assert [round(x["score"], 9) for x in held] == [0.04, 0.64, 0.64]
    told = module.cell(held)
    assert isclose(told["right"], 0.16) and isclose(told["score"], (0.04 + 0.64 + 0.64) / 3)
    assert isclose(told["beside"]["alike"], 0.25)


def test_a_count_reads_back_as_it_was_written(body, tmp_path):
    file = tmp_path / "in" / "count.json"
    module.write(file, body)
    back = module.read(file)
    assert module.words(back) == module.words(body)
    for c, d in zip(body["competitions"], back["competitions"], strict=True):
        for x, z in zip(c["lines"], d["lines"], strict=True):
            assert module.verdict(x) == module.verdict(z) and x["answers"] == z["answers"]
            assert isclose(x["score"], z["score"], rel_tol=1e-5)
    file.write_text(json.dumps(back | {"format": module.FORMAT + 1}))
    with pytest.raises(ValueError, match="no count of this kind"):
        module.read(file)


# What comes with the package.


def test_what_comes_with_the_package_is_of_the_ten_seasons_and_names_no_team():
    body = module.read()
    seasons = [(c["sport"], c["competition"], c["forecast"]["made"],
                [s["season"] for s in c["seasons"]]) for c in body["competitions"]]  # fmt: skip
    leagues = ("premier-league", "la-liga", "bundesliga", "serie-a", "ligue-1")
    four = ["2023", "2024", "2025", "2026"]
    # The NBA's two forecasts are counted apart, over the same seasons, the default one first.
    assert seasons[:2] == [("basketball", "nba", "unsure", four),
                           ("basketball", "nba", "learned", four)]  # fmt: skip
    assert [(sport, k, there) for sport, k, _, there in seasons[2:]] == [
        *(("soccer", k, ["2018"]) for k in leagues), ("tennis", "slam", ["2014"])]  # fmt: skip
    for c in body["competitions"]:
        if c["sport"] == "soccer":
            assert c["forecast"] == body["competitions"][2]["forecast"] and len(c["lines"]) == 31
    text = module.MEASURED.read_text(encoding="utf-8")
    assert '"team"' not in text and "16106127" not in text
    for c in body["competitions"]:
        for x in c["lines"]:
            assert set(x) <= {"question", "group", "answers", "moments", "teams", "games", "score",
                              "beside", "right", "said", "held", "below", "above", "width", "bins",
                              "seasons"}  # fmt: skip
            assert x["answers"] == sum(s["answers"] for s in x["seasons"].values())
            if "said" in x:
                assert x["held"] + x["below"] + x["above"] == x["answers"]
    new, old = ({(x["question"], *(x["group"] or ())): x for x in c["lines"]}
                for c in body["competitions"][:2])  # fmt: skip
    # Both were asked the same, but for a game that is on, whose plays were not there again.
    assert {k[0] for k in old.keys() - new.keys()} == {"play", "next"} and new.keys() <= old.keys()
    assert all(new[k]["answers"] == old[k]["answers"] for k in new)
    after, before = ({k: module.verdict(x)[0] for k, x in c.items()} for c in (new, old))
    # What is told people in the documents.
    for words in (after, before):
        assert {v for (k, *_), v in words.items() if k == "winner"} == {"reliable"}
        assert {v for (k, *_), v in words.items() if k == "title"} == {"untold"}
    assert {k: (before[k], v) for k, v in after.items() if v != before[k]} == {
        ("wins", 61, None): ("sure", "reliable"), ("wins", 11, 20): ("sure", "reliable"),
        ("playoffs", 61, None): ("plain", "untold"), ("rounds", 61, None): ("plain", "untold"),
        ("rounds", 21, 40): ("untold", "reliable"), ("rounds", 11, 20): ("sure", "reliable"),
        ("both", 21, 40): ("plain", "untold"), ("both", 11, 20): ("plain", "untold"),
    }
    assert [after["wins", *g] for g in ((61, None), (41, 60), (21, 40), (11, 20), (1, 10))] == [
        "reliable", "sure", "sure", "reliable", "reliable"]  # fmt: skip
    assert {after["playoffs", *g] for g in ((41, 60), (21, 40), (11, 20), (1, 10))} == {"plain"}
    assert {module.verdict(x)[0] for c in body["competitions"][2:] for x in c["lines"]} == {
        "untold"
    }


# Of a competition that is here.


class Holds:
    """What an application has of it."""

    def __init__(self, body=None):
        self.measured = body


def as_counted(place, body, *lines, forecast=None, lacks=None):
    """A count of a competition that is said to be this one."""
    return Holds({**body, "competitions": [{
        "sport": place.sport, "competition": place.competition,
        "forecast": forecast or module.forecast(place), "whole": 12, "lacks": lacks or {},
        "seasons": [{"season": str(n), "title": f"{n}", "moments": 1} for n in range(3)],
        "lines": list(lines)}]})  # fmt: skip


def test_nothing_is_said_of_what_is_made_up_or_of_another_forecast(four, body):
    real = replace(four, invented=False)
    mine = as_counted(real, body, line(NEAR, NEAR, NEAR, question="margin"))
    assert module.look(mine, real, "margin")["word"] == "reliable"
    for app, place, why in (
        (mine, replace(four, invented=True), "made up"),
        (mine, replace(real, provider=None), "nothing is forecast"),
        (mine, replace(real, competition="else"), "no season of this competition"),
        (as_counted(real, body, line(NEAR, NEAR, NEAR, question="margin"),
                    forecast={"made": "learned", "scale": 12.0, "home": 2.0}), real, "another"),
        (as_counted(real, body, lacks={"margin": "nobody kept it"}), real, "kept it"),
        (as_counted(real, body), real, "so far ahead"),
    ):  # fmt: skip
        told = module.look(app, place, "margin")
        assert told["word"] == "never" and why in told["why"].lower(), why
        assert told["asks"] == module.QUESTIONS["margin"].asks
    for key, (asks, why) in module.NEVER.items():
        told = module.look(mine, real, key)
        assert (told["word"], told["asks"]) == ("never", asks) and why[1:] in told["why"]


def test_a_forecast_is_named_by_how_it_is_made_and_with_which_numbers(four, monkeypatch):
    class Other:
        law = None

    was = module.forecast(replace(four, provider=places.learned))
    assert was == {"made": "learned", "scale": places.SCALE, "home": places.HOME}
    monkeypatch.setattr(places, "SCALE", places.SCALE + 1)
    assert module.forecast(replace(four, provider=places.learned)) != was
    told = module.forecast(replace(four, provider=places.counted))
    assert told["made"] == "counted" and len(told) == 4
    assert module.forecast(replace(four, provider=Other()))["made"].endswith("Other")


def test_a_competition_counted_with_two_forecasts_is_told_by_its_own(four, body):
    real = replace(four, invented=False)
    kept = [replace(real, provider=p) for p in (places.unsure, places.learned)]
    names = [module.forecast(p) for p in kept]
    assert names[0] == names[1] | {"made": "unsure"}
    near, far = line(NEAR, NEAR, NEAR, question="margin"), line(FAR, FAR, FAR, question="margin")
    counts = [as_counted(real, body, x, forecast=n).measured["competitions"][0]
              for x, n in zip((near, far), names, strict=True)]  # fmt: skip
    for order in (counts, counts[::-1]):
        app = Holds({**body, "competitions": order})
        told = [module.look(app, p, "margin")["word"] for p in kept]
        assert told == ["reliable", "plain"]
        app.places = {real.key: kept[1]}
        shown = module.board(app, SimpleNamespace(sport=real.sport, competition=real.competition))
        assert [c["by"] for c in shown["competitions"] if c["here"]] == [
            "with each team's strength taken as known"]  # fmt: skip
        assert len({c["by"] for c in shown["competitions"]}) == 2
        heads = [x for x in module.words(app.measured).splitlines() if x.startswith("## ")][:2]
        ends = ["with the doubt about each team", "with each team's strength taken as known"]
        assert [x.split(", ")[-1] for x in heads] == ends[:: 1 if order is counts else -1]


def test_a_distance_has_one_group_and_ends_are_in_the_nearer_one():
    assert [module.span(n, "games") for n in (0, 1, 10, 11, 20, 21, 40, 41, 60, 61, 200)] == [
        (0, 0), (1, 10), (1, 10), (11, 20), (11, 20), (21, 40), (21, 40), (41, 60), (41, 60),
        (61, inf), (61, inf)]  # fmt: skip
    assert [module.span(d, "days")[1] for d in (0.0, 1.0, 1.01, 7.0, 7.01, 30.0, 90.0, 90.1)] == [
        1, 1, 7, 7, 30, 30, 90, inf]  # fmt: skip


def where(place, share):
    """The season as it was known when so much of it was over."""
    at = place.start + (place.end - place.start) * share
    return place.read(at).season


def test_a_question_in_words_is_told_from_every_other_with_how_far_ahead_it_is(four, soccer):
    season = where(four, 0.45)
    a, b = season.competition.ids[:2]
    mine = sorted((f for f in season.remaining if a in f.sides), key=lambda f: (f.starts, f.id))
    f, left = mine[0], sum(f.stage == REGULAR for f in mine)
    other = next(x for x in season.remaining if x.stage == REGULAR and b in x.sides)
    days = (f.starts - season.cutoff) / timedelta(days=1)
    assert left > 2 and days > 0
    home = f"{f.id} = {f.home}"
    for text, want in {
        f"chance of champion({a})": [("title", left)],
        f"chance of not champion({a})": [("title", left)],
        f"chance of playoffs({a})": [("playoffs", left)],
        f"chance of reaches({a}, semifinals)": [("playoffs", left)],
        f"chance of reaches({a}, final)": [("rounds", left)],
        f"chance of wins({a}) >= 3": [("wins", left)],
        f"chance of wins({a}) between 3 and 5": [("wins", left)],
        f"chance of losses({a}) >= 3": [("wins", left)],
        f"average of wins({a}, left)": [("wins", left)],
        f"average of wins({a}, next(1))": [("soon", None)],
        f"average of wins({a}, next({left}))": [("table", None)],
        f'average of wins({a}, "2027-12-31")': [("table", None)],
        f"average of wins({a}, next(99))": [("table", None)],
        f"chance of seed({a}) <= 2": [("place", left)],
        f"chance of first({a})": [("place", left)],
        f"average of margin({a})": [("table", None)],
        f"chance of meets({a}, {b})": [("meets", None)],
        f"average of games({a}, final)": [("stage", None)],
        f"chance of beats({a}, next)": [("winner", days)],
        f"chance of loses({a}, {f.id})": [("winner", days)],
        f"chance of beats({a}, next) and champion({a})": [("both", left)],
        f"chance of champion({a}) and beats({a}, next)": [("both", left)],
        f"chance of champion({a}) given beats({a}, next)": [("given", left)],
        f"chance of champion({a}) given loses({a}, {f.id})": [("given", left)],
        f"stakes of champion({a})": [("stakes", None)],
        f"path to champion({a}) at 60%": [("stakes", None)],
        "rate of pts(somebody)": [("player", None)],
        f"chance of champion({a}) if out(somebody, {a})": [("title", left), ("people", None)],
        f"chance of champion({a}) if cancel({f.id})": [("title", left), ("schedule", None)],
        f'chance of champion({a}) if move({f.id}, "2027-01-01T00:00:00Z")': [
            ("title", left), ("schedule", None)],
        f"chance of champion({a}) if withdraw({b})": [("title", left), ("schedule", None)],
        f"chance of champion({a}) if scenario(mine)": [("title", left), ("result", None), ("people", None),
                                                        ("schedule", None)],
        f"chance of champion({a}) if {home}": [("put", left), ("title", left), ("result", None)],
        f"chance of champion({a}) if {home}, cancel({other.id})": [
            ("title", left), ("result", None), ("schedule", None)],
    }.items():  # fmt: skip
        asked = module.question(text).to_dict()
        assert module._reads(asked, season) == want, text
    # What was never counted together has every part of it, and that it was not.
    for text, parts in {
        f"chance of champion({a}) and champion({b})": ["title", "title", "joined"],
        f"chance of beats({b}, next) and champion({a})": ["winner", "title", "joined"],
        f"chance of beats({a}, next) and wins({a}) >= 3": ["winner", "wins", "joined"],
        f"chance of wins({a}) > wins({b})": ["wins", "wins", "joined"],
        f"chance of champion({a}) given beats({b}, next)": ["title", "winner", "joined"],
        f"chance of champion({a}) given beats({a}, {mine[1].id})": ["title", "winner", "joined"],
        f"chance of beats({a}, {mine[1].id}) and champion({a})": ["winner", "title", "joined"],
        f"chance of wins({a}) >= 3 given beats({a}, next)": ["wins", "winner", "joined"],
        f"chance of count(champion({a}), champion({b})) = 1": ["title", "title", "joined"],
    }.items():
        found = [k for k, _ in module._reads(module.question(text).to_dict(), season)]
        assert list(dict.fromkeys(found)) == list(dict.fromkeys(parts)), text
    assert module.left(season, {a}) == left
    each = max(sum(t in f.sides for f in season.remaining if f.stage == REGULAR)
               for t in season.competition.ids)  # fmt: skip
    assert module._reads(module.question("average of wins(team) for each team").to_dict(),
                         season) == [("wins", each)]  # fmt: skip
    # Where a game can be drawn, what is not won may not be lost.
    table = where(soccer, 0.3)
    t = table.competition.ids[0]
    assert module._reads(module.question(f"average of losses({t})").to_dict(), table) == [
        ("table", None)]  # fmt: skip
    assert module._reads(module.question(f"chance of finishes({t}, relegated)").to_dict(), table)[
        0][0] == "named"  # fmt: skip
    assert module._reads(module.question(f"chance of finishes({t}, champion)").to_dict(), table)[
        0][0] == "title"  # fmt: skip


def test_a_game_that_is_on_or_of_a_postseason_is_another_question(four, cup_):
    season = where(four, 0.45)
    f = next(f for f in season.remaining if f.stage == REGULAR and f.starts)
    assert module._winner(f, season)[0] == "winner"
    began = replace(f, starts=season.cutoff)
    assert module._winner(began, season) == ("play", None)
    assert module._winner(replace(f, starts=None), season) == ("winner", 0.0)
    assert module._winner(None, season) == ("stage", None)
    last = four.read(four.end).season
    later = next(f for f in last.fixtures if f.stage != REGULAR)
    assert module._winner(later, season) == ("stage", None)
    # In a knockout there is nothing else, so its matches are told by how far off they are.
    cup = cup_.read(cup_.start).season
    g = next(f for f in cup.fixtures if f.starts and f.starts > cup.cutoff)
    key, days = module._winner(g, cup)
    assert key == "winner" and isclose(days, (g.starts - cup.cutoff) / timedelta(days=1))
    assert module.left(cup) is None


def test_a_question_with_parts_is_told_by_each_and_no_better_than_the_least(four, body):
    real = replace(four, invented=False)
    season = where(real, 0.45)
    a, b = season.competition.ids[:2]
    group = list(module.span(module.left(season, {a}), "games"))
    app = as_counted(
        real, body, line(NEAR, NEAR, NEAR, question="wins", held=80, below=10, above=10,
                         width=3.0, said=0.8) | {"group": group},
        line(FAR, FAR, FAR, question="place") | {"group": group},
        line(NEAR, NEAR, NEAR, question="put") | {"group": group, "beside": {"before": 0.25}},
    )  # fmt: skip
    one = module.of(app, real, f"average of wins({a})", season)
    assert one["word"] == "reliable" and one["parts"] == []
    two = module.of(app, real, f"chance of wins({a}) > 3 and seed({a}) <= 2", season)
    assert [p["word"] for p in two["parts"]] == ["reliable", "plain", "never"]
    assert two["word"] == "never" and "one thing beside the next game" in two["why"]
    assert module.of(app, real, "past share of home_win", season) is None
    same = module.of(app, real, f"chance of wins({a}) > wins({b})", season)
    assert [p["word"] for p in same["parts"]] == ["reliable", "never"]  # What is alike, once.
    # Something put in before it was asked is told as something put in by the question is.
    s = Application([real]).select({"cutoff": stamp(season.cutoff)})
    f = next(f for f in season.remaining if a in f.sides)
    put = replace(s, scenario=Scenario(force={f.id: {"winner": a}}))
    told = module.of(app, real, f"average of wins({a})", season, put)
    by = module.of(app, real, f"average of wins({a}) if {f.id} = {a}", season)
    assert told == by and [p["word"] for p in told["parts"]] == ["untold", "reliable", "never"]
    assert module.of(app, real, f"average of wins({a})", season, s) == one
    out = replace(s, scenario=Scenario(cancel=(f.id,)))
    assert module.put_in(out) == ["schedule"]
    assert module.put_in(replace(s, scenario=Scenario(out={"x": {"team": a, "games": None}}))) == [
        "people"
    ]


def test_the_whole_board_is_there_for_any_competition(body, four):
    real = replace(four, invented=False)
    app = Application([real])
    s = app.select()
    told = app.answer("trust", s)["data"]
    assert told["here"] is None and "no season of this competition" in told["why"]
    assert [c["competition"] for c in told["competitions"]] == [
        "nba", "nba", "premier-league", "la-liga", "bundesliga", "serie-a", "ligue-1",
        "slam"]  # fmt: skip
    nba, old = told["competitions"][:2]
    assert nba["by"] and old["by"] and nba["by"] != old["by"]
    assert [sum(c["words"].values()) for c in (nba, old)] == [len(nba["lines"]), 54]
    for c in (nba, old):
        assert {x["question"] for x in c["lines"]} | {x["question"] for x in c["lacks"]} == set(
            told["questions"])  # fmt: skip
    assert len(told["never"]) == len(module.NEVER)
    for x in nba["lines"] + old["lines"]:
        assert x["says"] == module.WORDS[x["word"]] and 0 <= x["nearer"] <= x["seasons"]
        assert x["seasons"] == (1 if x["question"] in ("play", "next") else 4)
        assert (x["far"] is None) == (x["group"] is None)
        assert x["nearest"] in told["beside"]
    assert {x["far"] for x in nba["lines"] if x["question"] == "title"} == {
        "61–82 games left", "41–60 games left", "21–40 games left", "11–20 games left",
        "1–10 games left", "once the table is over"}  # fmt: skip
    # With a count of its own it is that one that is shown.
    mine = Application([real])
    mine.measured = as_counted(real, body, line(NEAR, NEAR, NEAR, question="margin")).measured
    told = mine.answer("trust", mine.select())["data"]
    assert told["here"] == [real.sport, real.competition] and told["why"] is None
    assert [x["word"] for x in told["competitions"][0]["lines"]] == ["reliable"]


def test_an_application_takes_a_count_from_a_file(body, four, soccer, tmp_path):
    from statseye.engine.season.travel import Traveller

    file = tmp_path / "count.json"
    module.write(file, body)
    for app in (Application([four], measured=file), Traveller([four], warm=False, measured=file)):
        told = app.answer("trust", app.select())["data"]
        assert [c["seasons"] for c in told["competitions"]] == [1, 1]
        assert [c["sport"] for c in told["competitions"]] == ["basketball", "soccer"]


# Beside the answers.


def test_every_answer_has_its_word_beside_it(four):
    app = Application([four])
    s = app.select({"cutoff": stamp(where(four, 0.45).cutoff), "draws": 200})
    season = app.place(s).read(s.cutoff).season
    a = season.competition.ids[0]
    f = next(f for f in season.remaining if a in f.sides)
    told = app.answer("ask", s, question=f"chance of champion({a})")["data"]["answers"]
    assert [x["trust"] for x in told] == [
        module.of(app, four, f"chance of champion({a})", season)]  # fmt: skip
    assert told[0]["trust"]["word"] == "never" and "made up" in told[0]["trust"]["why"]
    put = app.select({**s.to_dict(), "scenario": {"force": {f.id: {"winner": a}}}})
    was, now = app.answer("ask", put, question=f"chance of champion({a})")["data"]["answers"]
    assert was["trust"] == told[0]["trust"]
    assert [p["asks"] for p in now["trust"]["parts"]][-1] == module.NEVER["result"][0]
    asks_of = lambda *keys: {module.QUESTIONS[k].asks for k in keys}  # noqa: E731
    for over, asks in {
        "tomorrow": asks_of("winner"), "week": asks_of("winner", "soon"),
        "table": asks_of("winner", "wins"),
        "season": asks_of("wins", "playoffs", "rounds", "title"),
        "playoffs": asks_of("rounds", "title", "meets") | {module.NEVER["stage"][0]},
    }.items():  # fmt: skip
        told = app.answer("predictions", s, over=over)["data"]["trust"]
        found = {x["asks"] for x in told} - {module.NEVER["stakes"][0]}
        assert found <= asks and (found == asks or over in ("tomorrow", "week")), over
        assert (over == "season") is (module.NEVER["stakes"][0] not in {x["asks"] for x in told})
    told = app.answer("predictions", put, over="season")["data"]["trust"]
    assert told[-1]["asks"] == module.NEVER["result"][0]


def test_a_round_is_told_it_and_the_board_is_open_before_an_answer_but_not_in_a_blind_one(
    four, tmp_path
):
    app = travel(four)
    assert seen(app, "trust")["here"] is None
    day = seen(app, "travel")["places"][0]["days"][2]
    app.act({"do": "begin", "at": day})
    assert seen(app, "trust")["competitions"]
    team = four.records.competition.ids[0]
    app.act({"do": "choose", "team": team, "what": "champion", "remembers": "no"})
    assert seen(app, "trust")["competitions"]
    app.act({"do": "estimate", "chance": 0.4, "change": "a defeat"})
    told = seen(app, "reveal")["trust"]
    assert told == module.told_of(app, four, app.at(app.round.now), "champion", team)
    app.act({"do": "leave"})
    app.act({"do": "deal"})
    assert HIDES in refused("", seen, app, "trust")


# The command and the page.


def test_the_command_prints_the_count_and_makes_one(kept, body, tmp_path, capsys):
    assert command.main(["trust"]) == 0
    said = capsys.readouterr().out
    assert said.strip() == module.words(module.read()).strip()
    assert "| Who wins a game | within a day | **Reliable so far** |" in said
    file = tmp_path / "mine.json"
    assert command.main(["trust", "--sport", "basketball", "--sport", "soccer", "--from", str(kept),
                         "--into", str(file), "--draws", str(DRAWS), "--workers", "1"]) == 0  # fmt: skip
    made = capsys.readouterr().out
    assert made.strip() == module.words(body).strip()
    assert command.main(["trust", "--measured", str(file)]) == 0
    assert capsys.readouterr().out == made
    for wrong in (["--from", str(kept)], ["--sport", "soccer"], ["--into", str(file)],
                  ["--sport", "soccer", "--from", str(kept)],
                  ["--sport", "soccer", "--from", str(kept), "--into", str(file), "--measured",
                   str(file)],
                  ["--sport", "soccer", "--from", str(kept), "--into", str(file), "--workers",
                   "0"]):  # fmt: skip
        before = file.read_bytes()
        assert command.main(["trust", *wrong]) == 2
        said = capsys.readouterr().err
        assert "refused" in said and ("--measured" not in wrong or "and not --measured" in said)
        assert file.read_bytes() == before


PAGE = """
const SHELL={hidden:false},pct0=p=>`${Math.round(100*p)}%`,shown=[];
function button(t,make){shown.push(text({kids:make().flat(9)}));return t}
const link=(t,x)=>{nav.push(x);return t},pick=(t,v,l,set)=>{l.forEach(x=>set(x[0]));return l.map(x=>x[1]).join(" | ")},go=x=>nav.push(x);
async function view(of){return BODY}
"""


def page(payload, folder, here=None):
    html = (Path(server.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("async function trust()")
    code = relied(html) + html[i : html.index("\nconst MARK=", i)]
    stubs = STUBS[: STUBS.index("const dialogs=")].replace("HERE", json.dumps(here or {"sel": {}}))
    end = "const k=await trust();return JSON.stringify({text:text({kids:k.flat(9)}),shown,nav});"
    told = _script(stubs + PAGE.replace("BODY", json.dumps(payload)) + code + end, folder)
    for wrong in ("undefined", "NaN", "[object", "null"):
        assert wrong not in told["text"] + " ".join(told["shown"]), wrong
    return told


def test_the_page_says_which_questions_and_shows_what_each_word_rests_on(four, tmp_path):
    app = Application([four])
    d = app.answer("trust", app.select())["data"]
    for n, c in enumerate(d["competitions"]):
        told = page(d, tmp_path, {"sel": {}, "rc": str(n)})
        text = told["text"]
        assert "For what is selected here nothing can be said" in text
        for word in c["words"]:
            assert module.WORDS[word] in text
        for x in c["lacks"] + [{"why": w["why"]} for w in d["never"]]:
            assert x["why"][1:] in text
        assert len(told["shown"]) == len(c["lines"])  # Each can be looked into.
        for x, says in zip(sorted(c["lines"], key=lambda x: x["why"]),
                           sorted(told["shown"], key=lambda t: t), strict=False):  # fmt: skip
            assert x["why"] in " ".join(told["shown"]) and "Nearer than a plain guess in" in says
        assert [x for x in told["nav"] if "rc" in x] == [{"rc": i} for i in range(8)]
    new, old = (" ".join(page(d, tmp_path, {"sel": {}, "rc": n})["text"].split())
                for n in "01")  # fmt: skip
    # Distances next to each other are told as one, and no others.
    for said in (new, old):
        assert "Who wins a game , at every distance" in said
    wins, later = "How many games a team has won at the end of the season", "gets to a later round"
    assert f"{wins} , 61 to 82 games left; 1 to 20 games left" in new
    assert f"{wins} , 21 to 60 games left" in new
    assert f"{later} , 11 to 40 games left" in new
    assert f"{wins} , 11 to 82 games left" in old and f"{wins} , 1 to 10 games left" in old
    assert f"{later} , 21 to 40 games left; 1 to 10 games left; once the table" in old


def test_the_pages_word_beside_an_answer_has_every_part(tmp_path):
    html = (Path(server.__file__).parent / "application.html").read_text(encoding="utf-8")
    one = {"word": "sure", "says": "x", "why": "Too narrow.", "asks": "how many", "far": "a day",
           "parts": []}  # fmt: skip
    two = one | {"word": "never", "parts": [one, one | {"word": "never", "why": "Not looked at."}]}
    stubs = STUBS[: STUBS.index("const dialogs=")].replace("HERE", "{}")
    page_ = "const link=(t,x)=>{nav.push(x);return t},SHELL={hidden:HIDDEN};"
    end = f"""return JSON.stringify([{json.dumps(one)},{json.dumps(two)},null].map(x=>text(relied(x))));"""
    for hidden in ("false", "true"):
        source = stubs + page_.replace("HIDDEN", hidden) + relied(html) + end
        a, b, none = _script(source, tmp_path)
        assert "Useful, but too sure" in a and "How many (a day). Too narrow." in a and none == ""
        assert "Never measured" in b and "Too narrow." in b and "Not looked at." in b
        assert ("how it was counted" in a) is (hidden == "false")


def test_a_question_that_cannot_be_read_is_not_told():
    with pytest.raises(Mistake):
        module.question("chance of")


def test_every_word_of_the_page_is_one_that_is_given():
    html = (Path(server.__file__).parent / "application.html").read_text(encoding="utf-8")
    (row,) = [x for x in html.splitlines() if x.startswith("const RELY=")]
    for word, says in module.WORDS.items():
        assert f"{word}:[" in row and f'"{says}"' in row


# With the archives at hand.


@pytest.mark.skipif(
    not FULL, reason="set STATSEYE_FULL_ARCHIVE to play the seasons of the archives"
)
@pytest.mark.parametrize("n", range(14))
def test_the_forecast_here_is_still_the_one_that_was_counted(n):
    """The seasons played out from the first moment of each are the same ones, to the last digit."""
    c, held = [(c, x) for c in module.read()["competitions"] for x in c["seasons"]][n]
    if c["sport"] == "basketball":
        root = DATA.resolve().parent
        plays = [root / "realtime/plays", *([ROOT / ".archives/nba-plays-2025-26"])]
        recipe = "nba", int(held["season"]), str(DATA), [str(p) for p in plays]
    else:
        # A league of the soccer archive is opened by its country. England's needs none.
        country = {v.key: (k,) for k, v in LEAGUES.items()}.get(c["competition"], ())
        recipe = c["sport"], {"soccer": SOCCER, "tennis": TENNIS}[c["sport"]], *country
    with tempfile.TemporaryDirectory() as folder:
        place = yardstick.opened(recipe, Path(folder))
        if c["forecast"]["made"] == "learned":  # The NBA was counted with it too, before.
            (place,) = places.exactly([place])
        assert module.forecast(place) == c["forecast"]
        # As it was then: without the games that were only listed once the season was on.
        at, mine = instant(held["first"]["at"]), module.read()
        app = Application([clocked(place, Clock(at, place.records.competition.zone))])
        s = app.select(
            {"cutoff": held["first"]["at"], "draws": mine["draws"], "seed": mine["seed"]}
        )
        assert app.world(s).before.id == held["first"]["simulation"]
        assert module.counted(app, place)[0] is not None
