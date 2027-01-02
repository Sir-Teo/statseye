"""The track record: what is locked before a game, what counts, and how it is scored."""

import json
from datetime import date

import pytest

from statseye.skill import Forecast
from tools import board, leagues, track

NOW = "2027-01-02T04:00:00Z"


def game(id, day, home, away, one="", two="", start=None, stages=()):
    start = f"{day}T15:00:00Z" if start is None else start
    return leagues.Game(id, start, day, 2026, home, away, one, two, 0, stages)


def games():
    sides, out = ["Ash", "Beech", "Cedar", "Elm"], []
    for n in range(36):
        a, b = sides[n % 4], sides[(n % 4 + 1 + n % 3) % 4]
        out.append(game(f"p{n}", f"2026-11-{n % 28 + 1:02}", a, b, (n * 7) % 4, (n * 5) % 3))
    return out + [game("n1", "2027-01-02", "Ash", "Elm", start="2027-01-02T03:59:00Z"),
                  game("n2", "2027-01-02", "Beech", "Cedar"), game("n3", "2027-01-09", "Cedar", "Ash"),
                  game("n4", "2027-04-01", "Elm", "Beech")]  # fmt: skip


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    folder = tmp_path_factory.mktemp("leagues")
    leagues.save(folder, {"bl1": (games(), 0)}, date(2027, 1, 2))
    return folder


def after(real, folder, *ends):
    """The folder of leagues when some games have ended."""
    folder.mkdir()
    held = json.loads((real / "games.json").read_text("utf-8"))
    by = {g[0]: g for g in held["bl1"]}
    for id, changes in ends:
        for at, what in changes.items():
            by[id][leagues.Game._fields.index(at)] = what
    (folder / "games.json").write_text(json.dumps(held), "utf-8")
    return folder


def test_the_first_page_has_the_last_results_well_told_or_not():
    row = dict(league="bl1", start="", home="Ash", away="Elm", chances=[0.5, 0.3, 0.2], score=[0, 1])
    rows = [row | {"date": f"2027-01-{n:02}"} for n in range(1, 20)]
    told = board.played({"scored": rows, "all": dict(games=19, right=0, expected=9.5, brier=[1, 1])})
    assert (told["games"], told["right"], told["expected"]) == (19, 0, 9.5)
    assert [r[1] for r in told["latest"]] == [f"2027-01-{n:02}" for n in range(19, 7, -1)]
    assert told["latest"][0] == ["bl1", "2027-01-19", "Ash", "Elm", 0.5, 0.3, 0.2, 0, 1]
    assert board.played({"scored": [], "all": {"games": 0}}) is None


def test_a_club_that_the_older_source_spells_in_two_ways_is_one():
    def g(year, home, away):
        return leagues.Game("", "", f"{year}-09-01", year, home, away, 1, 0, 0)

    older = [g(2023, "AZ", "Vitesse"), g(2023, "Ajax", "NEC"), g(2024, "AZ Alkmaar", "SBV Vitesse"), g(2024, "Ajax", "NEC Nijmegen")]
    told = leagues.joined(older, [g(2026, "AZ Alkmaar", "AFC Ajax"), g(2026, "NEC Nijmegen", "PSV")])
    assert [x.season for x in told] == [2023, 2023, 2024, 2024, 2026, 2026]
    assert {n for x in told for n in (x.home, x.away)} == {"AZ Alkmaar", "SBV Vitesse", "AFC Ajax", "NEC Nijmegen", "PSV"}


