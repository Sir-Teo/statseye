"""How far ahead a forecast saw: that each one is counted once, in its place, and only with what was
known, and that a day to try gives nothing away."""

import gzip
import json
from collections import Counter
from dataclasses import replace
from datetime import timedelta
from math import inf, isclose
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")

from test_engine_season_rounds import other
from test_engine_season_travel import refused, seen

from statseye.core import canonical, instant, stamp
from statseye.engine.season import __main__ as command
from statseye.engine.season import places, reach, settle
from statseye.engine.season import replays as r
from statseye.engine.season import yardstick as y
from statseye.engine.season.travel import Clock, Timed, Traveller, clocked, lines, question

DRAWS = 100
LEAGUE, TABLE = ("invented", "basketball"), ("invented", "soccer")


@pytest.fixture(scope="module")
def four(tmp_path_factory):
    return places.league(tmp_path_factory.mktemp("four") / "four.sqlite")


@pytest.fixture(scope="module")
def two(four, tmp_path_factory):
    """Two years of the league, the first with another history of its own."""
    late = max((f for f in four.read(four.end).season.regular), key=lambda f: f.starts).id

    def change(fact, value):
        if fact.event_id == late and fact.kind == "result":
            (a, x), (b, z) = value["score"].items()
            return {"score": {a: z, b: x}}
        return value

    folder = tmp_path_factory.mktemp("two")
    return {s: other(four, folder / f"{s}.sqlite", season=s, back=timedelta(days=back), change=way)
            for s, back, way in (("2026", 364, change), ("2027", 0, lambda f, v: v))}  # fmt: skip


@pytest.fixture(scope="module")
def made(two, tmp_path_factory):
    """Every moment of both, as a run keeps them."""
    found = {}
    for s, place in two.items():
        folder = tmp_path_factory.mktemp(f"copies-{s}")
        found[s] = [r.moment(place, at, to, draws=DRAWS, seed=42, folder=folder)
                    | {"code": "c" * 64, "inputs": s * 16, "edition": s}
                    for at, to in y.moments(place)]  # fmt: skip
    return found


@pytest.fixture(scope="module")
def ends(two):
    return {s: r.end_of(p) for s, p in two.items()}


@pytest.fixture(scope="module")
def rows(two, made, ends):
    return {s: list(reach.lines(made[s], two[s], ends[s])) for s in two}


# One line for each forecast.


def test_every_forecast_of_the_five_things_has_a_line_that_says_where_it_is_from(
    two, made, rows, ends
):
    (proper,) = {f"reaches {p.records.competition.bracket.field}" for p in two.values()}
    for s in two:
        wanted = {"winner": 0, "wins": 0, "seed": 0, "playoffs": 0, "title": 0}
        for m in made[s]:
            told = m["issued"]["told"]
            wanted["winner"] += len(told["game"]) + len(told["later"])
            wanted["wins"] += len(told["record"])
            wanted["seed"] += len(told["place"])
            for q in told["round"]:
                wanted["playoffs"] += q["ask"]["what"] == proper
                wanted["title"] += q["ask"]["what"] == "champion"
        assert {a: sum(x["aim"] == a for x in rows[s]) for a in wanted} == wanted
        assert all(wanted.values())
        by = {m["issued"]["at"]: m for m in made[s]}
        for x in rows[s]:
            assert (x["season"], x["mode"], x["code"], x["inputs"]) == (
                s, "recorded", "c" * 64, s * 16)  # fmt: skip
            assert (x["draws"], x["seed"], x["sport"], x["competition"]) == (
                DRAWS, 42, "basketball", "four")  # fmt: skip
            assert x["moment"] == by[x["at"]]["id"]
            assert x["simulation"] == by[x["at"]]["issued"]["simulations"][y.FORECAST]
        assert len({(x["at"], x["aim"], x["id"]) for x in rows[s]}) == len(rows[s])
        # What came is read from the results, counted here in another way.
        end = ends[s][0]
        for x in rows[s]:
            if x["aim"] == "wins":
                t = x["target"]["team"]
                won = sum(f.result.winner == (1 if f.home == t else -1)
                          for f in end.regular if t in f.sides)  # fmt: skip
                assert x["came"] == won and x["status"] == "scored"


def test_how_far_ahead_it_was_goes_by_the_schedule_of_that_day(two, rows):
    for s, place in two.items():
        for x in rows[s]:
            season = clocked(place, Clock(instant(x["at"]))).read(instant(x["at"])).season
            if x["aim"] == "winner":
                f = season.fixture(x["target"]["game"])
                assert isclose(x["days"], (f.starts - season.cutoff) / timedelta(days=1))
                assert x["days"] > 0 and f.remaining
            else:
                t = x["target"]["team"]
                own = [f for f in season.regular if t in f.sides]
                assert x["left"] == sum(f.remaining for f in own)
                assert x["played"] + x["left"] + x["owed"] == season.competition.games


def test_games_that_nobody_has_listed_yet_are_owed_and_not_filled_in(two, made, ends):
    """As in the NBA until December: the files have them, and nobody knew of them."""
    hidden = [f.id for f in sorted(ends["2027"][0].regular, key=lambda f: f.starts)][-2:]
    place = replace(two["2027"], unset=lambda id: id in hidden)
    sides = Counter(t for f in ends["2027"][0].regular if f.id in hidden for t in f.sides)
    told = [{**m, "issued": m["issued"] | {"told": {"record": m["issued"]["told"]["record"]}}}
            for m in made["2027"]]  # fmt: skip
    rows = list(reach.lines(told, place, ends["2027"]))
    by, whole = ({(x["at"], x["target"]["team"]): x for x in held}
                 for held in (rows, reach.lines(told, two["2027"], ends["2027"])))  # fmt: skip
    begun = min(f.starts for f in ends["2027"][0].regular if f.id in hidden)
    early = {k: x for k, x in by.items() if instant(k[0]) < begun}
    assert early and all(x["owed"] == sides[k[1]] for k, x in early.items())
    assert all(x["left"] + x["owed"] == whole[k]["left"] for k, x in by.items())
    # They stand apart from the rest, since the question is another one.
    groups = reach.season(rows, made["2027"], place, ends["2027"])["aims"]["wins"]
    assert sum(g["rows"] for g in groups["partial"]) == sum(x["owed"] > 0 for x in rows)
    assert sum(g["rows"] for g in groups["whole"]) == sum(not x["owed"] for x in rows)


