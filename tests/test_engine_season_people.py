"""What is on record of each participant, against a plain count of the same records."""

import json
from collections import defaultdict
from dataclasses import replace
from datetime import timedelta
from itertools import combinations
from pathlib import Path

import pytest

from statseye.engine.context import Report
from statseye.engine.future import Unsupported
from statseye.engine.season import people
from statseye.engine.season.__main__ import main
from statseye.engine.season.people import Book, gather, invented, save
from statseye.engine.season.snapshot import freeze

ROOT = Path(__file__).parents[1]
DATA, PLAYS = ROOT / ".data" / "nba", ROOT / ".data" / "realtime" / "plays"


@pytest.fixture(scope="module")
def book():
    return invented()


def again(book, *, season=None, **more):
    """The same records in another book, with something changed."""
    held = dict(
        lines=list(book.lines.values()),
        reports=[r for rs in book.reports.values() for r in rs],
        floors=list(book.floors.values()),
        names=book.names,
        regulation=book.regulation,
    )
    return Book(season or book.season, **{**held, **more})


def earlier(book, games):
    """The season frozen twelve hours after one of its games, with all that came later passed in."""
    f = sorted(book.fixtures.values(), key=lambda f: (f.starts, f.id))[games]
    season = freeze(
        book.season.competition,
        [x for x in _listings(book)],
        f.starts + timedelta(hours=12),
        origin={"synthetic": "earlier"},
    )
    return again(book, season=season)


def _listings(book):
    from statseye.engine.season.snapshot import Listing

    for f in book.season.fixtures:
        yield Listing(
            id=f.id, home=f.home, away=f.away, starts=f.starts, result=f.result,
            source="invented", basis="synthetic",
        )  # fmt: skip


def seconds_on(book, team, asked):
    """Time and score with a set of players on the floor, one second of the game at a time."""
    held = defaultdict(lambda: [0.0, 0, 0])
    for event, floor in book.floors.items():
        side = next((s for s, t in floor.teams.items() if t == team), None)
        for stint in floor.lineups.stints:
            if stint.side == side and set(asked) <= set(stint.players):
                held[event][0] += stint.end - stint.start
                held[event][1] += stint.scored
                held[event][2] += stint.conceded
    return held


def test_every_group_has_the_time_and_score_a_plain_count_gives(book):
    for team in ("corran", "alder-bay"):
        for size in (2, 3, 5):
            groups = book.combinations(team, size)
            assert [g.seconds for g in groups] == sorted((g.seconds for g in groups), reverse=True)
            possible = {
                c for e, _, s in book._stints(team) for c in combinations(sorted(s.players), size)
            }
            assert {g.players for g in groups} == possible
            for g in groups[:12] + groups[-3:]:
                held = seconds_on(book, team, g.players)
                total = [sum(v[i] for v in held.values()) for i in range(3)]
                assert (g.games, g.seconds, g.scored, g.conceded) == (len(held), *total)
                if total[0]:
                    margin = (total[1] - total[2]) / total[0] * book.regulation
                    assert g.margin.value == pytest.approx(margin)
                assert g.enough == (total[0] >= people.LEAST)


def test_the_time_of_the_fives_is_the_whole_of_every_game(book):
    for team in book.season.competition.ids:
        whole = sum(f.lineups.played for f in book.floors.values() if team in f.teams.values())
        assert sum(g.seconds for g in book.combinations(team, 5)) == pytest.approx(whole)
        pairs = sum(g.seconds for g in book.combinations(team, 2))
        assert pairs == pytest.approx(10 * whole)  # A five holds ten pairs.


def test_a_group_can_be_asked_to_hold_somebody(book):
    every = book.combinations("corran", 3)
    held = book.combinations("corran", 3, having=["corran-2"])
    assert held == tuple(g for g in every if "corran-2" in g.players) != every
    two = ["corran-2", "corran-5"]
    both = book.combinations("corran", 3, having=two)
    assert both == tuple(g for g in every if set(two) <= set(g.players)) and both
    assert not any(g.enough for g in book.combinations("corran", 2, least=1e9))


