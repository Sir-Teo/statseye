"""Who played, told by a pair of columns: read, tried on the past, and used only where it helped."""

import csv
import random
import time
import unicodedata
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


def test_minutes_and_seconds_are_a_share():
    assert who_played.players("Ann:36:12;Bo:36:00;Cy:0:45;Di:00:00;Ed:1:02:03") == (("Ann", "Bo", "Cy", "Ed"), True)
    assert who_played.players("Ann:36 mins;Bo:12.;Cy:7';Di:50%;Ed:0 min;Fi:3 Minutes") == (("Ann", "Bo", "Cy", "Di", "Fi"), True)


def test_a_name_is_one_whatever_its_form():
    two = [unicodedata.normalize(form, "José Núñez") for form in ("NFC", "NFD")]
    assert two[0] != two[1]
    assert who_played.players(f"{two[0]};{two[1]};JOSÉ  NÚÑEZ;\u200bJosé Núñez\ufeff") == ((two[0],), False)
    rows = [dict(home_players=f"{two[0]};O'Neil", away_players="Bo;Cy"), dict(home_players=f"{two[1]};o\u2019neil", away_players="BO;cy")]
    one, other = who_played.read(rows).people
    assert one == other == ((two[0], "O'Neil"), ("Bo", "Cy"))
    assert who_played.players("Ann;-;N/A;none;?;NA") == (("Ann",), False)


def test_an_odd_cell_takes_no_time():
    begun = time.perf_counter()
    for odd in ("a:" + " " * 200_000 + "x", "a:" + "1" * 200_000 + "x", "a" + " :" * 100_000 + "x", "a" + " 1" * 100_000 + "x"):
        who_played.players(odd)
        who_played.read([dict(home_players=odd, away_players="b;c")] * 2)
    assert time.perf_counter() - begun < 5


def test_names_not_parted_by_a_semicolon():
    for mark in (", ", "\n", " / ", "|"):
        rows = [dict(home_players=mark.join("abc"), away_players=mark.join("def"))] * 3 + [dict(home_players="a;b;c", away_players="-")]
        hands = who_played.read(rows)
        assert hands.wrong == [(who_played.UNPARTED, [0, 1, 2])] and not any(any(two) for two in hands.people)
    fine = who_played.read([dict(home_players="Lee, Ann;Diaz, Bo", away_players="Roy, Cy;Fox, Di")])
    assert not fine.wrong and fine.people[0][0] == ("Lee, Ann", "Diaz, Bo")
    assert not who_played.read([dict(home_players="Ann Lee", away_players="Bo")]).wrong


def test_a_later_separator_cannot_change_how_past_names_are_read():
    good = dict(home_players="Ann;Bo", away_players="Cy;Di")
    bad = dict(home_players="Ann, Bo", away_players="Cy, Di")
    score = dict(home_score="2", away_score="0")
    blank = dict(home_score="", away_score="")
    known = (("Ann", "Bo"), ("Cy", "Di"))
    # Even when they outnumber the results, bad fixtures affect only themselves.
    hands = who_played.read([good | score, bad | blank, good | blank, bad | blank, bad | blank])
    assert hands.people == [known, who_played.NOBODY, known, who_played.NOBODY, who_played.NOBODY]
    assert hands.usual == 2
    (warning, lines), = hands.wrong
    assert "no ; between them" in warning and lines == [1, 3, 4]
    # A good fixture cannot repair a file whose past line-ups use the wrong separator.
    hands = who_played.read([bad | score, good | blank, good | blank])
    assert hands.wrong == [(who_played.UNPARTED, [0])]
    assert hands.people == [who_played.NOBODY, known, known]
    assert hands.usual == 0


def test_a_number_inside_a_name_that_changes():
    for one, other in (("Ann 36", "Ann 12"), ("Ann (36)", "Ann (12)"), ("Ann 36:12", "Ann 30:01")):
        rows = [dict(home_players=f"{x};Bo", away_players="Cy;Di") for x in (one, other)]
        assert (who_played.read(rows).wrong == [(who_played.INSIDE, [0, 1])]) == (":" not in one)
    assert not who_played.read([dict(home_players="Ann 7;Bo", away_players="Reds 1;Reds 2"), dict(home_players="Ann 7", away_players="Reds 3;Reds 4")]).wrong