def test_the_groups_have_every_distance_once():
    row = lambda days=None, left=None, stage="regular": (  # noqa: E731
        {"left": left} if days is None else {"days": days, "target": {"stage": stage}})  # fmt: skip
    assert [reach.group(row(left=n)) for n in (82, 61, 60, 41, 40, 21, 20, 11, 10, 1, 0)] == [
        (61, inf), (61, inf), (41, 60), (41, 60), (21, 40), (21, 40), (11, 20), (11, 20), (1, 10),
        (1, 10), (0, 0)]  # fmt: skip
    assert [reach.group(row(d)) for d in (0.3, 1.0, 1.1, 7.0, 7.1, 30.0, 31, 90.0, 90.1, 200)] == [
        (0, 1), (0, 1), (1, 7), (1, 7), (7, 30), (7, 30), (30, 90), (30, 90), (90, inf), (90, inf)]  # fmt: skip
    assert reach.group(row(3, stage="playoffs")) is None
    assert [reach.called(g, 82) for g in reach.LEFT] == [
        "61–82", "41–60", "21–40", "11–20", "1–10", "none left"]  # fmt: skip
    assert reach.called((61, inf)) == "61 or more" and reach.called(None) == "postseason"


# What they come to.


def amount(low, high, came, mass=0.8, mean=None, score=1.0, plain=2.0, **more):
    side = lambda s: {"low": low, "high": high, "mass": mass, "score": s,  # noqa: E731
                      "mean": (low + high) / 2 if mean is None else mean}  # fmt: skip
    return {"season": "1", "at": "a", "id": f"{low} {came}", "target": {"team": "x"}, "came": came,
            "status": "scored", "said": side(score), "plain": side(plain), **more}  # fmt: skip


def test_a_range_holds_its_ends_and_a_miss_is_on_one_side():
    held = [amount(3, 6, n, season=s, at=f"{n}", target={"team": t})
            for n, s, t in ((2, "1", "x"), (3, "1", "y"), (6, "2", "x"), (7, "2", "x"), (9, "2", "x"))]  # fmt: skip
    told = reach.amounts(held)
    assert [told[k] for k in ("rows", "held", "below", "above", "seasons", "teams", "moments")] == [
        5, 2, 1, 2, 2, 2, 5]  # fmt: skip
    assert (
        told["width"] == 3 and told["score"] == 1 and told["plain"] == 2 and told["games"] is None
    )
    assert isclose(told["off"], (2.5 + 1.5 + 1.5 + 2.5 + 4.5) / 5) and told["share"] == 0.4
    assert [reach.missed(x) for x in held] == [True, False, False, True, True]


def chance(p, came, plain=0.5, **more):
    ways = {"yes": p, "no": 1 - p}
    return {"season": "1", "at": "a", "id": f"{p}", "target": {"team": "x"}, "came": came,
            "status": "scored",
            "said": {"chances": ways, "score": y.score(ways, came), "right": reach.right(ways)},
            "plain": {"chances": {}, "score": (plain - (came == "yes")) ** 2}, **more}  # fmt: skip


def test_chances_are_held_to_what_they_would_score_if_they_were_right():
    assert reach.right({"yes": 1.0, "no": 0.0}) == 0 and reach.right({"a": 0.5, "b": 0.5}) == 0.25
    # Over every way it can go, each as often as it was said to, that is what comes out.
    for ways in ({"a": 0.7, "b": 0.3}, {"a": 0.5, "b": 0.3, "c": 0.2}):
        assert isclose(sum(p * y.score(ways, w) for w, p in ways.items()), reach.right(ways))
    held = [chance(0.95, "yes"), chance(0.95, "no"), chance(0.1, "no"), chance(0.5, "yes"),
            chance(0.6, "yes")]  # fmt: skip
    told = reach.chances(held)
    assert (told["likelier"], told["level"]) == (3, 1)
    assert (told["sure"], told["sure_came"]) == (3, 2) and isclose(told["sure_said"], 2.8 / 3)
    assert isclose(told["score"], (0.0025 + 0.9025 + 0.01 + 0.25 + 0.16) / 5)
    assert [reach.missed(x) for x in held] == [False, True, False, False, False]
    assert reach.missed(chance(0.1, "yes")) and not reach.missed(chance(0.11, "yes"))
    assert reach.chances([chance(0.5, "yes")])["sure_said"] is None


def test_chances_of_one_size_are_counted_together():
    told = reach.bins(
        [chance(0.0, "no"), chance(0.1, "yes"), chance(0.19, "no"), chance(1.0, "yes")]
    )
    assert [(b["from"], b["rows"], b["came"]) for b in told] == [
        (0.0, 1, 0),
        (0.1, 2, 1),
        (0.9, 1, 1),
    ]
    home = {"came": "home", "said": {"chances": {"home": 0.7, "draw": 0.2, "away": 0.1}}}
    assert reach.bins([home]) == [{"from": 0.7, "to": 0.8, "rows": 1, "said": 0.7, "came": 1}]