def test_lines_are_the_lineups_time(book):
    for event, floor in book.floors.items():
        for who, seconds in floor.lineups.seconds().items():
            assert book.lines[event, who].seconds == pytest.approx(seconds)
        for side, team in floor.teams.items():
            scored = sum(
                line.counts["pts"]
                for (e, _), line in book.lines.items()
                if e == event and line.team == team
            )
            result = book.fixtures[event].result
            assert scored == (result.home if side == "home" else result.away)


def test_a_rate_is_the_sum_over_the_sum_and_the_windows_are_the_last_games(book):
    for who in ("corran-1", "dunmere-4"):
        own = sorted(
            (book.fixtures[e].starts, line) for (e, w), line in book.lines.items() if w == who
        )
        told = book.profile(who, window=4)
        for count in book.counts():
            each = [(line.counts[count], line.seconds) for _, line in own]
            rate = sum(c for c, _ in each) / sum(s for _, s in each) * 2880
            assert told["rates"][count]["rate"]["value"] == pytest.approx(rate)
            assert told["rates"][count]["each"]["value"] == pytest.approx(
                sum(c for c, _ in each) / len(each)
            )
            recent = told["rates"][count]["recent"]
            last = each[-4:]
            assert recent[-1][0] == own[-1][1].event
            assert recent[-1][1] == pytest.approx(
                sum(c for c, _ in last) / sum(s for _, s in last) * 2880
            )
        assert told["games"] == len(own) and told["kind"] == "description"
        assert told["started"] == sum(line.started for _, line in own)


def test_workload_is_counted_by_hand(book):
    for who in ("corran-1", "brinmouth-2", "alder-bay-6"):
        own = sorted(
            (book.fixtures[e].starts, line) for (e, w), line in book.lines.items() if w == who
        )
        loads = book.workload(who, days=5)
        assert len(loads) == len(own)
        for i, ((starts, _), load) in enumerate(zip(own, loads, strict=True)):
            span = [line for at, line in own[: i + 1] if starts - at < timedelta(days=5)]
            assert (load.games, load.seconds) == (len(span), sum(x.seconds for x in span))
            rest = (starts - own[i - 1][0]).total_seconds() / 86400 if i else None
            assert load.rest == rest
    rows = [load.row for load in book.workload("corran-1")]
    assert rows == [1, 2, 3, 1, 2, 3, 4, 5, 6]  # Three games out between the third and fourth.
    with pytest.raises(ValueError, match="whole number"):
        book.workload("corran-1", days=0)


def test_only_what_was_said_before_a_game_counts_as_said(book):
    told = book.availability("corran-1")
    assert told["said"] == {
        "nothing said": {"played": 8}, "out": {"missed": 3}, "questionable": {"played": 1},
    }  # fmt: skip
    assert (told["games"], told["played"], told["missed"]) == (12, 9, 3)
    assert told["reasons"] == {"ankle": 3} and told["unsaid"] == 0
    late = next(a for a in book.history("brinmouth-2") if a.played is False)
    assert (late.said, late.later) == (None, "out")
    assert book.availability("brinmouth-2")["unsaid"] == 1
    assert book.availability("corran-3")["unsaid"] == 1


def test_one_who_moves_is_with_each_team_in_turn(book):
    held = book.history("dunmere-4")
    assert [a.team for a in held] == ["dunmere"] * 6 + ["alder-bay"] * 6
    for a in held:
        f = book.fixtures[a.event]
        own, other = (f.result.home, f.result.away) if a.home else (f.result.away, f.result.home)
        assert a.result == (own, other) and a.opponent == (f.away if a.home else f.home)
    assert {a.home for a in held} == {True, False}
    assert all(a.played for a in held)
    assert book.profile("dunmere-4")["teams"] == ["dunmere", "alder-bay"]
    assert "dunmere-4" in book.roster("alder-bay") and "dunmere-4" not in book.roster("dunmere")


def test_one_whom_nothing_names_again_is_not_counted_as_missing(book):
    told = book.availability("alder-bay-9")
    assert (told["missed"], told["unplaced"]) == (0, 6)
    assert book.with_without("alder-bay-9")["without"]["value"] is None
    # A later word on them makes the games between ones they missed.
    last = sorted(book.fixtures.values(), key=lambda f: f.starts)[-1]
    if "alder-bay" not in last.sides:
        last = [f for f in book.fixtures.values() if "alder-bay" in f.sides][-1]
    said = Report(
        participant="alder-bay-9", team="alder-bay", event=last.id, status="out",
        known_at=last.starts - timedelta(hours=1), source="invented", basis="synthetic",
    )  # fmt: skip
    more = again(book, reports=[said]).availability("alder-bay-9")
    assert (more["missed"], more["unplaced"], more["unsaid"]) == (6, 0, 5)


