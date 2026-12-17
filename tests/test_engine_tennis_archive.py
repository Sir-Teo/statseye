"""Real matches: the public point-by-point archive read by the engine and by a second reader.

The archive is not in this repository. Point ``STATSEYE_TENNIS_POINTS``
at a checkout of it to run the tests that read it. They use the 2015
tour-level files, and every file with ``STATSEYE_FULL_ARCHIVE=1``. Each
file is checked against the list of SHA-256 sums beside this test
before it is read, so the pinned figures are only ever compared with
the bytes they were counted from. The second reader below shares no
code with the engine's rules. It also runs without the archive, on
generated matches with faults put in.
"""

import csv
import hashlib
import os
import random
from collections import Counter
from pathlib import Path

import pytest

pytest.importorskip("numpy")
from hypothesis import given, settings
from hypothesis import strategies as st
from test_engine_tennis import FORMATS, play

from statseye.engine import EventKey
from statseye.engine.grammar import reduce
from statseye.engine.rules import TENNIS_RULES, tennis
from statseye.engine.translate import pointbypoint_format, tennis_points, tennis_score

ARCHIVE = os.environ.get("STATSEYE_TENNIS_POINTS")
FULL = os.environ.get("STATSEYE_FULL_ARCHIVE") == "1"
MATCH = EventKey("tennis", "archive", "all", "m")
TOUR_2015 = ("pbp_matches_atp_main_current.csv", "pbp_matches_wta_main_current.csv")
COMMIT = "3d3bfc6"
SUMS = Path(__file__).with_name(f"tennis_pointbypoint-{COMMIT}.sha256")
"""Every file of the mirror at that commit and its SHA-256, as ``shasum -a 256`` writes them."""


def sums(listing=SUMS) -> dict[str, str]:
    found = {}
    for line in Path(listing).read_text().splitlines():
        digest, name = line.split("  ")
        assert name not in found, f"{name} is listed twice"
        found[name] = digest
    return found


def pinned(folder, name, listing=SUMS) -> Path:
    """The named file of a checkout, once its bytes are the ones the figures were counted from."""
    expected = sums(listing).get(name)
    assert expected is not None, f"{name} is not a file of the archive at commit {COMMIT}"
    path = Path(folder) / name
    found = hashlib.sha256(path.read_bytes()).hexdigest()
    assert found == expected, (
        f"{name} is not the file of commit {COMMIT} that the figures here were counted from: "
        f"its SHA-256 is {found}, and the list has {expected}"
    )
    return path


# Figures for the archive as it stood at commit 3d3bfc6 of the mirror named in the docs.
PINNED = {
    False: {
        "matches": 1710,
        "exact": 1629,
        "refused": 63,
        "unfinished": 18,
        "read as another match": 0,
        "distinct rows": 1710,
    },
    True: {
        "matches": 74017,
        "exact": 50542,
        "refused": 19908,
        "unfinished": 3567,
        "one point short": 3104,
        "read as another match": 0,
        "lower level, aces noted 0": 1973,
        "lower level, aces noted 0, exact": 1904,
        "lower level, aces noted 1": 19643,
        "lower level, aces noted 1, exact": 635,
        "distinct rows": 73165,
        "distinct rows read whole": 50425,
        "distinct by day and players": 73003,
    },
}
PINNED_GROUPS = {
    ("tour", "2012-15"): (23499, 22974),
    ("challenger", "2012-15"): (18136, 17839),
    ("futures and ITF", "2012-15"): (25619, 6479),
    ("tour", "2010-11"): (3353, 1157),
    ("challenger", "2010-11"): (1370, 745),
    ("futures and ITF", "2010-11"): (2040, 1348),
}


def game(points):
    """Who wins one game of these points: 0 the server, 1 the receiver. Or why they are not one."""
    won = [0, 0]
    for i, point in enumerate(points):
        if point not in "SRAD":
            return f"unknown point {point!r}"
        won[point in "RD"] += 1
        if max(won) >= 4 and abs(won[0] - won[1]) >= 2:
            return int(won[1] > won[0]) if i == len(points) - 1 else "points after the game was won"
    return "game not finished"