def test_the_same_games_are_set_beside_each_other_at_every_distance():
    def game(id, days, score):
        side = {"score": score, "right": 0.2}
        return {"season": "1", "days": days, "target": {"game": id, "stage": "regular"}, "said": side,
                "plain": side}  # fmt: skip

    far = [game("a", 100, 0.4), game("a", 40, 0.3), game("a", 50, 0.1), game("a", 10, 0.2),
           game("a", 0.5, 0.1)]  # fmt: skip
    told = reach.steady([*far, game("b", 3, 0.9)])  # That one was never asked about before.
    assert [x["games"] for x in told] == [1] * 4
    assert [round(x["score"], 9) for x in told] == [0.1, 0.2, 0.2, 0.4]
    assert reach.steady(far[1:]) == []


def test_a_season_is_counted_by_thing_and_distance_and_again_by_hand(two, made, rows, ends):
    for s, place in two.items():
        told = reach.season(rows[s], made[s], place, ends[s])
        assert told["season"] == s and told["games"] == place.records.competition.games
        for aim, how in reach.AIMS.items():
            mine = [x for x in rows[s] if x["aim"] == aim]
            groups = told["aims"][aim]["groups"]
            assert sum(g["rows"] for g in groups) == len(mine) and not told["aims"][aim]["left"]
            for g in groups:
                held = [x for x in mine if (a := reach.group(x)) == (g["group"] and (
                    g["group"][0], inf if g["group"][1] is None else g["group"][1])) or a is g["group"]]  # fmt: skip
                assert len(held) == g["rows"], (aim, g["group"])
                assert isclose(g["score"], sum(x["said"]["score"] for x in held) / len(held))
                assert isclose(g["plain"], sum(x["plain"]["score"] for x in held) / len(held))
                assert g["moments"] == len({x["at"] for x in held})
            if how.by == "games":
                assert sum(g["rows"] for part in ("whole", "partial")
                           for g in told["aims"][aim][part]) == len(mine)  # fmt: skip
        # The scores are those that a replay gives of the same.
        kinds = r.grade(made[s], place)["kinds"]
        one = told["aims"]["wins"]["groups"]
        assert isclose(sum(g["score"] * g["rows"] for g in one) / sum(g["rows"] for g in one),
                       kinds["record"]["scores"][y.FORECAST])  # fmt: skip
        held = kinds["record"]["held"][y.FORECAST]
        assert isclose(sum(g["held"] for g in one) / sum(g["rows"] for g in one), held[1])
        assert isclose(
            sum(g["mass"] * g["rows"] for g in one) / sum(g["rows"] for g in one), held[0]
        )
        champion = next(t for t in place.records.competition.ids
                        if settle.came_about(ends[s][0], t, "champion") == "yes")  # fmt: skip
        assert told["champion"]["team"] == champion
        for m in told["champion"]["moments"]:
            asked = [x["said"]["chances"]["yes"] for x in rows[s]
                     if x["aim"] == "title" and x["at"] == m["at"]]  # fmt: skip
            assert m["best"] == max(asked) and m["more"] == sum(p > m["chance"] for p in asked)
        c = told["covered"]
        done = [f for f in ends[s][0].fixtures if f.status == "settled"]
        asked = {x["target"]["game"] for x in rows[s] if x["aim"] == "winner"}
        assert c["regular"]["played"] + c["post"]["played"] == len(done)
        assert c["regular"]["asked"] + c["post"]["asked"] == len(asked)
        assert c["before_first"] + len(c["unlisted"]) == len(done) - len(asked)
        assert not asked & {f["game"] for f in c["unlisted"]}
        # One that was over before the first of the moments is not one that nobody had listed.
        later = [m for m in made[s] if m["issued"]["at"] > made[s][4]["issued"]["at"]]
        c, first = reach.covered(later, ends[s]), instant(later[0]["issued"]["at"])
        assert c["before_first"] == sum(f.starts <= first for f in done) > len(c["unlisted"])


def test_what_hangs_on_the_end_is_not_counted_before_it(two, made):
    """Games are. A season that is on has only the teams that were settled early."""
    place = replace(two["2027"], end=two["2027"].start + timedelta(days=24))
    records = [m for m in made["2027"] if instant(m["issued"]["at"]) < place.end]
    end = r.end_of(place)
    rows = list(reach.lines(records, place, end))
    told = reach.season(rows, records, place, end)["aims"]
    assert told["winner"]["groups"] and told["winner"]["left"]["open"]
    assert told["wins"]["groups"] == told["seed"]["groups"] == [] and told["wins"]["left"]["open"]
    for aim in ("playoffs", "title"):
        assert told[aim]["groups"] == [] and told[aim]["early"] == sum(
            x["aim"] == aim and x["status"] == "scored" for x in rows)  # fmt: skip


def test_a_forecast_that_was_refused_is_listed_and_not_scored(two, made, ends):
    m = json.loads(json.dumps(made["2027"][0]))
    for kind in ("game", "later", "record", "place", "round"):
        for q in m["issued"]["told"][kind]:
            q["chances"].pop(y.FORECAST)
    rows = list(reach.lines([m], two["2027"], ends["2027"]))
    assert rows and {x["status"] for x in rows} == {"refused"}
    told = reach.season(rows, [m], two["2027"], ends["2027"])
    assert all(x["groups"] == [] and x["left"]["refused"] for x in told["aims"].values())


# All of it.