def test_with_and_without_and_on_and_off_are_plain_means(book):
    held = [a for a in book.history("corran-1")]
    margins = {p: [a.result[0] - a.result[1] for a in held if a.played is p] for p in (True, False)}
    told = book.with_without("corran-1")
    means = {p: sum(v) / len(v) for p, v in margins.items()}
    assert told["with"]["value"] == pytest.approx(means[True])
    assert told["without"]["value"] == pytest.approx(means[False])
    assert told["difference"]["value"] == pytest.approx(means[True] - means[False])
    on = seconds_on(book, "corran", ["corran-1"])
    whole = seconds_on(book, "corran", [])
    off = {e: [w - o for w, o in zip(whole[e], on[e], strict=True)] for e in on}
    told = book.on_off("corran-1")
    rates = {}
    for way, games in (("on", on), ("off", off)):
        s, f, a = (sum(g[i] for g in games.values()) for i in range(3))
        rates[way] = (f - a) / s * 2880
        assert told[way]["value"] == pytest.approx(rates[way])
    assert told["difference"]["value"] == pytest.approx(rates["on"] - rates["off"])
    assert told["games"] == 9  # The three they missed are in neither.


def test_a_comparison_is_one_rate_less_the_other_and_turns_round(book):
    one, two = "corran-1", "corran-2"
    rate = lambda w: book.profile(w)["rates"]["pts"]["rate"]["value"]  # noqa: E731
    there, back = book.compare(one, two, "pts"), book.compare(two, one, "pts")
    assert there.value == pytest.approx(rate(one) - rate(two)) == pytest.approx(-back.value)
    assert there.low == pytest.approx(-back.high)
    with pytest.raises(ValueError, match="two participants"):
        book.compare(one, one, "pts")
    with pytest.raises(ValueError, match="not counted here"):
        book.compare(one, two, "steals")
    with pytest.raises(KeyError, match="nobody"):
        book.compare(one, "nobody", "pts")


def test_nothing_known_after_the_cutoff_is_read(book):
    """Reading early and being handed everything is the same as being handed only what had come."""
    then = earlier(book, 9)
    cutoff = then.season.cutoff
    only = again(
        book, season=then.season,
        lines=[x for x in book.lines.values() if x.known_at <= cutoff],
        reports=[r for rs in book.reports.values() for r in rs if r.known_at <= cutoff],
        floors=[f for f in book.floors.values() if f.known_at <= cutoff],
    )  # fmt: skip
    assert then.left_out["line late"] and then.left_out["lineup late"]
    told, plain = gather(then), gather(only)
    assert told["book"].pop("left_out") and not plain["book"].pop("left_out")
    assert told.pop("id") != plain.pop("id") and told == plain
    assert max(a.starts for w in then.participants for a in then.history(w)) <= cutoff
    assert then.team("dunmere-4") == "dunmere"  # The move had not happened.


def test_the_last_word_on_a_game_to_come(book):
    then = earlier(book, 5)
    coming = [
        f for f in then.season.fixtures if "corran" in f.sides and f.starts > then.season.cutoff
    ]
    known = then.season.cutoff - timedelta(hours=1)
    said = [
        Report(participant="corran-2", team="corran", event=coming[0].id, status=status,
               known_at=known - timedelta(hours=h), source="invented", basis="synthetic")
        for h, status in ((5, "out"), (0, "probable"))
    ]  # fmt: skip
    told = again(then, reports=said).availability("corran-2")["next"]
    assert [(r["event"], r["status"]) for r in told] == [(coming[0].id, "probable")]
    assert book.availability("corran-1")["next"] == []  # What was said of games since played.


def test_a_game_without_lines_is_unknown_and_not_missed(book):
    gone = next(e for e, _ in book.lines if "corran" in book.fixtures[e].sides)
    other = again(book, lines=[x for (e, _), x in book.lines.items() if e != gone])
    held = {a.event: a for a in other.history("corran-2")}
    assert held[gone].played is None and held[gone].seconds is None
    assert other.availability("corran-2")["unknown"] == 1
    rows = [load.row for load in other.workload("corran-2")]
    assert rows[0] == 1 and len(rows) == 11