def tiebreak(text):
    """Who wins a tiebreak, 0 its first server or 1, and the loser's points. Or why not."""
    turns = text.split("/")
    sizes = [len(turn) for turn in turns]
    if sizes[0] != 1 or any(size != 2 for size in sizes[1:-1]) or sizes[-1] not in (1, 2):
        return "the serve changes in the wrong places"
    won, played, total = [0, 0], 0, sum(sizes)
    for n, turn in enumerate(turns):
        for point in turn:
            if point not in "SRAD":
                return f"unknown point {point!r}"
            won[n % 2 if point in "SA" else 1 - n % 2] += 1
            played += 1
            if max(won) >= 7 and abs(won[0] - won[1]) >= 2:
                if played != total:
                    return "points after the tiebreak was won"
                return int(won[1] > won[0]), min(won)
    return "tiebreak not finished"


def second_reading(text, best_of, final_tiebreak):
    """The winner, 1 or 2, and each set's games with its tiebreak loser's points. Or why not.

    Written from the archive's own description of its notation: sets are
    parted by ``.``, games by ``;`` and service turns in a tiebreak by
    ``/``. Unlike the engine it needs every separator, and reads nothing
    without them.
    """
    need = best_of // 2 + 1
    sets = text.strip().split(".")
    if sets[-1] == "":
        sets.pop()
    serving, told, won = 0, [], [0, 0]
    for number, body in enumerate(sets, 1):
        if need in won:
            return "sets after the match was won"
        games = body.split(";")
        if games[-1] == "":
            games.pop()
        count, lost = [0, 0], None
        deciding = number == best_of
        for points in games:
            if lost is not None or (max(count) >= 6 and abs(count[0] - count[1]) >= 2):
                return "games after the set was won"
            if "/" in points or (count == [6, 6] and (final_tiebreak or not deciding)):
                if count != [6, 6] or (deciding and not final_tiebreak):
                    return "a tiebreak where the format has none"
                result = tiebreak(points)
                if isinstance(result, str):
                    return result
                who, lost = result
            else:
                who = game(points)
                if isinstance(who, str):
                    return who
            count[serving if who == 0 else 1 - serving] += 1
            serving = 1 - serving
        if lost is None and not (max(count) >= 6 and abs(count[0] - count[1]) >= 2):
            return "set not finished"
        won[count[1] > count[0]] += 1
        told.append((count[0], count[1], lost))
    if need not in won:
        return "match not finished"
    return (1 if won[0] > won[1] else 2), tuple(told)


def engine_reading(text, rules):
    """The same from the engine: its translator, its rules and its own written score."""
    try:
        state = reduce(rules, tennis_points(text, MATCH, first="home", rules=rules, strict=True))
    except ValueError as refused:
        return str(refused)
    if state.phase != "final":
        return "match not finished"
    return (1 if state.home > state.away else 2), tennis_score(rules.call(state))


def shape(rules):
    return len(rules.sport.periods), rules.final == "same"