@pytest.fixture(scope="module")
def looked(two, made, tmp_path_factory):
    """Both seasons, kept as a run keeps them and looked at together."""
    folder = tmp_path_factory.mktemp("looked")
    for s, records in made.items():
        into = folder / "kept" / f"{'c' * 12}-{DRAWS}-42" / f"basketball-four-{s}-{(s * 16)[:12]}"
        into.mkdir(parents=True)
        for m in records:
            r.write(into / f"{m['issued']['at'][:10]}.json.gz", m)
    ask = dict(draws=DRAWS, seed=42, code="c" * 12)

    def look(seasons, into, **how):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(y, "opened", lambda recipe, own: two[recipe[1]])
            patch.setattr(r, "inputs", lambda recipe: recipe[1] * 16)
            return reach.look(
                [("x", s) for s in seasons], folder / "kept", folder / into, **ask | how
            )

    body = look(["2026", "2027"], "into")
    return SimpleNamespace(folder=folder, body=body, look=look)


def test_each_season_has_a_folder_of_its_own_and_stands_before_all_of_them(looked, rows):
    into = looked.folder / "into"
    assert sorted(p.name for p in into.iterdir() if p.is_dir()) == [
        "basketball-four-2026", "basketball-four-2027"]  # fmt: skip
    for s in rows:
        text = gzip.decompress((into / f"basketball-four-{s}" / "rows.jsonl.gz").read_bytes())
        assert text.decode() == "".join(canonical(x) + "\n" for x in rows[s])
        told = json.loads((into / f"basketball-four-{s}" / "season.json").read_text())
        assert told == json.loads(json.dumps(
            next(x for x in looked.body["seasons"] if x["season"] == s)))  # fmt: skip
        assert told["moments"] == told["of"] == 10 and told["missing"] == []
    every = [x for s in rows for x in rows[s]]
    for aim in reach.AIMS:
        for g in looked.body["all"][aim]["groups"]:
            own = [x for s in looked.body["seasons"] for x in s["aims"][aim]["groups"]
                   if x["group"] == g["group"]]  # fmt: skip
            assert g["rows"] == sum(x["rows"] for x in own) and g["seasons"] == len(own)
            assert isclose(g["score"], sum(x["score"] * x["rows"] for x in own) / g["rows"])
            assert g["nearer"] == [sum(x["score"] < x["plain"] for x in own), len(own)]
        furthest = looked.body["worst"][aim]
        assert all(reach.missed(x) for x in furthest) and len(furthest) <= reach.WORST
        scores = [x["said"]["score"] for x in furthest]
        assert scores == sorted(scores, reverse=True)
        misses = [x["said"]["score"] for x in every
                  if x["aim"] == aim and x["status"] == "scored" and reach.missed(x)]  # fmt: skip
        assert not misses or scores[0] == max(misses)
    page = (into / "report.md").read_text()
    assert page.index("| 2026 |") < page.index("| 2027 |") < page.index("| all |")
    short = page[page.index("## In short") : page.index("## Who wins a game")]
    assert "| 2026 | 2027 | All | Forecasts |" in short
    assert "2 seasons, 20 moments, 100 seasons drawn at each, seed 42" in page
    assert all(f"## {how.title}" in page for how in reach.AIMS.values())


def test_one_season_alone_or_in_another_order_comes_to_the_same(looked):
    """And nothing of one is in another."""
    body, back = looked.body, looked.look(["2027", "2026"], "back")
    assert back["seasons"] == body["seasons"][::-1]
    assert [x["rows"] for x in back["all"]["wins"]["groups"]] == [
        x["rows"] for x in body["all"]["wins"]["groups"]]  # fmt: skip
    for s in ("2026", "2027"):
        (one,) = looked.look([s], s)["seasons"]
        assert one in body["seasons"]
        name = f"basketball-four-{s}/rows.jsonl.gz"
        assert len({(looked.folder / x / name).read_bytes() for x in (s, "into", "back")}) == 1


def test_a_season_with_moments_missing_is_refused_or_says_so(looked):
    (where,) = (looked.folder / "kept").glob("*/basketball-four-2026-*")
    path = sorted(where.glob("*.json.gz"))[3]
    whole = path.read_bytes()
    path.unlink()
    with pytest.raises(ValueError, match="1 of 10 moments are missing"):
        looked.look(["2026"], "partly")
    body = looked.look(["2026"], "partly", partly=True)
    assert len(body["seasons"][0]["missing"]) == 1 and "| 9 of 10 |" in reach.words(body)
    path.write_bytes(whole)
    with pytest.raises(ValueError, match="no run of .* By other code there is cccccccccccc"):
        looked.look(["2026"], "partly", code=None)
    with pytest.raises(ValueError, match="Make it with replays first"):
        looked.look(["2026"], "partly", draws=7)


def test_the_furthest_off_are_of_different_teams_and_games():
    """A team that won far more than was said was missed at each of thirty moments."""
    far = [amount(1, 2, 9, id=f"{n}", at=f"{n}", score=n, target={"team": t}, season=s, aim="wins")
           for n, t, s in ((9, "x", "1"), (8, "x", "1"), (7, "y", "1"), (6, "x", "2"), (5, "y", "1"))]  # fmt: skip
    near = amount(1, 9, 9, id="0", score=20, target={"team": "z"}, aim="wins")
    assert [x["id"] for x in reach.worst([*far, near])["wins"]] == ["9", "7", "6"]
    assert [x["id"] for x in reach.worst([*far, near], 2)["wins"]] == ["9", "7"]


# Days to try.


def test_a_miss_goes_with_one_that_was_none_of_the_same_distance(two):
    """Or the distance would tell which is which."""
    place, places_ = two["2026"], two["2026"].records.competition.ids
    assert len(places_) == 4
    row = lambda n, left, p: chance(p, "yes", id=f"{n}", aim="title", left=left, at=f"{n}",  # noqa: E731
                                    target={"team": places_[n % 4], "what": "champion"},
                                    sport="s", competition="c", mode="m", simulation="i")  # fmt: skip
    # Many that were none at another distance, and one at the same.
    found = [row(0, 70, 0.05), *(row(n, 5, 0.9) for n in range(4, 40)), row(1, 70, 0.9)]
    tried, answers = reach.cases(found, place)
    assert {(a["id"], a["miss"]) for a in answers} == {("0", True), ("1", False)}
    assert len(tried) == 2 and reach.cases(found[:-1], place) == ([], [])