def test_what_hangs_on_a_game_is_told_by_the_seasons_in_which_it_ends_so(tmp_path):
    real, sides = tmp_path, ["Ash", "Beech", "Cedar", "Elm"]
    pairs = [(a, b) for a in sides for b in sides if a != b]
    past = [game(f"p{n}", f"2026-{9 + n // 12:02}-{n % 12 * 2 + 1:02}", *pairs[n % 12], (n * 7) % 4, (n * 5) % 3)._replace(season=2025) for n in range(36)]
    some = past + [game(f"n{n}", f"2027-01-{n + 3:02}", *two) for n, two in enumerate(pairs[:6])]
    leagues.save(real, {"bl1": (some, 0)}, date(2027, 1, 2))
    (league,) = board.board(real)
    rest = track._kept(real / "bl1-rest.bin")
    first = lambda e: {t["name"]: t["places"][0] for t in e["teams"]}  # noqa: E731
    plain, games = first(rest.end("3-1-0")), rest.end("3-1-0")["games"]
    assert league["stakes"] and len(league["stakes"]) <= 3
    for when, home, away, side, win, draw, lose in league["stakes"]:
        n = next(n for n, g in enumerate(games) if (g["home"], g["away"]) == (home, away) and g["date"] == when[:10])
        assert side in (home, away) and win >= lose + board.MOVES
        ours = 1 if side == home else -1
        for came, p in ((ours, win), (0, draw), (-ours, lose)):
            assert p is None or p == pytest.approx(first(rest.end("3-1-0", f"{n}:{came}"))[side], abs=1e-3)
        g = next(g for g in league["games"] if g[:3] == [when, home, away])
        ways = list(zip(g[3:6] if side == home else g[5:2:-1], (win, draw, lose), strict=True))
        assert sum(c * p for c, p in ways if p is not None) == pytest.approx(plain[side], abs=0.04)


def test_a_title_race_is_told_of_each_day_from_the_results_to_it(tmp_path):
    sides = ["Ash", "Beech", "Cedar", "Elm"]
    pairs = [(a, b) for a in sides for b in sides if a != b] * 4
    past = [game(f"p{n}", f"2026-{5 + n // 12:02}-{n % 12 * 2 + 1:02}", *two, (n * 7) % 4, (n * 5) % 3)._replace(season=2025) for n, two in enumerate(pairs)]
    now = [game(f"n{n}", f"2026-{10 + n // 9:02}-{n % 9 * 3 + 1:02}", *two, (n * 5) % 4, n % 3) for n, two in enumerate(pairs[:20])]
    now += [game(f"c{n}", f"2027-01-{n + 3:02}", *two) for n, two in enumerate(pairs[20:24])]
    path = tmp_path / "x.csv"
    path.write_text(leagues.written(past + now), "utf-8")
    told = board.way(path, "3-1-0", sides, [0.4, 0.3, 0.2, 0.1])
    assert told["days"][0] == "2026-09-30" and [s for s, *_ in told["sides"]] == sides
    assert [x[-1] for x in told["sides"]] == [0.4, 0.3, 0.2, 0.1] and len(told["days"]) == len(told["sides"][0]) - 1 > 3
    # Another end of the last game known changes no day before it.
    other = [g._replace(home_score=9, away_score=0) if g.id == "n19" else g for g in now]
    path.write_text(leagues.written(past + other), "utf-8")
    again = board.way(path, "3-1-0", sides, [0.4, 0.3, 0.2, 0.1])
    assert again == told and told["days"][-2] < now[19].date
    path.write_text(leagues.written(now), "utf-8")
    assert board.way(path, "3-1-0", sides, [0.4, 0.3, 0.2, 0.1]) is None  # Too little is known of any day.


def test_only_games_that_have_not_begun_are_locked_and_a_lock_is_written_once(real, tmp_path):
    name = track.add(real, NOW, tmp_path)
    (one,), found = track.load(tmp_path)
    assert [g["id"] for g in one["leagues"]["bl1"]["games"]] == ["n2", "n3"] and found == {}
    for g in one["leagues"]["bl1"]["games"]:
        f = Forecast(event="", parts={}, **{k: g[k] for k in track.KEPT})
        assert (f.home, f.draw, f.away) == pytest.approx(g["chances"], abs=2e-5)
        assert sum(g["chances"]) == pytest.approx(1, abs=2e-5)
    season = one["leagues"]["bl1"]["season"]
    assert sum(first for _, first in season.values()) == pytest.approx(1, abs=1e-3)
    was = (tmp_path / "locks" / f"{name}.json").read_bytes()
    with pytest.raises(FileExistsError):
        track.add(real, NOW, tmp_path)
    assert (tmp_path / "locks" / f"{name}.json").read_bytes() == was