def test_formats_and_written_scores_are_read_from_the_listing_alone():
    three, five = tennis(3), tennis(5)
    played_out = {3: tennis(3, final=None), 5: tennis(5, final=None)}
    for name, tour, draw, expected in (
        ("AircelChennaiOpen-ATPChennai", "ATP", "Main", three),
        ("Men'sAustralianOpen", "ATP", "Main", played_out[5]),
        ("MensFrenchOpen.html", "ATP", "Main", played_out[5]),
        ("Gentlemen'sWimbledonSingles", "ATP", "Main", played_out[5]),
        ("Men'sUSOpen", "ATP", "Main", five),
        ("DavisCup", "ATP", "Main", played_out[5]),
        ("Men'sAustralianOpenQualifying", "ATP", "Qual", played_out[3]),
        ("Men'sAustralianOpenWildcardPlayoff", "ATP", "Main", played_out[3]),
        ("Ladies'WimbledonSingles2013.html", "WTA", "Main", played_out[3]),
        ("Women'sUSOpen", "WTA", "Main", three),
        ("FedCup", "WTA", "Main", played_out[3]),
        ("ATPChallengerTour-Marburg", "CH", "Main", three),
        ("ITFTour-GermanyF1", "FU", "Main", three),
    ):
        assert pointbypoint_format(name, tour, draw) == expected, name
    assert tennis(3) == TENNIS_RULES
    assert tennis_score("6-7(11) 6-1 7-6(3)") == ((6, 7, 11), (6, 1, None), (7, 6, 3))
    assert tennis_score(" 6-0  6-0 ") == ((6, 0, None), (6, 0, None))
    for wrong in ("", "6-4 ret", "6:4", "6-4(3"):
        with pytest.raises(ValueError):
            tennis_score(wrong)
    # The engine writes a finished match the way the archive lists one.
    text = play(random.Random(4))[0]
    state = reduce(TENNIS_RULES, tennis_points(text, MATCH, first="home"))
    assert [s[:2] for s in tennis_score(TENNIS_RULES.call(state))] == list(state.periods)


def test_marks_are_checked_and_a_strict_reading_needs_every_one():
    one = ("SSSS;RRRR;" * 3)[:-1]
    assert reduce(TENNIS_RULES, tennis_points(one + "." + one, MATCH, first="home")).home == 2
    for text, mark in (
        ("SSSS;;RRRR", ";"),
        (one + ".." + one, "."),
        (one + ".;." + one, "."),
        ("SSSS;" * 12 + "S//RR", "/"),
    ):
        with pytest.raises(ValueError, match=f"'{mark}' at position .*written twice"):
            tennis_points(text, MATCH, first="home")
    # A strict reading needs every mark: after a game, after a set, and at each change of
    # serve in a tiebreak. The end of the text needs none.
    to_six_all = "SSSS;" * 12
    breaker = "S/RR/SS/RR"
    whole = to_six_all + breaker + "." + one
    assert len(tennis_points(whole, MATCH, first="home", strict=True)) == 48 + 7 + 24
    for text, mark in (
        ("SSSSRRRR", ";"),
        (one + one, "."),
        (one + ";" + one, "."),
        (to_six_all + "SRR/SS/RR", "/"),
        (to_six_all + "S/RR/SSRR", "/"),
        (to_six_all[:-1] + breaker, ";"),
    ):
        assert tennis_points(text, MATCH, first="home")
        with pytest.raises(ValueError, match=f"no '{mark}' before it"):
            tennis_points(text, MATCH, first="home", strict=True)
    # A game mark and a set mark may stand together, once each, in either order.
    for joined in (";.", ".;"):
        assert len(tennis_points(one + joined + one, MATCH, first="home")) == 48


STANDARD = ("tour", "five", "played out", "no deciding tiebreak")
SHAPES = {**FORMATS, "no deciding tiebreak": dict(final=None)}