def test_the_order_of_the_days_to_try_does_not_tell_which_were_missed(two):
    """It is the same whichever of the two was the miss."""
    place, ids = two["2026"], two["2026"].records.competition.ids
    row = lambda n, t, p: chance(p, "yes", id=f"{n}", aim="title", left=5, at=f"{n}",  # noqa: E731
                                 target={"team": ids[t], "what": "champion"}, sport="s",
                                 competition="c", mode="m", simulation="i")  # fmt: skip
    first = []
    for n in range(0, 24, 2):
        one, two_ = (reach.cases([row(n, 0, p), row(n + 1, 1, 0.95 - p)], place)[1]
                     for p in (0.05, 0.9))  # fmt: skip
        assert [a["id"] for a in one] == [a["id"] for a in two_] and len(one) == 2
        assert [a["miss"] for a in one] == [not a["miss"] for a in two_]
        first.append(one[0]["miss"])
    assert len(set(first)) == 2


def test_a_day_to_try_says_nothing_of_what_came(looked, rows):
    into = looked.folder / "into"
    tried = json.loads((into / "cases.json").read_text())["cases"]
    answers = json.loads((into / "answers.json").read_text())["cases"]
    assert tried and len(tried) == len(answers) == looked.body["cases"]
    keys = {"sport", "competition", "season", "mode", "at", "team", "what", "made"}
    for n, (c, a) in enumerate(zip(tried, answers, strict=True), 1):
        assert a["n"] == n and {k: a[k] for k in c} == c
        assert set(c) == keys | ({"game", "against", "starts"} if a["aim"] == "winner" else set())
        (x,) = [x for x in rows[c["season"]] if (x["at"], x["id"]) == (a["at"], a["id"])]
        assert a["miss"] == reach.missed(x) and a["came"] == x["came"]
        assert a["simulation"] == x["simulation"]
        # How it was made is told with it, and that is nothing of what came.
        assert c["made"] == {**{k: x[k] for k in ("code", "inputs", "draws", "seed", "simulation")},
                             "scored": "direct" if a["aim"] == "winner" else "sampled"}  # fmt: skip
        assert c["team"] == x["target"].get("team", x["target"].get("home"))
    # As many that were misses as were none, at the same distances, and nobody twice.
    for s in rows:
        for aim in reach.AIMS:
            mine = [a for a in answers if (a["season"], a["aim"]) == (s, aim)]
            assert sum(a["miss"] for a in mine) * 2 == len(mine) <= 2 * reach.TRIES
            assert len({a.get("game") or a["team"] for a in mine}) == len(mine)
            known = [x for x in rows[s] if x["aim"] == aim and x["status"] == "scored"]
            by = {(x["at"], x["id"]): reach.group(x) for x in known}
            assert Counter(by[a["at"], a["id"]] for a in mine if a["miss"]) == Counter(
                by[a["at"], a["id"]] for a in mine if not a["miss"])  # fmt: skip


@pytest.fixture(scope="module")
def certain(two, made, ends):
    """The same season by somebody who was sure of every game, so that there are misses of those."""
    told = json.loads(json.dumps(made["2027"]))
    for m in told:
        for kind in ("game", "later"):
            for q in m["issued"]["told"][kind]:
                q["chances"][y.FORECAST] = {"home": 0.95, "away": 0.05}
    rows = list(reach.lines(told, two["2027"], ends["2027"]))
    return rows, *reach.cases(rows, two["2027"])


def test_a_game_that_was_missed_is_asked_beside_a_question_of_the_side_at_home(certain, two):
    rows, tried, answers = certain
    games = [(c, a) for c, a in zip(tried, answers, strict=True) if a["aim"] == "winner"]
    assert [a["miss"] for _, a in games].count(True) == reach.TRIES == len(games) / 2
    app = Traveller([two["2027"]], warm=False, cases=tried)
    for c, a in games:
        (told,) = [
            x for x in seen(app)["cases"] if x.get("game") == c["game"] and x["at"] == c["at"]
        ]
        day = instant(c["starts"]).astimezone(app.clock.zone)
        assert (
            told["words"] == f"beats {c['against'].replace('-', ' ').title()} on {day:%B} {day.day}"
        )
        app.act({"do": "begin", "at": c["at"]})
        pick = {"do": "choose", "team": c["team"], "what": c["what"], "remembers": "no"}
        refused("no game of theirs", app.act, pick | {"game": "game-99-9"})
        app.act(pick | {"game": c["game"]})
        (_, one) = seen(app)["challenge"]["rows"]
        assert one["ask"] | {"id": 0, "at": 0} == {"rule": "game", "kind": "games", "team": c["team"],
                                                   "games": [c["game"]], "least": 1, "id": 0, "at": 0}  # fmt: skip
        app.act({"do": "estimate", "chance": 0.5, "change": "x",
                 "also": [{"ask": one["id"], "chance": 0.4, "basis": ["form"]}]})  # fmt: skip
        end = app.act({"do": "advance", "to": stamp(two["2027"].end)})["data"]["challenge"]["rows"]
        assert end[1]["stands"] == ("yes" if a["came"] == "home" else "no")
        assert end[1]["score"]["low"] == pytest.approx((0.4 - (a["came"] == "home")) ** 2)
        app.act({"do": "leave"})