def test_a_count_of_players_is_a_number_as_before():
    rows = [dict(date="2026-01-01", home="A", away="B", home_score="1", away_score="0", home_players="23", away_players="21")]
    assert not who_played.told(rows) and who_played.read(rows) is None
    assert next(any_sport.read(rows)).measures == {"players": 2.0}
    assert not who_played.told([*rows, rows[0] | {"home_players": "-", "away_players": "n/a"}])
    named = [rows[0] | {"home_players": "Ann;Bo"}]
    assert who_played.told(named) and next(any_sport.read(named)).measures is None
    assert not who_played.told([]) and not who_played.told([{"home_players": "Ann"}])


def test_a_later_list_of_names_cannot_erase_a_historical_count():
    done = dict(date="2025-08-01", home="A", away="B", home_score="2", away_score="0",
                home_players="11", away_players="10")
    future = done | dict(date="2025-08-03", home_score="", away_score="",
                         home_players="Ann;Bo", away_players="Cy;Di")
    assert not who_played.told([done, future])
    assert any_sport.split([done, future]).past == any_sport.split([done]).past
    assert who_played.told([done | dict(home_players="", away_players=""), future])


def test_what_is_wrong_with_line_ups():
    full = dict(home_players="a;b;c;d", away_players="e;f;g;h")
    hands = who_played.read([full, full, full | {"away_players": ""}, full | {"away_players": "a;f;g;h"},
                             full | {"home_players": "a"}, dict(home_players="", away_players=""), full | {"home_players": "a:3;b;c;d"}])
    assert dict(hands.wrong) == {who_played.ONE: [2], who_played.BOTH: [3], who_played.FEW: [4], who_played.BESIDE: [6]}
    assert [bool(any(two)) for two in hands.people] == [True, True, False, False, False, False, True]


def test_only_completed_games_set_the_usual_line_up_size():
    full = dict(home_players="a;b;c;d;e", away_players="f;g;h;i;j")
    short = dict(home_players="a;b", away_players="f;g")
    rows = [full | dict(home_score=0, away_score="0")]
    rows += [short | dict(home_score=a, away_score=b) for a, b in [("", ""), (1, None), ("off", "2")]]
    hands = who_played.read(rows)
    assert hands.usual == 5 and hands.wrong == [(who_played.FEW, [1, 2, 3])]
    # Callers with just the two line-up columns still count every row.
    assert who_played.read([full, short, short, short]).usual == 2


def test_longer_future_line_ups_cannot_discard_the_five_who_started():
    games = list(league(games=100, ahead=1, matters=25))
    later = [
        games[-1] | dict(date=str(date(2023, 1, 1) + timedelta(days=i)),
                         home_players=";".join(f"Home {k}" for k in range(11)),
                         away_players=";".join(f"Away {k}" for k in range(11)))
        for i in range(101, 203)
    ]
    before, after = answer.who(games), answer.who(games + later)
    assert before.names.used and before.names.usual == 5
    assert after.names.used and after.names.usual == 5
    assert after.names.most == before.names.most == 100
    assert after.one(0) == before.one(0)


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


def test_names_never_seen_are_told_and_not_trusted(rows, known, tmp_path, capsys):
    """Another way of writing names is no line-up of strangers."""
    game = rows[500]
    usual = answer.who([*rows[:500], game]).one(0)
    assert usual["new"] == [] and len(usual["players"][0]) == 5
    lower = game | {c: game[c].lower() for c in who_played.COLUMNS}
    assert answer.who([*rows[:500], lower]).one(0) == usual
    without = answer.who(bare([*rows[:500], game])).one(0)
    short = game | {"home_players": ";".join(f"R. {k}" for k in "abcde")}
    told = answer.who([*rows[:500], short])
    one = told.one(0)
    assert one["win"] == without["win"] and one["players"] == "none"
    assert "R. a, R. b" in one["new"][0] and "told from the sides alone" in one["new"][1]
    assert any("R. a, R. b" in n for n in told.notes) and "1 of the games to come has no two line-ups that can be used" in told.notes[-1]
    typed = known.game(game["home"], game["away"], players=(short["home_players"], short["away_players"]))
    assert typed["players"] == "none" and typed["new"] == one["new"]
    any_sport.main(write(tmp_path / "x.csv", [*rows[:500], short]))
    out = capsys.readouterr().out
    assert "Not named in any past game, so taken as new: R. a" in out and "More than half of a line-up is new in 1 game." in out
    two_new = game | {"home_players": ";".join([*game["home_players"].split(";")[:3], "Zed", "Yan"])}
    few = answer.who([*rows[:500], two_new]).one(0)
    assert few["new"] == ["Not named in any past game, so taken as new: Zed, Yan. Look at how they are written if they have played before"]
    assert len(few["players"][0]) == 5