@given(st.sampled_from(STANDARD), st.integers(0, 2**32), st.data())
@settings(max_examples=300, deadline=None)
def test_two_readings_agree_on_generated_matches_with_faults_put_in(name, seed, data):
    rules = tennis(**SHAPES[name])
    text = play(
        random.Random(seed), hold=data.draw(st.sampled_from([0.5, 0.65, 0.9])), **SHAPES[name]
    )[0]
    # The archive closes a set with one mark, and the last set with none.
    text = text.replace(";.", ".").removesuffix(".")
    sound = second_reading(text, *shape(rules))
    assert not isinstance(sound, str) and engine_reading(text, rules) == sound
    # The faults a source makes: a point lost, doubled or turned, a mark doubled, lost or moved,
    # the end cut off, more written after the end, or the match filed under another format.
    points = [i for i, mark in enumerate(text) if mark in "SRAD"]
    marks = [i for i, mark in enumerate(text) if mark in ";./"]
    for _ in range(data.draw(st.integers(1, 3))):
        fault = data.draw(
            st.sampled_from(["drop", "double", "turn", "mark", "lose", "shift", "cut", "more"])
        )
        at = data.draw(st.sampled_from(points))
        if fault == "drop":
            text = text[:at] + text[at + 1 :]
        elif fault == "double":
            text = text[:at] + text[at] + text[at:]
        elif fault == "turn":
            text = text[:at] + "RSDA"["SRAD".index(text[at])] + text[at + 1 :]
        elif fault == "mark" and marks:
            at = data.draw(st.sampled_from(marks))
            text = text[:at] + text[at] + text[at:]
        elif fault == "lose" and marks:
            at = data.draw(st.sampled_from(marks))
            text = text[:at] + text[at + 1 :]
        elif fault == "shift" and marks:
            at = data.draw(st.sampled_from(marks))
            if at + 1 < len(text) and text[at + 1] in "SRAD":
                text = text[:at] + text[at + 1] + text[at] + text[at + 2 :]
        elif fault == "cut":
            text = text[: max(1, at)]
        elif fault == "more":
            text = text + data.draw(st.sampled_from([";SSSS", ".SSSS;RRRR", "S", ";"]))
        points = [i for i, mark in enumerate(text) if mark in "SRAD"]
        marks = [i for i, mark in enumerate(text) if mark in ";./"]
        if not points:
            break  # Cut to one point, and that one lost. There is nothing left to harm.
    other = tennis(**SHAPES[data.draw(st.sampled_from(STANDARD))])
    for judge in (rules, other):
        first, second = engine_reading(text, judge), second_reading(text, *shape(judge))
        # Refused by one is refused by the other, and what both read they read alike.
        assert isinstance(first, str) == isinstance(second, str), (text, first, second)
        assert isinstance(first, str) or first == second


def agrees(read, row) -> bool:
    """Whether a reading is the archive's own listing: its winner, set scores and tiebreaks."""
    winner, sets = read
    try:
        listed = tennis_score(row["score"])
    except ValueError:
        return False
    # The archive lists the winner's games first.
    ours = sets if winner == 1 else tuple((b, a, lost) for a, b, lost in sets)
    return str(winner) == row["winner"] and ours == listed


def rows(names):
    for name in names:
        with open(pinned(ARCHIVE, name), newline="", encoding="utf-8", errors="replace") as file:
            for row in csv.DictReader(file):
                yield name, row


def level(name, row):
    tier = name.split("_")[2]
    tier = {"atp": "tour", "wta": "tour", "ch": "challenger"}.get(tier, "futures and ITF")
    return tier, "2010-11" if row["date"][-2:] <= "11" else "2012-15"


def test_the_archive_s_files_are_listed_with_their_sums_and_a_changed_file_is_refused(tmp_path):
    listed = sums()
    tours, draws, ages = ("atp", "ch", "fu", "itf", "wta"), ("main", "qual"), ("archive", "current")
    assert sorted(listed) == sorted(
        f"pbp_matches_{tour}_{draw}_{age}.csv" for tour in tours for draw in draws for age in ages
    )
    assert set(TOUR_2015) <= set(listed)
    assert all(len(d) == 64 and set(d) <= set("0123456789abcdef") for d in listed.values())
    assert len(set(listed.values())) == len(listed)
    # A small list of its own, so this runs without the archive.
    (tmp_path / "a.csv").write_bytes(b"pbp_id,date\n1,28 Jul 11\n")
    (tmp_path / "b.csv").write_bytes(b"other\n")
    digest = hashlib.sha256(b"pbp_id,date\n1,28 Jul 11\n").hexdigest()
    (tmp_path / "list").write_text(f"{digest}  a.csv\n{digest}  b.csv\n")
    assert pinned(tmp_path, "a.csv", tmp_path / "list") == tmp_path / "a.csv"
    # The right name over other bytes, a single byte more, and a name the list does not have.
    with pytest.raises(AssertionError, match="b.csv is not the file of commit 3d3bfc6"):
        pinned(tmp_path, "b.csv", tmp_path / "list")
    (tmp_path / "a.csv").write_bytes(b"pbp_id,date\n1,28 Jul 11\n\n")
    with pytest.raises(AssertionError, match=f"and the list has {digest}"):
        pinned(tmp_path, "a.csv", tmp_path / "list")
    with pytest.raises(AssertionError, match="c.csv is not a file of the archive"):
        pinned(tmp_path, "c.csv", tmp_path / "list")
    (tmp_path / "twice").write_text(f"{digest}  a.csv\n{digest}  a.csv\n")
    with pytest.raises(AssertionError, match="a.csv is listed twice"):
        sums(tmp_path / "twice")