def test_the_last_lock_before_the_start_counts_and_a_moved_game_keeps_its_own(real, tmp_path):
    track.add(real, NOW, tmp_path / "t")
    locks, _ = track.load(tmp_path / "t")
    later = json.loads(json.dumps(locks[0]))
    later["locked"] = "2027-01-05T00:00:00Z"
    for g in later["leagues"]["bl1"]["games"]:
        g["chances"] = [0.2, 0.2, 0.6]
    locks.append(later)
    now = track.standing(locks)
    assert now["bl1", "n3"]["chances"] == [0.2, 0.2, 0.6]  # It is on 9 January.
    assert now["bl1", "n2"]["chances"] != [0.2, 0.2, 0.6]  # It was over by then.

    ends = after(real, tmp_path / "a",
                 ("n2", dict(home_score=2, away_score=1, stages=[[0, 1]])),
                 ("n3", dict(home_score=0, away_score=0, date="2027-01-20", start="2027-01-20T18:00:00Z")))  # fmt: skip
    found = track.results(locks, {}, ends)
    rows = track.scored(locks, found)
    assert [(g["id"], g["came"], g["date"]) for g in rows] == [("n2", 0, "2027-01-02"), ("n3", 1, "2027-01-20")]
    assert track.results(locks, found, after(real, tmp_path / "b")) == found  # What is known stays.

    early = after(real, tmp_path / "c", ("n3", dict(home_score=1, away_score=0, date="2027-01-01", start="2027-01-01T18:00:00Z")))
    assert track.scored(locks, track.results(locks, {}, early)) == []  # It was played before both.


def test_scores_are_those_worked_out_by_hand():
    row = dict(chances=[0.5, 0.3, 0.2], plain=[0.4, 0.3, 0.3], came=0)
    told = track.summary([row, row | {"came": 2}])
    assert told["games"] == 2 and told["right"] == 1 and told["expected"] == 1.0
    assert told["brier"] == [round((0.19 + 0.49) / 2, 4), round((0.27 + 0.37) / 2, 4)]
    assert track.bands([row]) == [[1, 0.2, 0], [1, 0.3, 0], [1, 0.5, 1]]
    assert track.summary([]) == {"games": 0}


def test_live_is_scored_from_the_half_time_score():
    f = Forecast(event="", mean=0.3, spread=1.7, close=1.6, doubt=0.4, level=0.5, parts={})
    row = dict(chances=[f.home, f.draw, f.away], came=0, sport="Soccer", stages=[[2, 0]],
               **{k: getattr(f, k) for k in track.KEPT})  # fmt: skip
    told = track.live([row, row | {"stages": []}, row | {"sport": "Ice hockey"}])
    assert told["games"] == 1 and told["brier"][0] < told["brier"][1]


def test_every_lock_of_the_repository_holds_together():
    locks, found = track.load()
    assert [x["locked"] for x in locks] == sorted({x["locked"] for x in locks})
    for path, one in zip(sorted((track.FOLDER / "locks").glob("*.json")), locks, strict=True):
        assert path.stem == one["locked"].replace(":", "")
        for held in one["leagues"].values():
            assert all(not track._begun(g, one["locked"]) and abs(sum(g["chances"]) - 1) < 3e-5 for g in held["games"])
    assert {(k, i) for k, v in found.items() for i in v} <= set(track.standing(locks))


def test_sources_are_read_and_joined():
    def match(id, home, away, kinds, over=True):
        return {"matchID": id, "matchDateTime": "2026-09-01T20:00:00", "matchDateTimeUTC": "2026-09-01T18:00:00Z",
                "matchIsFinished": over, "team1": {"teamId": home, "teamName": f"T{home}"},
                "team2": {"teamId": away, "teamName": f"T{away} "},
                "matchResults": [dict(resultTypeKind=k, resultOrderID=n, pointsTeam1=a, pointsTeam2=b) for k, n, a, b in kinds]}  # fmt: skip

    end = ("After90Minutes", 2, 2, 1)
    rows = leagues.open_games({2026: [
        match(1, 1, 2, [("HalfTime", 1, 1, 0), end, ("AfterExtraTime", 3, 3, 1)]),
        match(2, 2, 3, [end, ("After90Minutes", 4, 2, 2)]),
        match(3, 3, 1, [("HalfTime", 1, 1, 0), ("HalfTime", 1, 0, 0), end, end]),
        match(4, 1, 3, [end], over=False),
    ]})  # fmt: skip
    by = {g.id: g for g in rows}
    assert by["1"][6:] == (2, 1, 0, ((1, 0),), "") and by["1"].away == "T2"
    assert by["2"].home_score == "" and by["4"].home_score == ""  # Two ends, and none yet.
    assert by["3"][6:] == (2, 1, 0, (), "")
    told = {"matches": [dict(date="2025-08-16", team1="Aston Villa FC", team2="Arsenal FC", score={"ft": [1, 2], "ht": [0, 1]}),
                        dict(date="2025-08-17", team1="Burnley FC", team2="Aston Villa FC", score=[0, 0])]}  # fmt: skip
    older = leagues.football_games(told, 2025)
    assert older[0].stages == ((0, 1),) and older[1][6:8] == (0, 0)
    newer = [older[0]._replace(season=2026, home="Aston Villa", away="FC Arsenal")]
    assert [(g.home, g.away) for g in leagues.joined(older, newer)][:2] == [("Aston Villa", "FC Arsenal"), ("Burnley FC", "Aston Villa")]


