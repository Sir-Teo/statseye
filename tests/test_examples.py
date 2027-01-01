import csv
import random
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_football_mapping_ties_and_timezones(ledger, monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    from football_replay import game, verify

    first = {
        "season": "2019",
        "gameday": "2019-10-01",
        "gametime": "13:00",
        "game_id": "one",
        "location": "Home",
        "home_team": "OAK",
        "away_team": "CLE",
        "home_score": "24",
        "away_score": "17",
        "result": "7",
    }
    second = first | {
        "gameday": "2019-12-01",
        "game_id": "two",
        "away_score": "24",
        "result": "0",
        "location": "Neutral",
    }
    schedule, score = game(first)
    assert schedule.effective_at == datetime(2019, 10, 1, 17, tzinfo=UTC)
    assert score.data["points"]["OAK"] == 24
    assert next(game(second)).effective_at == datetime(2019, 12, 1, 18, tzinfo=UTC)
    ledger.append([*game(second), *game(first)])
    assert verify(ledger, 2019, [first, second]) == {"games": 2, "ties": 1, "deadlines": 6}
    for change in [{"result": "0"}, {"location": "unknown"}]:
        with pytest.raises(ValueError):
            list(game(first | change))


def test_quote_clock_and_grading(monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    from grade_props import score, select_quote
    from validate_replay import price

    opening = (5, 15.5, 1.91, 1.91)
    closing = (10, 16.5, 1.85, 2.1)
    assert select_quote(4, opening, closing) is None
    assert select_quote(8, (5, None, None, None), closing) is None
    assert select_quote(8, opening, closing) == opening
    assert select_quote(10, opening, closing) == closing
    assert price(-110, -110) == pytest.approx(0.5)
    assert price(200, -200) == pytest.approx(1 / 3)
    result = score([("a", 0.8, 0.5, True), ("a", 0.2, 0.5, False), ("b", 0.8, 0.5, True)])
    assert result["games"] == 2 and result["quotes"] == 3
    assert result["model_brier"] == pytest.approx(0.04)
    assert result["market_brier"] == pytest.approx(0.25)


def test_engine_tour_runs_without_local_data(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    monkeypatch.syspath_prepend(str(EXAMPLES))
    from engine_tour import tour

    report = tour(tmp_path)
    assert report["moments"] == ["pregame", "halftime"]
    assert report["halftime score"] == {"elapsed": 2700.0, "home": 0, "away": 1}
    assert sum(report["pregame"].values()) == pytest.approx(1)
    assert report["halftime"]["home"] < report["pregame"]["home"]
    assert report["five minutes before the break"] == "pregame"
    assert report["halftime forecast issued"] == "2026-03-22T15:47:00.000000Z"


def test_any_sport_reads_a_file_of_scores(tmp_path, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    from statseye.any_sport import invented, main

    path = tmp_path / "games.csv"
    rows = [r for _, r in zip(range(90), invented(), strict=False)]
    path.write_text("date,home,away,home_score,away_score\n" + "".join(
        ",".join(str(v) for v in r.values()) + "\n" for r in rows), encoding="utf8")
    main(str(path), "Reds", "Blues")
    said = capsys.readouterr().out
    assert "90 games, " in said and "90 games, 1 settings tried" not in said and "Reds beat Blues" in said
    with pytest.raises(SystemExit, match="not in the file: Nobody"):
        main(str(path), "Reds", "Nobody")


def test_any_sport_learns_from_lines_or_odds(monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    from statseye.any_sport import invented, read

    rows = [r for _, r in zip(range(60), invented(), strict=False)]
    assert all(g.line is None for g in read(rows))
    assert [g.line for g in read([r | {"line": "-3.5"} for r in rows[:2]] + [r | {"line": ""} for r in rows[2:4]])] == [-3.5, -3.5, None, None]
    even, ahead, level = (next(iter(read([rows[0] | dict(zip(("home_odds", "away_odds", "draw_odds"), x, strict=False)), *rows[1:]])))
                          for x in (("1.9", "1.9"), ("1.5", "2.9"), ("2.6", "2.6", "3.2")))
    assert even.line == pytest.approx(0) == pytest.approx(level.line) and 2 < ahead.line < 12 and ahead.measures is None


def test_any_sport_takes_other_pairs_of_columns_as_what_was_counted(monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    from statseye.any_sport import counted

    row = dict(date="2026-12-22", home="Reds", away="Blues", home_score="3", away_score="1", home_shots="9", away_shots="4",
               home_note="x", away_note="y", home_half="", away_half="0", home_alone="5", home_league="a", away_league="b")
    assert counted(row) == {"shots": 5.0}
    assert counted(dict(home="Reds", away="Blues", home_score="3", away_score="1")) is None


def test_any_sport_learns_what_a_game_is_played_on(tmp_path, capsys, monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    from statseye.any_sport import main

    rng, path = random.Random(4), tmp_path / "matches.csv"
    names = [f"p{i}" for i in range(12)]
    good = {(n, w): rng.gauss(0, 6) for n in names for w in ("", "clay", "grass")}
    with path.open("w") as f:
        f.write("date,home,away,home_score,away_score,neutral,on\n")
        for i in range(700):
            a, b, w = *rng.sample(names, 2), rng.choice(("clay", "grass"))
            gap = round(good[a, ""] + good[a, w] - good[b, ""] - good[b, w] + rng.gauss(0, 6)) or 1
            f.write(f"{date(2024, 1, 1) + timedelta(days=i)},{a},{b},{30 + gap},30,1,{w}\n")
    a, b = max(((x, y) for x in names for y in names if x != y), key=lambda s: good[s[0], "clay"] - good[s[1], "clay"] - good[s[0], "grass"] + good[s[1], "grass"])
    told = {}
    for on in ("clay", "grass", "sand"):
        main(str(path), a, b, "", on)
        told[on] = capsys.readouterr().out
    assert "of how sides differ goes by what they play on" in told["clay"] and "no game was on sand" in told["sand"]
    chance = {w: int(re.search(r"beat \S+: (\d+)%", told[w])[1]) for w in ("clay", "grass")}
    assert chance["clay"] > chance["grass"]


def test_any_sport_learns_from_what_is_known_and_tells_the_games_to_come(tmp_path, capsys, monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    from statseye.any_sport import main

    rng, path = random.Random(8), tmp_path / "matches.csv"
    good = {f"p{i}": rng.gauss(0, 8) for i in range(150)}
    rank = {n: i + 1 for i, n in enumerate(sorted(good, key=lambda n: -good[n]))}
    best, worst = min(rank, key=rank.get), max(rank, key=rank.get)
    with path.open("w") as f:
        f.write("date,home,away,home_score,away_score,neutral,home_known_rank,away_known_rank\n")
        for i in range(300):
            a, b = rng.sample(sorted(good), 2)
            gap = round(good[a] - good[b] + rng.gauss(0, 6)) or 1
            f.write(f"{date(2024, 1, 1) + timedelta(days=i)},{a},{b},{40 + gap},40,1,{rank[a]},{rank[b]}\n")
        f.write(f"2025-01-01,New One,New Two,,,1,{rank[best]},{rank[worst]}\n2025-01-02,New One,New Two,,,1,{rank[worst]},{rank[best]}\n")
    main(str(path))
    said = capsys.readouterr().out
    assert "known beforehand, used: rank" in said
    first, second = (int(x) for x in re.findall(r"New One beat New Two: (\d+)%", said))
    assert first > 70 and second < 30


def test_any_sport_learns_that_a_longer_contest_favours_the_better(tmp_path, capsys, monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    from statseye.any_sport import main

    rng, path = random.Random(9), tmp_path / "matches.csv"
    good = {f"p{i}": rng.gauss(0, 1) for i in range(20)}
    best, worst = max(good, key=good.get), min(good, key=good.get)
    with path.open("w") as f:
        f.write("date,home,away,home_score,away_score,neutral,long\n")
        for i in range(1500):
            a, b = rng.sample(sorted(good), 2)
            won = rng.gauss((good[a] - good[b]) * (1.2 if i % 3 == 0 else 0.6), 1) > 0
            f.write(f"{date(2022, 1, 1) + timedelta(days=i // 2)},{a},{b},{int(won)},{int(not won)},1,{int(i % 3 == 0)}\n")
        f.write(f"2024-06-01,{best},{worst},,,1,0\n2024-06-02,{best},{worst},,,1,1\n")
    main(str(path))
    said = capsys.readouterr().out
    assert float(re.search(r"widens the gap (\S+) times", said)[1]) > 1
    short, long = (int(x) for x in re.findall(rf"{best} beat {worst}: (\d+)%", said))
    assert 50 < short < long


def test_any_sport_tells_the_total_where_there_are_scores_and_not_where_only_who_won_is_told(tmp_path, capsys, monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    from statseye.any_sport import invented, main

    main()
    said = capsys.readouterr().out
    total, ours, theirs = (float(x) for x in re.search(r"together (\S+) .*Reds (\S+) and Blues (\S+)", said).groups())
    assert ours + theirs == pytest.approx(total, abs=0.11) and 150 < total < 190
    path = tmp_path / "won.csv"
    rows = [r | dict(home_score=int(r["home_score"] > r["away_score"]), away_score=int(r["home_score"] < r["away_score"])) for _, r in zip(range(90), invented(), strict=False)]
    path.write_text("date,home,away,home_score,away_score\n" + "".join(",".join(str(v) for v in r.values()) + "\n" for r in rows), encoding="utf8")
    main(str(path), "Reds", "Blues")
    said = capsys.readouterr().out
    assert "Reds beat Blues" in said and "together" not in said


def test_any_sport_learns_how_much_is_scored_from_what_else_was_counted(tmp_path, capsys, monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    from statseye.any_sport import main

    rng = random.Random(4)
    fast = {name: rng.gauss(0, 5) for name in ("Reds", "Blues", "Greens", "Golds", "Grays", "Pinks", "Tans", "Limes")}
    path = tmp_path / "games.csv"
    with path.open("w", newline="") as f:
        out = csv.writer(f)
        out.writerow(["date", "home", "away", "home_score", "away_score", "home_shots", "away_shots"])
        for i in range(700):
            home, away = rng.sample(sorted(fast), 2)
            mean = (fast[home] + fast[away]) / 2
            out.writerow([date(2023, 1, 1) + timedelta(days=i), home, away, *(round(max(0, 40 + mean + rng.gauss(0, 10))) for _ in range(2)),
                          *(round(45 + mean + rng.gauss(0, 2)) for _ in range(2))])
    main(str(path), "Reds", "Blues")
    assert "How much is scored is learned from the scores and shots" in capsys.readouterr().out


def test_any_sport_knows_the_two_of_a_new_pair(tmp_path, capsys, monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    from statseye.any_sport import main

    rng, path = random.Random(2), tmp_path / "doubles.csv"
    good = {f"P{i} Lee": rng.gauss(0, 5) for i in range(16)}
    order = sorted(good, key=good.get)
    with path.open("w") as f:
        f.write("date,home,away,home_score,away_score,neutral\n")
        for i in range(500):
            if i % 50 == 0:  # The best two never play together, nor do the worst.
                names = sorted(good)
                rng.shuffle(names)
                while any({*names[k:k + 2]} in ({*order[-2:]}, {*order[:2]}) for k in range(0, 16, 2)):
                    rng.shuffle(names)
                pairs = [names[k:k + 2] for k in range(0, 16, 2)]
            a, b = rng.sample(pairs, 2)
            gap = round(sum(good[p] for p in a) - sum(good[p] for p in b) + rng.gauss(0, 6)) or 1
            f.write(f"{date(2024, 1, 1) + timedelta(days=i)},{' / '.join(a)},{' / '.join(b)},{40 + gap},40,1\n")
    main(str(path), " / ".join(order[-2:]), " / ".join(order[:2]))
    said = capsys.readouterr().out
    assert "Each player has a strength of their own" in said and int(re.search(r"beat .*: (\d+)%", said)[1]) > 80
    with pytest.raises(SystemExit, match="not in the file: Nobody"):
        main(str(path), order[0] + " / Nobody", " / ".join(order[1:3]))


def test_any_race_reads_a_file_of_results(tmp_path, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    from statseye.any_race import invented, main

    rows = [r | {"known_grid": i % 12 + 1} for i, r in enumerate(invented())]
    path = tmp_path / "results.csv"
    with path.open("w", newline="") as f:
        out = csv.DictWriter(f, rows[0])
        out.writeheader()
        out.writerows(rows)
    main(str(path))
    told = capsys.readouterr().out
    assert "80 races of 12 who took part" in told and "Race 81" in told
    chances = re.findall(r"^  \w+ +[<>]?(\d+\.\d\d)%", told, re.MULTILINE)
    assert len(chances) == 12
    assert sum(map(float, chances)) == pytest.approx(100, abs=0.12)


def test_any_race_needs_no_file(monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    from statseye.any_race import main

    main()
    assert "chance to win" in capsys.readouterr().out


def test_results_in_a_file_are_forecast_by_command(tmp_path, capsys):
    from statseye.any_sport import invented
    from statseye.cli import main

    path = tmp_path / "games.csv"
    rows = [r for _, r in zip(range(90), invented(), strict=False)]
    path.write_text("date,home,away,home_score,away_score\n" + "".join(
        ",".join(str(v) for v in r.values()) + "\n" for r in rows), encoding="utf8")
    assert main(["sport", str(path), "Reds", "Blues"]) == 0
    assert "Reds beat Blues" in capsys.readouterr().out
    assert main(["race"]) == 0 and "chance to win" in capsys.readouterr().out
    assert main(["sport", "--help"]) == 0 and "statseye sport games.csv" in capsys.readouterr().out
    assert main(["sport", str(tmp_path / "none.csv"), "A", "B"]) == 1
    path.write_text("day,home\n1,2\n")
    assert main(["sport", str(path), "A", "B"]) == 1 and "no column" in capsys.readouterr().err