def test_lineups_that_disagree_with_themselves_are_left_out_and_named(book):
    event, floor = next(iter(book.floors.items()))
    from statseye.engine.lineups import Fault

    bad = replace(floor.lineups, faults=(Fault(0.0, 1, "home", "somebody came on twice"),))
    floors = [replace(floor, lineups=bad), *list(book.floors.values())[1:]]
    other = again(book, floors=floors)
    assert other.unsound == {event: "somebody came on twice"} and event not in other.floors
    half = replace(floor.lineups, finished=False)
    other = again(book, floors=[replace(floor, lineups=half)])
    assert other.unsound == {event: "the game is not over"}


def test_records_that_cannot_be_right_are_refused(book):
    line = next(iter(book.lines.values()))
    with pytest.raises(ValueError, match="two lines"):
        again(book, lines=[line, line])
    with pytest.raises(ValueError, match="does not play"):
        again(book, lines=[replace(line, team="nobody")])
    floor = next(iter(book.floors.values()))
    with pytest.raises(ValueError, match="two lineups"):
        again(book, floors=[floor, floor])
    with pytest.raises(ValueError, match="not a game of"):
        again(book, floors=[replace(floor, teams={"home": "corran", "away": "nobody"})])
    report = next(iter(book.reports.values()))[0]
    away = next(
        t for t in book.season.competition.ids if t not in book.fixtures[report.event].sides
    )
    other = again(book, reports=[replace(report, team=away)])
    assert other.left_out == {"report of neither side": 1} and not other.reports
    bare = again(book, regulation=None)
    for ask in (
        lambda: bare.combinations("corran", 2),
        lambda: bare.on_off("corran-1"),
        bare.counts,
    ):
        with pytest.raises(Unsupported):
            ask()


def test_the_document_is_the_book_and_the_page_holds_it(book, tmp_path):
    body = gather(book, teams=["Corran", "dunmere"], focus="dunmere")
    assert list(body["squads"]) == ["corran", "dunmere"] and body["focus"] == "dunmere"
    assert body == gather(invented(), teams=["corran", "dunmere"], focus="dunmere")
    assert body["id"] != gather(book, teams=["corran", "dunmere"], focus="corran")["id"]
    one = body["people"]["corran-1"]
    assert one["availability"] == book.availability("corran-1")
    assert one["on_off"]["on"]["value"] == pytest.approx(
        book.on_off("corran-1")["on"]["value"], abs=1.1e-6
    )
    group = body["squads"]["corran"]["groups"]["5"]["shown"][0]
    assert group["players"] == list(book.combinations("corran", 5)[0].players)
    assert "not ratings or forecasts" in body["caution"]
    made = save(body, tmp_path)
    assert json.loads(made["people.json"].read_text()) == body
    page = made["people.html"].read_text()
    assert body["id"] in page and "__" not in page.split("<script type")[0]
    with pytest.raises(ValueError, match="opens on one"):
        gather(book, teams=["corran"], focus="dunmere")


def test_the_command_writes_the_invented_page(tmp_path, capsys):
    assert main(["people", "--team", "corran", "--out", str(tmp_path)]) == 0
    body = json.loads((tmp_path / "people.json").read_text())
    assert list(body["squads"]) == ["corran"] and body["id"] in capsys.readouterr().out
    assert main(["people", "--as-of", "2026-01-01T00:00:00Z", "--out", str(tmp_path)]) == 2
    assert "--nba" in capsys.readouterr().err


@pytest.mark.skipif(
    not (DATA / "player_game_logs-2026.parquet").is_file() or not PLAYS.is_dir(),
    reason="needs the local NBA archive and its saved play lists",
)
def test_real_lineups_agree_with_the_archives_minutes():
    book = people.basketball(DATA, 2026, plays=PLAYS, as_of="2026-04-13T17:00:00Z")
    assert len(book.floors) > 100
    near = far = 0
    for event, floor in book.floors.items():
        for who, seconds in floor.lineups.seconds().items():
            line = book.lines.get((event, who))
            assert line is not None and who in book.names
            near += abs(line.seconds - seconds) <= 60
            far += abs(line.seconds - seconds) > 60
    assert far <= near / 1000
