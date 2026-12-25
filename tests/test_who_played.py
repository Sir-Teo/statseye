"""Who played, told by a pair of columns: read, tried on the past, and used only where it helped."""

import csv
import random
from datetime import date, timedelta

import pytest

pytest.importorskip("numpy")

from statseye import any_season, any_sport, who_played  # noqa: E402
from statseye.engine.season.own import League  # noqa: E402
from statseye.gui import answer  # noqa: E402
from statseye.gui import read as page  # noqa: E402

SIDES = "Reds Blues Greens Golds Grays Pinks".split()


def league(games=500, ahead=12, matters=6.0, seed=3):
    """Every side has five who mostly start and five who fill in. Each regular who starts is worth some points."""
    rng = random.Random(seed)
    true = {s: rng.gauss(0, 4) for s in SIDES}
    for i in range(games + ahead):
        two = rng.sample(SIDES, 2)
        hands = [[f"{s} {k if rng.random() < 0.75 else k + 5}" for k in range(5)] for s in two]
        there = [sum(int(p.split()[1]) < 5 for p in some) for some in hands]
        gap = round(true[two[0]] - true[two[1]] + 2 + matters * (there[0] - there[1]) + rng.gauss(0, 10)) or 1
        over = i < games
        yield dict(date=str(date(2023, 1, 1) + timedelta(days=i)), home=two[0], away=two[1],
                   home_score=str(80 + max(0, gap)) if over else "", away_score=str(80 + max(0, -gap)) if over else "",
                   home_players=";".join(hands[0]), away_players=";".join(hands[1]))


def bare(rows):
    return [{k: v for k, v in r.items() if k not in who_played.COLUMNS} for r in rows]


def shuffled(rows, seed=1):
    cells = [r[c] for r in rows for c in who_played.COLUMNS]
    random.Random(seed).shuffle(cells)
    return [r | {c: cells.pop() for c in who_played.COLUMNS} for r in rows]


def write(path, rows):
    with open(path, "w", encoding="utf8", newline="") as f:
        out = csv.DictWriter(f, rows[0])
        out.writeheader()
        out.writerows(rows)
    return str(path)


@pytest.fixture(scope="module")
def rows():
    return list(league())


@pytest.fixture(scope="module")
def known(rows):
    return answer.who(rows)


def test_names_of_a_cell():
    assert who_played.players(" Ann  Lee;Bo:36 ;; Cy : 12.5 min;Ann Lee;") == (("Ann Lee", "Bo", "Cy"), True)
    assert who_played.players("Ann;Bo: 0;Cy:") == (("Ann", "Cy"), True)  # A 0 is somebody who did not play.
    assert who_played.players("Nan;Inf;O'Neil;St. John: Jr") == (("Nan", "Inf", "O'Neil", "St. John: Jr"), False)
    assert who_played.players(None) == who_played.players(" ") == ((), False)


def test_a_count_of_players_is_a_number_as_before():
    rows = [dict(date="2026-01-01", home="A", away="B", home_score="1", away_score="0", home_players="23", away_players="21")]
    assert not who_played.told(rows) and who_played.read(rows) is None
    assert next(any_sport.read(rows)).measures == {"players": 2.0}
    named = [rows[0] | {"home_players": "Ann;Bo"}]
    assert who_played.told(named) and next(any_sport.read(named)).measures is None
    assert not who_played.told([]) and not who_played.told([{"home_players": "Ann"}])


def test_what_is_wrong_with_line_ups():
    full = dict(home_players="a;b;c;d", away_players="e;f;g;h")
    hands = who_played.read([full, full, full | {"away_players": ""}, full | {"away_players": "a;f;g;h"},
                             full | {"home_players": "a"}, dict(home_players="", away_players=""), full | {"home_players": "a:3;b;c;d"}])
    assert dict(hands.wrong) == {who_played.ONE: [2], who_played.BOTH: [3], who_played.FEW: [4], who_played.BESIDE: [6]}
    assert [bool(any(two)) for two in hands.people] == [True, True, False, False, False, False, True]


def test_used_where_it_helped(rows, known):
    assert known.names.used and known.names.gain > who_played.NEED
    regulars, others = (";".join(f"Reds {k}" for k in some) for some in (range(5), range(5, 10)))
    theirs = ";".join(f"Blues {k}" for k in range(5))
    strong, weak = (known.game("Reds", "Blues", players=(ours, theirs)) for ours in (regulars, others))
    assert strong["win"] > weak["win"] + 0.1 and strong["players"][0][0] == "Reds 0"
    assert any(p["said"] == "How often their people were seen before" for p in strong["parts"])
    # Nobody told: to the last bit what the file without the columns says.
    without = answer.who(bare(rows))
    assert without.names is None
    plain, same = (w.game("Reds", "Blues") for w in (known, without))
    assert plain.pop("players") == "none" and same.pop("players") is None and plain == same
    assert known.sides == without.sides
    assert "Who played is used" in known.notes[-1]


def test_left_out_where_names_say_nothing(rows):
    mixed, without = answer.who(shuffled(rows)), answer.who(bare(rows))
    assert not mixed.names.used and mixed.names.judged > 250 and "left out" in mixed.notes[-1]
    assert mixed.notes[:-1] == without.notes
    a, b = mixed.coming(), without.coming()
    assert a == b
    told = mixed.game("Reds", "Blues", players=("Reds 1", "Blues 2"))
    assert told["players"] == "left" and told["win"] == without.game("Reds", "Blues")["win"] and not told["new"]


def test_too_few_games_to_tell(rows):
    few = answer.who(rows[:40])
    assert not few.names.used and not few.names.judged and "40 past games" in few.notes[-1]
    alone = [r if i > 450 else r | {c: "" for c in who_played.COLUMNS} for i, r in enumerate(rows)]
    assert not answer.who(alone).names.used