def test_a_day_to_try_is_begun_answered_and_then_shown_what_came(looked, two):
    tried = json.loads((looked.folder / "into" / "cases.json").read_text())["cases"]
    app = Traveller(two.values(), warm=False, cases=tried)
    told = seen(app)["cases"]
    assert [c["n"] for c in told] == list(range(1, len(tried) + 1))
    answers = json.loads((looked.folder / "into" / "answers.json").read_text())["cases"]
    secret = next(a for a in answers if a["miss"] and "game" not in a)
    assert not {"miss", "came", "said", "aim", "simulation"} & set(json.dumps(told).split('"'))
    c = told[secret["n"] - 1]
    app.act({"do": "begin", **{k: c[k] for k in ("at", "sport", "competition", "season", "mode")}})
    assert app.round.season[2] == c["season"] and seen(app)["cases"] == []
    app.act({"do": "choose", "team": c["team"], "what": c["what"], "remembers": "no"})
    refused("once you have given a chance", app.answer, "reveal", app.select())
    app.act({"do": "estimate", "chance": 0.5, "change": "x"})
    # What is shown then is the very simulation that was counted.
    (stop,) = app.answer("reveal", app.select({"draws": DRAWS, "seed": 42}))["data"]["stops"]
    assert stop["simulation"] == secret["simulation"]
    end = app.act({"do": "advance", "to": stamp(two[c["season"]].end)})["data"]
    (main,) = end["challenge"]["rows"]
    assert main["stands"] in ("yes", "no") and main["score"]
    # Where its season is not here it is not offered.
    alone = Traveller([two["2026"]], warm=False, cases=tried)
    assert {c["season"] for c in seen(alone)["cases"]} == {"2026"}
    for wrong, why in (({"what": "nothing"}, "is not asked"), ({"at": "2020-01-01"}, "no day of")):
        with pytest.raises(ValueError, match=why):
            Traveller(two.values(), warm=False, cases=[tried[0] | wrong])


def test_a_miss_of_what_is_not_counted_yet_is_not_on_the_page():
    """The teams settled early are those that fell out or stood fast, so they are not told of."""
    told = {"title": "A season", "games": 82, "aims": {a: {"early": 0} for a in reach.AIMS}}
    far = [chance(0.05, "yes", id=aim, aim=aim, left=5, season="1", at="2027-03-01T17:00:00.000000Z",
                  simulation="i", target={"team": "x", "what": aim}) for aim in ("playoffs", "title")]  # fmt: skip
    count = lambda: reach.misses(far, told, {("1", "x"): "X"}, "UTC").count("\n| 1 |")  # noqa: E731
    assert count() == 2
    told["aims"]["title"]["early"] = 1
    assert count() == 1
    told["aims"]["playoffs"]["early"] = 1
    assert count() == 0


def test_every_miss_is_on_the_page_of_its_season(looked, rows):
    for s in rows:
        page = (looked.folder / "into" / f"basketball-four-{s}" / "misses.md").read_text()
        mine = [x for x in rows[s] if x["status"] == "scored" and reach.missed(x)]
        assert mine and page.count(f"\n| {s} |") == len(mine)
        (told,) = [x for x in looked.body["seasons"] if x["season"] == s]
        assert sum(told["missed"].values()) == len(mine)
        for g in told["aims"]["wins"]["groups"]:  # The report's numbers, followed to their rows.
            if n := g["below"] + g["above"]:
                assert (
                    f"games a team wins, {reach.called((g['group'][0], g['group'][1] or inf), told['games'])}"
                    in page
                )
                assert n == sum(
                    x["aim"] == "wins" and list(reach.group(x)) == g["group"] for x in mine
                )


def test_one_game_however_far_off_can_go_with_a_round(four):
    """It is there from the first day, beside what is asked each week, and as long as it is open."""
    at = four.start + timedelta(days=4)
    season = clocked(four, Clock(at)).read(at).season
    far = [f for f in season.regular if "corran" in f.sides and f.remaining][-1]
    other_ = next(f for f in season.regular if "corran" not in f.sides and f.remaining)
    over = next(f for f in season.regular if "corran" in f.sides and not f.remaining)
    app = Traveller([four], warm=False)
    app.act({"do": "begin", "at": stamp(at)})
    pick = {"do": "choose", "team": "corran", "what": "champion", "remembers": "no"}
    for wrong in (other_.id, over.id, "x", ""):
        refused("no game of theirs", app.act, pick | {"game": wrong})
    # One that has begun is not one to ask about, though it is not over.
    app.act({"do": "leave"})
    on = min(f.starts for f in season.regular) + timedelta(hours=1)
    begun = clocked(four, Clock(on)).read(on).season.remaining[0]
    assert begun.starts < on and begun.status == "in_progress"
    app.act({"do": "begin", "at": stamp(on)})
    refused("no game of theirs", app.act, pick | {"team": begun.home, "game": begun.id})
    app.act({"do": "leave"})
    app.act({"do": "begin", "at": stamp(at)})
    app.act(pick | {"game": far.id, "week": True})
    asked = app.round.asks
    assert [a["rule"] for a in asked][:2] == ["game", "own"] and asked[0]["games"] == [far.id]
    answer = lambda c: app.act({"do": "estimate", "chance": c, "change": "x", "also": [  # noqa: E731
        {"ask": a["id"], "chance": c, "basis": ["form"]} for a in app.round.owed()]})  # fmt: skip
    answer(0.5)
    app.act({"do": "advance", "by": "week"})
    assert [a["rule"] for a in app.round.asks].count("own") == 2  # The weekly ones go on.
    app.act({"do": "skip"}) if app.round.locked else None
    future = app.world(app.select({"draws": 200})).future
    told = app.answer("reveal", app.select({"draws": 200}))["data"]
    held = json.dumps(told)
    assert asked[0]["id"] in held and future is not None
    # Another go has it again. A round of nothing but a game does too.
    app.act({"do": "reset"})
    assert app.round.asks[0]["games"] == [far.id]
    app.act({"do": "leave"})
    app.act({"do": "begin", "at": stamp(at)})
    app.act(pick | {"game": far.id})
    assert [a["rule"] for a in app.round.asks] == ["game"] and not app.round.week
    answer(0.5)
    app.act({"do": "advance", "by": "week"})
    assert [a["rule"] for a in app.round.asks] == ["game"]
    app.act({"do": "reset"})
    assert [a["rule"] for a in app.round.asks] == ["game"]