def test_a_source_that_has_stopped_is_left_out_and_a_lost_game_is_counted():
    today, played = date(2027, 1, 2), games()[:36]
    lost = [game(f"x{n}", "2026-12-01", "Ash", "Elm") for n in range(3)]
    got, n = leagues.tidy(played + lost[:1] + [game("y", "2027-01-02", "Ash", "Elm")], today)
    assert n == 1 and "y" in {g.id for g in got} and "x0" not in {g.id for g in got}
    many = [game(f"x{n}", f"2026-12-{n + 1:02}", "Ash", "Elm") for n in range(6)]
    assert leagues.tidy(played + many, today) is None


def season_rows(extra=(), last=(3, 0)):
    """Four sides that play each other twice from August on. ``last`` is the score of the last game."""
    sides, out = ["Ash", "Beech", "Cedar", "Elm"], []
    for n, (a, b) in enumerate((a, b) for a in sides for b in sides if a != b):
        out.append([f"2026-{8 + n // 4:02}-{n % 4 + 10}", a, b, 2, sides.index(b) % 2])
    out[-1] = ["2027-02-20", *out[-1][1:3], *last]
    return [*out, *extra]


def finished(folder, rows, **more):
    folder.mkdir()
    lines = ["date,season,home,away,home_score,away_score,neutral", *(f"{d},2026,{a},{b},{x},{y},0" for d, a, b, x, y in rows)]
    (folder / "bl1.csv").write_text("\n".join(lines) + "\n", "utf-8")
    (folder / "leagues.json").write_text(json.dumps([{"id": "bl1", "points": "3-1-0", "lost": 1} | more]), "utf-8")
    return folder


def told_season(when, **chances):
    sides = {s: [9.0, chances.get(s, 0.0)] for s in ("Ash", "Beech", "Cedar", "Elm")}
    return {"locked": when, "leagues": {"bl1": {"season": sides, "games": [], "sport": "Soccer", "plain": [0.4, 0.3, 0.3]}}}


def test_a_season_is_scored_by_the_first_lock_of_each_month_once_it_is_over(tmp_path):
    locks = [told_season("2027-01-02T01:00:00Z", Ash=0.6, Elm=0.4), told_season("2027-01-09T01:00:00Z", Ash=0.1, Elm=0.9),
             told_season("2027-02-01T01:00:00Z", Ash=0.8, Elm=0.2)]  # fmt: skip
    open_ = finished(tmp_path / "a", season_rows(last=("", "")))
    assert track.finals(locks, {}, open_) == {}
    going = track.seasons(locks, {})["going"]
    assert going == [dict(league="bl1", season="2026", first="Ash", chance=0.8, began=0.6)]

    ends = track.finals(locks, {}, finished(tmp_path / "b", season_rows()))
    table = ends["bl1"]["2026"]["table"]
    assert sum(points for points, _ in table.values()) == sum(3 if x != y else 2 for *_, x, y in season_rows())
    told = track.seasons(locks, ends)
    assert told["going"] == [] and [x["locked"][:10] for x in told["scored"]] == ["2027-01-02", "2027-02-01"]
    first = told["scored"][0]
    assert first["first"] == next(iter(table)) and first["chance"] == {"Ash": 0.6, "Elm": 0.4}.get(first["first"], 0)
    assert first["off"][0] == round(sum(abs(9 - p) for p, _ in table.values()) / 4, 2)
    # Eleven games were over: the two of the last one had five, and go on to six.
    pace = ends["bl1"]["2026"]["pace"]["2027-01-02T01:00:00Z"]["points"]
    before = track._table([dict(home=a, away=b, home_score=x, away_score=y) for _, a, b, x, y in season_rows()[:-1]], "3-1-0")
    assert pace == {s: pytest.approx(p * 6 / n, abs=0.01) for s, (p, _, n) in before.items()}
    assert track.finals(locks, ends, open_) == ends  # What is known stays.