def test_games_to_come_go_by_their_own_line_ups(rows, known):
    some = [r if i % 2 else r | {c: "" for c in who_played.COLUMNS} for i, r in enumerate(rows[500:])]
    told, without = answer.who([*rows[:500], *some]), answer.who(bare(rows))
    ours, plain = ([g["win"] for g in w.coming()["games"]] for w in (told, without))
    assert ours[::2] == plain[::2]
    assert all(a != b for a, b in zip(ours[1::2], plain[1::2], strict=True))
    assert "6 of the games to come have no two line-ups" in told.notes[-1]
    assert told.one(0)["players"] == "none" and len(told.one(1)["players"][0]) == 5


def test_a_result_is_never_told_by_its_own_line_up(rows):
    """The line-up of a game to come counts for that game alone."""
    other = [*rows[:500], rows[500], *(r | {c: ";".join(f"New {c} {k}" for k in range(5)) for c in who_played.COLUMNS} for r in rows[501:])]
    assert answer.who(other).one(0) == answer.who(rows).one(0)


def test_refusals(rows, known):
    for players, said in ((("Reds 1", ""), "name who plays for Blues too"), (("", "Blues 1"), "name who plays for Reds too"),
                          (("Ann", "Bo;Ann"), "on both sides: Ann")):
        with pytest.raises(SystemExit, match=said):
            known.game("Reds", "Blues", players=players)
    assert "Zed" in known.game("Reds", "Blues", players=("Reds 1;Zed", "Blues 1;Blues 2"))["new"][0]
    without = answer.who(bare(rows[:100]))
    with pytest.raises(SystemExit, match="does not say who played"):
        without.game("Reds", "Blues", players=("Ann", "Bo"))


def test_the_command(rows, tmp_path, capsys):
    path, plain = write(tmp_path / "a.csv", rows), write(tmp_path / "b.csv", bare(rows))
    any_sport.main(path, "Reds", "Blues", "", "", "Reds 0;Reds 1;Reds 2;Reds 3;Reds 4", "Blues 5;Blues 6;Blues 7;Blues 8;Blues 9")
    told = capsys.readouterr().out
    any_sport.main(path, "Reds", "Blues")
    alone = capsys.readouterr().out.splitlines()
    any_sport.main(plain, "Reds", "Blues")
    without = capsys.readouterr().out.splitlines()
    assert "Who played is used" in told and told.splitlines()[-2:] != without[-2:]
    assert [x for x in alone if x in without] == without and "No line-ups were given" in alone[-3]
    with pytest.raises(SystemExit, match="name the two sides"):
        any_sport.main(path, "", "", "", "", "Ann", "Bo")


def test_the_season_never_asks_by_names(rows, tmp_path, capsys):
    """Its games have no line-ups yet, so it is that of the file without the columns, to the last bit."""
    out = []
    for some in (rows, bare(rows)):
        any_season.main(write(tmp_path / "s.csv", [r | {"season": "1"} for r in some]))
        out.append(capsys.readouterr().out)
    assert out[0] == out[1]


def test_own_season_takes_the_file(rows):
    """Its season application is not put off by names, and learns nothing from them."""
    games = []
    for some in (rows, bare(rows)):
        held = League([r | {"season": "1"} for r in some])
        games.append(held.games)
    assert games[0] == games[1] and not any(g.contest.people[0] for g in games[0])


def test_pairs_go_before_line_ups():
    rng, pairs = random.Random(2), ["A / B", "C / D", "E / F", "G / H"]
    rows = []
    for i in range(120):
        home, away = rng.sample(pairs, 2)
        rows.append(dict(date=str(date(2024, 1, 1) + timedelta(days=i)), home=home, away=away, home_score=str(rng.randint(0, 9)),
                         away_score=str(rng.randint(0, 9)), home_players=home.replace(" / ", ";"), away_players=away.replace(" / ", ";")))
    told = answer.who(rows)
    assert told.found.settings.each and not told.names.used
    assert "as each side is written as its people" in told.notes[-1]


def test_one_competition_of_several_leaves_them_out(rows):
    some = [r | {"competition": "Cup" if i % 3 else "League"} for i, r in enumerate(rows[:300])]
    told = answer.who(some, "Cup")
    assert not told.names.used and "one competition of several" in told.notes[-1]


def raw(rows):
    return ("\n".join([",".join(rows[0]), *(",".join(r.values()) for r in rows)]) + "\n").encode()


def test_the_page_reads_them(rows):
    some = [dict(r) for r in rows[:30]]
    some[3]["away_players"] = ""
    some[4]["home_players"] = "Nan;Inf;Reds 1;Reds 2;Reds 3"
    file = page.read(raw(some), "a.csv")
    found = page.summary(file)
    assert found["players"] and not found["extra"] and not found["unused"]
    assert file.rows[4]["home_players"].startswith("Nan;Inf")
    assert [(t["said"].split(".")[0], t["lines"]) for t in file.told] == [("1 row with a line-up for one side only", [5])]
    # Only numbers: a count, as it always was.
    count = page.summary(page.read(raw([r | {c: "11" for c in who_played.COLUMNS} for r in some]), "b.csv"))
    assert not count["players"] and count["extra"] == [*who_played.COLUMNS]
    assert page.read(raw([{k.replace("home_players", "Home_Players"): v for k, v in r.items()} for r in some])).columns[-2:] == [*who_played.COLUMNS]


def test_a_name_alike_is_told_and_not_taken(rows):
    some = [{k.replace("_players", "_lineup"): v for k, v in r.items()} for r in rows[:30]]
    file = page.read(raw(some), "a.csv")
    assert not page.summary(file)["players"] and "home_lineup and away_lineup are not read as who played" in file.also[-1]