# Questions with a number in them.


def test_a_number_is_one_that_the_table_of_that_day_gives(four):
    at = four.start + timedelta(days=12)
    season = Timed(four.open(), Clock(at), four.unset).read(at).season
    told, rules = lines(season), season.competition
    assert set(told) == set(rules.ids)
    for t, asked in told.items():
        row = season.table()[t]
        for q in asked:
            kind, n = q["what"].split()
            if kind == "wins":
                assert int(n) == int(row.won / (row.won + row.lost) * rules.games + 0.5)
            assert question(rules, q["what"])["words"] == q["words"]
            assert settle.came_about(season, t, q["what"]) == "open"
    assert question(rules, "wins 1")["words"] == "wins 1 game or more"
    said = [question(rules, f"place {n}")["words"] for n in (1, 2, 3, 4, 11, 22)]
    assert said == [f"finishes {x} or better" for x in ("1st", "2nd", "3rd", "4th", "11th", "22nd")]
    for what in ("wins 0", "wins", "wins 1000", "wins 4 ", "place -1", "seed 3", "losses 3"):
        assert question(rules, what) is None


def test_whether_it_came_about_goes_by_the_results_alone(four):
    end = four.read(four.end).season
    for t in end.competition.ids:
        won = end.table()[t].won
        assert settle.came_about(end, t, f"wins {won}") == "yes"
        assert settle.came_about(end, t, f"wins {won + 1}") == "no"
        at = settle.places(end, t)[0]
        assert settle.came_about(end, t, f"place {at}") == "yes"
        assert at == 1 or settle.came_about(end, t, f"place {at - 1}") == "no"
    half = four.start + timedelta(days=12)
    season = Timed(four.open(), Clock(half), four.unset).read(half).season
    for t in end.competition.ids:
        won, left = season.table()[t].won, sum(t in f.sides for f in season.remaining)
        stands = [
            settle.came_about(season, t, f"wins {n}")
            for n in (won or 1, won + left, won + left + 1)
        ]
        assert stands == ["yes" if won else "open", "open", "no"]
        # A game that is owed and that nobody lists can still be won.
        short = SimpleNamespace(competition=season.competition, table=season.table, remaining=[],
                                audit=lambda t=t: SimpleNamespace(short={t: 1}))  # fmt: skip
        assert settle._line(short, t, "wins", won + 1) == "open"
        assert settle._line(short, t, "wins", won + 2) == "no"


def test_the_forecast_of_a_number_is_the_share_of_its_seasons(four):
    at = stamp(four.start + timedelta(days=12))
    app = Traveller([four], warm=False)
    app.act({"do": "begin", "at": at})
    asked = seen(app)["lines"]
    team = next(t for t, held in asked.items() if len(held) == 2)
    for q in asked[team]:
        app.act({"do": "choose", "team": team, "what": q["what"], "remembers": "no", "week": True})
        told = seen(app)
        assert any(x["what"] == q["what"] and x["words"] == q["words"] for x in told["questions"])
        rival = next((a for a in app.round.asks if a["rule"] == "rival"), None)
        assert rival is None or rival["what"] == q["what"]
        app.act({"do": "skip"})
        (stop,) = app.answer("reveal", app.select({"draws": 200}))["data"]["stops"]
        future = app.world(app.select({"draws": 200})).future
        kind, n = q["what"].split()
        held = future.distribution(getattr(future.team(team), "wins" if kind == "wins" else "seed"))
        share = sum(p for v, p in zip(held.values, held.probabilities, strict=True)
                    if (v >= int(n) if kind == "wins" else v <= int(n)))  # fmt: skip
        assert isclose(stop["value"], share)
        # Also in a season in which something went another way.
        game = app.at(app.clock.now).settled[-1]
        other_ = app.answer("otherwise", app.select({"draws": 200, "scenario": {"force": {
            game.id: {"winner": game.away if game.result.winner == 1 else game.home, "rewrite": True}}}}),
            team=team, what=q["what"])["data"]  # fmt: skip
        assert isclose(other_["stops"][-1]["was"], share) and other_["what"] == q["what"]
        app.act({"do": "leave"})
        app.act({"do": "begin", "at": at})


# The same forecasts, however they are made.


def test_a_season_is_the_same_alone_and_in_any_order_and_each_stays_in_the_report(tmp_path):
    ask = dict(draws=50, seed=7, workers=2, most=2)
    both = r.run([LEAGUE, TABLE], tmp_path / "both", **ask)
    back = r.run([TABLE, LEAGUE], tmp_path / "back", **ask)
    alone = r.run([LEAGUE], tmp_path / "alone", **ask)
    r.run([TABLE], tmp_path / "alone", **ask)
    assert both["seasons"] == back["seasons"][::-1] and alone["seasons"] == both["seasons"][:1]
    files = [{p.name + p.parent.name: p.read_bytes() for p in (tmp_path / x).rglob("*.json.gz")}
             for x in ("both", "back", "alone")]  # fmt: skip
    assert files[0] == files[1] == files[2] and len(files[0]) == 4
    # The second run did not write over what the first had found.
    (path,) = (tmp_path / "alone").glob("*/report.json")
    assert {s["kept"]: s for s in json.loads(path.read_text())["seasons"]} == {
        s["kept"]: json.loads(json.dumps(s)) for s in both["seasons"]}  # fmt: skip
    assert [s["season"] for s in both["seasons"]] == ["2027", "2027"]
    assert all(
        s["kept"].startswith(f"{s['sport']}-{s['competition']}-2027-") for s in both["seasons"]
    )
    one = r.read(next((tmp_path / "both").rglob("basketball*/*.json.gz")))
    assert one["code"] == both["code"] and one["edition"] == "2027"
    assert one["inputs"] == r.inputs(LEAGUE)