def test_a_season_is_held_to_the_rule_it_was_locked_by(tmp_path):
    rows = [dict(home="Ash", away="Elm", home_score=2, away_score=2, after_level="away"), dict(home="Elm", away="Ash", home_score=3, away_score=3, after_level="")]
    assert track._table(rows, "3-1-0") == {"Ash": [2, 0, 2], "Elm": [2, 0, 2]}
    assert track._table(rows, "3-2-1-0") == {"Ash": [2, 0, 2], "Elm": [3, 0, 2]}
    old, new = told_season("2027-01-02T01:00:00Z", Ash=0.6, Elm=0.4), told_season("2027-02-01T01:00:00Z", Ash=0.6, Elm=0.4)
    new["leagues"]["bl1"]["rule"] = "3-2-1-0"
    folder = finished(tmp_path / "a", [[d, a, b, 1, 1] if n % 4 == 1 else [d, a, b, x, y] for n, (d, a, b, x, y) in enumerate(season_rows())])
    lines = (folder / "bl1.csv").read_text("utf-8").splitlines()
    cells = [line.split(",") for line in lines[1:]]
    at = lines[0].split(",").index
    body = [",".join([*c, "away" if c[at("home_score")] == c[at("away_score")] else ""]) for c in cells]
    (folder / "bl1.csv").write_text("\n".join([lines[0] + ",after_level", *body]) + "\n", "utf-8")
    told = json.loads((folder / "leagues.json").read_text("utf-8"))
    (folder / "leagues.json").write_text(json.dumps([x | {"points": "3-2-1-0"} for x in told]), "utf-8")
    end = track.finals([old, new], {}, folder)["bl1"]["2026"]
    assert sum(p for p, _ in end["table"].values()) == 3 * len(cells)
    assert sum(p for p, _ in end["pace"][old["locked"]]["table"].values()) < 3 * len(cells) and "table" not in end["pace"][new["locked"]]
    one, two = track.seasons([old, new], {"bl1": {"2026": end}})["scored"]
    assert one["off"][0] == round(sum(abs(9 - p) for p, _ in end["pace"][old["locked"]]["table"].values()) / 4, 2)
    assert two["off"][0] == round(sum(abs(9 - p) for p, _ in end["table"].values()) / 4, 2)


def test_play_offs_are_no_part_of_a_season_and_a_missing_game_makes_it_wait(tmp_path):
    locks = [told_season("2027-01-02T01:00:00Z", Ash=1.0)]
    plain = track.finals(locks, {}, finished(tmp_path / "a", season_rows()))
    final = [["2027-03-01", "Ash", "Elm", 9, 0], ["2027-03-08", "Elm", "Ash", "", ""]]
    assert track.finals(locks, {}, finished(tmp_path / "b", season_rows(final), regular=6)) == plain
    assert track.finals(locks, {}, finished(tmp_path / "c", season_rows()[1:])) == {}
    assert track.finals(locks, {}, finished(tmp_path / "d", season_rows()[1:], regular=6)) == {}


def test_a_table_goes_away_when_the_play_offs_begin():
    def text(count):
        rows = [f"2026-{9 + n // 28:02}-{n % 28 + 1:02},2026,Ash,Elm,{'' if n == count - 1 else 1},{'' if n == count - 1 else 0},0" for n in range(count)]
        return "\n".join(["date,season,home,away,home_score,away_score,neutral", *rows]) + "\n"

    (now,), (later,) = leagues.told({"nfl": text(17)}), leagues.told({"nfl": text(18)})
    assert now["table"] and "rest" in now["learned"]
    assert not later["table"] and "rest" not in later["learned"] and "who" in later["learned"]