def test_the_past_is_judged_by_the_same_rule(rows):
    """A past game with strangers counts for neither, as it would have been told from the sides alone."""
    file = any_sport.split([r | {c: ";".join(f"{i} {c} {k}" for k in "abcde") for c in who_played.COLUMNS} if i % 2 else r
                            for i, r in enumerate(rows[:500])])
    both, found = any_sport.learned(file)
    assert any_sport.by_names(file, both, found).judged == 175


def test_a_short_line_up_is_left_out_typed_or_in_the_file(rows, known):
    theirs = ";".join(f"Blues {k}" for k in range(5))
    asked = rows[500] | dict(home="Reds", away="Blues", home_players="Reds 1", away_players=theirs)
    file, typed = answer.who([*rows[:500], asked]).one(0), known.game("Reds", "Blues", players=("Reds 1", theirs))
    alone = known.game("Reds", "Blues")
    assert file["win"] == typed["win"] == alone["win"] and file["players"] == typed["players"] == "none"
    assert "fewer than half as many names as is usual in the file, which is 5" in typed["new"][0]


def test_commas_are_told_and_not_used(rows, tmp_path, capsys):
    some = [r | {c: r[c].replace(";", ", ") for c in who_played.COLUMNS} for r in rows[:200]]
    any_sport.main(write(tmp_path / "c.csv", some), "Reds", "Blues")
    out = capsys.readouterr().out
    assert "Look at 200 games with names and no ; between them" in out and "Who played is left out, as no past game has" in out


def test_refusals(rows, known):
    for players, said in ((("Reds 1", ""), "name who plays for Blues too"), (("", "Blues 1"), "name who plays for Reds too"),
                          (("Ann", "Bo;Ann"), "on both sides: Ann")):
        with pytest.raises(SystemExit, match=said):
            known.game("Reds", "Blues", players=players)
    assert "Zed" in known.game("Reds", "Blues", players=("Reds 1;Reds 2;Reds 3;Zed", "Blues 1;Blues 2;Blues 3"))["new"][0]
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


@pytest.fixture
def doubles():
    """Four known players form new pairs before a later game with no names yet."""
    teams = ["A / X", "C / Z", "B / Y", "D / W"]
    start = date(2024, 1, 1)
    rows = [
        dict(date=str(start + timedelta(days=i)), home=teams[i % 4], away=teams[(i % 4) ^ 1],
             home_score=int(i % 2 == 0), away_score=i % 2)
        for i in range(30)
    ]
    rows.append(dict(date=str(start + timedelta(days=30)), home="A / B", away="C / D",
                     home_score="", away_score=""))
    later = dict(date=str(start + timedelta(days=31)), home="TBD", away="TBA",
                 home_score="", away_score="")
    return answer.who(rows), answer.who([*rows, later])


def test_a_later_placeholder_keeps_the_fit_for_pairs(doubles):
    before, after = doubles
    assert before.found.settings.each
    assert after.found == before.found


def test_a_later_placeholder_keeps_the_forecast_for_new_pairs(doubles):
    before, after = doubles
    assert after.one(0) == before.one(0)
    first, later = after.coming()["games"]
    assert not first["warning"]
    assert "Player ratings are unavailable" in later["warning"]
    assert later["warning"] in after.one(1)["new"]


def test_a_later_placeholder_still_allows_asking_about_new_pairs(doubles):
    before, after = doubles
    assert after.game("A / B", "C / D") == before.game("A / B", "C / D")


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
    count = [r | {"home_lineup": "23", "away_lineup": "21"} for r in bare(rows[:30])]
    assert not page.read(raw(count), "b.csv").also