@pytest.mark.skipif(not ARCHIVE, reason="set STATSEYE_TENNIS_POINTS to a point-by-point archive")
def test_the_engine_reads_real_matches_as_a_second_reader_does():
    names = sorted(p.name for p in Path(ARCHIVE).glob("pbp_matches_*.csv")) if FULL else TOUR_2015
    if FULL:
        # Every file of the commit and no other: a file added to the checkout would be counted.
        assert names == sorted(sums())
    tally, groups = Counter(), {}
    # A row is not a match: the archive repeats some. Rows are counted, and so is what is distinct.
    seen, seen_exact, played = set(), set(), set()
    for name, row in rows(names):
        seen.add(tuple(row.values()))
        played.add((row["date"], row["server1"], row["server2"]))
        # The format comes from where the match was played, never from its points or score.
        rules = pointbypoint_format(row["tny_name"], row["tour"], row["draw"])
        first = engine_reading(row["pbp"], rules)
        second = second_reading(row["pbp"], *shape(rules))
        tally["matches"] += 1
        group = groups.setdefault(level(name, row), Counter())
        group["matches"] += 1
        # The two readers never differ: on what cannot be read, or on what a match was.
        assert isinstance(first, str) == isinstance(second, str), (name, row, first, second)
        marked = level(name, row)[0] == "futures and ITF" and row["date"][-2:] >= "13"
        if marked:
            # In the lower-level files of 2013 on, whether a match notes aces and double faults.
            tally[f"lower level, aces noted {row['adf_flag']}"] += 1
        if isinstance(first, str):
            tally["unfinished" if first == "match not finished" else "refused"] += 1
            if first == "match not finished":
                # Does one more point end it at the listed score? Then the source left it out.
                for point in ("S", "R", "/S", "/R"):
                    more = engine_reading(row["pbp"].rstrip(";./") + point, rules)
                    if not isinstance(more, str) and agrees(more, row):
                        tally["one point short"] += 1
                        break
            continue
        assert first == second, (name, row)
        if agrees(first, row):
            tally["exact"] += 1
            group["exact"] += 1
            seen_exact.add(tuple(row.values()))
            tally[f"lower level, aces noted {row['adf_flag']}, exact"] += marked
        else:
            tally["read as another match"] += 1
    tally["distinct rows"], tally["distinct rows read whole"] = len(seen), len(seen_exact)
    # The same two players on the same day, in rows that differ: a spelling, a score, the points.
    tally["distinct by day and players"] = len(played)
    print(dict(tally), {k: dict(v) for k, v in sorted(groups.items())})
    # Whatever the archive holds: a match both readers read whole is the match it lists.
    assert tally["read as another match"] == 0 and tally["exact"] > 0.5 * tally["matches"]
    pinned = PINNED[FULL]
    if tally["matches"] == pinned["matches"]:
        assert {k: tally[k] for k in pinned} == pinned
        for key, (matches, exact) in PINNED_GROUPS.items() if FULL else ():
            assert (groups[key]["matches"], groups[key]["exact"]) == (matches, exact)