def test_another_end_leaves_every_forecast_before_it_as_it_was(four, tmp_path):
    """One late game is turned round. Whatever was said before it began is the same to the byte."""
    f = max(four.read(four.end).season.regular, key=lambda f: f.starts)

    def change(fact, value):
        if fact.event_id == f.id and fact.kind == "result":
            (a, x), (b, z) = value["score"].items()
            return {"score": {a: z, b: x}}
        return value

    ask = dict(back=timedelta(0), season="2027")
    was = other(four, tmp_path / "was.sqlite", **ask)
    now = other(four, tmp_path / "now.sqlite", **ask, change=change)
    assert r.end_of(was)[0].id != r.end_of(now)[0].id
    made = y.moments(was)
    assert made == y.moments(now)
    before = [(at, to) for at, to in made if to <= f.starts]
    after = [(at, to) for at, to in made if at > f.starts + timedelta(hours=12)]
    assert len(before) > 3 and after
    for at, to in before[::2]:
        (tmp_path / stamp(at)).mkdir()
        one, two = (r.moment(p, at, to, draws=50, seed=1, folder=tmp_path / stamp(at) / n)
                    for n, p in (("a", was), ("b", now)) if not (tmp_path / stamp(at) / n).mkdir())  # fmt: skip
        assert canonical(one) == canonical(two)
    one, two = (y.issue(p, *after[0], draws=50, seed=1) for p in (was, now))
    assert one["season"] != two["season"]


def test_games_further_ahead_are_asked_about_as_far_as_the_schedule_goes(four):
    """Each from every moment before it, and with nobody in it who was not known yet."""
    asked = []
    for at, to in y.moments(four)[:6]:
        played = y.play(four, at, draws=50, seed=1)
        first = y.issue(four, at, to, draws=50, seed=1, played=played)
        told = r.ahead(played.futures, played.season, first["asked"])["later"]
        soon = {q["game"] for q in first["asked"] if q["kind"] == "game"}
        left = [f for f in played.season.fixtures if f.remaining and f.starts > at]
        assert {q["game"] for q in told} == {f.id for f in left} - soon
        assert [q["game"] for q in told] == [
            f.id for f in sorted(left, key=lambda f: (f.starts, f.id)) if f.id not in soon]  # fmt: skip
        for q in told:
            assert set(q["chances"]) == {"forecast", "alike", "even"}
            assert all(isclose(sum(c.values()), 1) for c in q["chances"].values())
        asked.append(len(told))
    assert asked[0] > asked[-1]


def test_the_commands_take_several_seasons_and_one_kind_of_them(capsys, tmp_path, monkeypatch):
    found = []
    body = {"seasons": [], "sound": True}
    monkeypatch.setattr(r, "run", lambda asked, into, **how: found.append(asked) or body)
    monkeypatch.setattr(r, "words", lambda body: "")
    assert (
        command.main(["replays", "--nba", "2023", "2024", "2023", "--plays", "p", "--into", "x"])
        == 0
    )
    assert found == [[("nba", "2023", ".data/nba", ["p"]), ("nba", "2024", ".data/nba", ["p"])]]
    for wrong in ([], ["--nba", "2026", "--sport", "soccer"]):
        assert command.main(["reach", *wrong, "--from", "a", "--into", "b"]) == 2
    assert "one of them" in capsys.readouterr().err
    monkeypatch.undo()
    r.run([LEAGUE], tmp_path / "kept", draws=50, seed=7, workers=2)
    ask = ["--draws", "50", "--seed", "7", "--from", str(tmp_path / "kept"), "--into"]
    assert command.main(["reach", "--sport", "basketball", *ask, str(tmp_path / "a")]) == 0
    told = capsys.readouterr().out
    assert told.strip() == (tmp_path / "a" / "report.md").read_text().strip()
    assert command.main(["reach", "--nba", "1990", *ask, str(tmp_path / "b")]) != 0


# A real season, from files already here.


def test_the_nbas_schedule_is_short_until_december_and_so_are_its_rows():
    from test_engine_season_travel import DATA

    if not (DATA / "schedule-2026.parquet").exists():
        pytest.skip("the local archive is not here")
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as folder:
        place = places.archived(Path(folder) / "nba.sqlite", 2026, data=DATA, plays=[], who=False)
        seen_ = {}
        for at, _ in y.moments(place):
            season = clocked(place, Clock(at)).read(at).season
            short = season.audit().short
            left = {t: sum(t in f.sides for f in season.remaining) for t in season.competition.ids}
            seen_[stamp(at)[:10]] = sum(short.values())
            for t, row in season.table().items():
                assert row.won + row.lost + left[t] + short.get(t, 0) == 82
            # What each is on the way to is asked of all 82, also where 80 are listed.
            for t, asked in lines(season).items():
                for q in asked:
                    if q["what"].startswith("wins "):
                        row = season.table()[t]
                        assert q["what"] == f"wins {int(row.won / (row.won + row.lost) * 82 + 0.5)}"
                        assert q["note"].startswith("As many of 82 ")
        assert seen_["2025-12-14"] > 0 == seen_["2025-12-21"] == max(
            n for day, n in seen_.items() if day >= "2025-12-21")  # fmt: skip
        assert min(n for day, n in seen_.items() if day < "2025-12-14") > 0
