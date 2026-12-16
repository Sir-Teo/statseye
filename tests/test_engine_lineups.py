"""Lineups followed from substitutions, checked by a second reader and by real box scores."""

import json
from itertools import islice

import pytest

pytest.importorskip("numpy")
from hypothesis import given, settings
from hypothesis import strategies as st
from test_engine_grammar import EVERY, GAME, GAPS, ROOT, STEP, T, edit
from test_engine_state import Shop

from statseye.engine import EventKey
from statseye.engine.grammar import Action
from statseye.engine.lineups import Tally, lineups
from statseye.engine.rules import BASKETBALL_RULES, TENNIS_RULES
from statseye.engine.translate import espn_basketball, espn_cast

STARTERS = {"home": ["h1", "h2"], "away": ["a1", "a2"]}
# Kind, then what it carries. A clock is seconds left in the period.
PLAYS = [
    ("period_start", dict(period=1)),
    ("score", dict(period=1, clock=700, side="home", points=2, actors=("h1",))),
    ("substitution", dict(period=1, clock=600, side="home", actors=("h3", "h1"))),
    ("score", dict(period=1, clock=500, side="away", points=3, actors=("a1",))),
    # A foul, a change between the free throws, and the shots: the first lineup's points.
    ("foul", dict(period=1, clock=400, side="away")),
    ("score", dict(period=1, clock=400, side="home", points=1, actors=("h2",), ft=True)),
    ("substitution", dict(period=1, clock=400, side="home", actors=("h1", "h2"))),
    ("substitution", dict(period=1, clock=400, side="away", actors=("a3", "a1"))),
    ("score", dict(period=1, clock=400, side="home", points=1, actors=("h2",), ft=True)),
    # A technical free throw belongs to those on the floor when it is shot.
    ("foul", dict(period=1, clock=300, side="away")),
    ("substitution", dict(period=1, clock=300, side="away", actors=("a1", "a2"))),
    ("score", dict(period=1, clock=300, side="home", points=1, actors=("h1",), tech=True)),
    ("period_end", dict(period=1, clock=0)),
    ("period_start", dict(period=2)),
    ("substitution", dict(period=2, clock=720, side="home", actors=("h2", "h3"))),
    ("score", dict(period=2, clock=100, side="away", points=2, actors=("a3",))),
    ("period_end", dict(period=2, clock=0)),
    ("period_start", dict(period=3)),
    ("score", dict(period=3, clock=300, side="home", points=2, actors=("h1",))),
    ("period_end", dict(period=3, clock=0)),
    ("period_start", dict(period=4)),
    ("score", dict(period=4, clock=10, side="away", points=2, actors=("a1",))),
    ("period_end", dict(period=4, clock=0)),
    # Level at 7: an extra period of five minutes.
    ("period_start", dict(period=5)),
    ("substitution", dict(period=5, clock=200, side="away", actors=("a2", "a3"))),
    ("score", dict(period=5, clock=100, side="home", points=3, actors=("h2",))),
    ("period_end", dict(period=5, clock=0)),
    ("end", dict(period=5)),
]


def told(plays=PLAYS, event=GAME):
    actions = []
    for i, (kind, how) in enumerate(plays):
        how = dict(how)
        detail = {}
        if how.pop("ft", False):
            detail["free_throw"] = True
        if how.pop("tech", False):
            detail |= {"free_throw": True, "technical": True}
        actions.append(
            Action(
                event=event,
                sequence=10 * (i + 1),
                kind=kind,
                available_at=T + i * STEP,
                detail=detail,
                **how,
            )
        )
    return actions


def test_lineups_follow_the_substitutions_and_keep_the_score_of_each_stint():
    game = lineups(BASKETBALL_RULES, told(), STARTERS)
    assert game.sound and game.finished and game.size == 2 and game.skipped == 0
    assert game.played == 4 * 720 + 300
    home = [(s.players, s.start, s.end, s.scored, s.conceded) for s in game.of("home")]
    assert home == [
        (("h1", "h2"), 0.0, 120.0, 2, 0),
        # Both free throws go to the pair on the floor at the foul, though one had gone off.
        (("h2", "h3"), 120.0, 320.0, 2, 3),
        (("h1", "h3"), 320.0, 720.0, 1, 0),
        (("h1", "h2"), 720.0, 3180.0, 5, 4),
    ]
    away = [(s.players, s.start, s.end, s.scored, s.conceded) for s in game.of("away")]
    assert away == [
        (("a1", "a2"), 0.0, 320.0, 3, 4),
        (("a2", "a3"), 320.0, 420.0, 0, 0),
        # The technical free throw counts against the pair on the floor when it was shot.
        (("a1", "a3"), 420.0, 2980.0, 4, 3),
        (("a1", "a2"), 2980.0, 3180.0, 0, 3),
    ]
    assert game.seconds() == {
        "a1": 320.0 + 2560.0 + 200.0,
        "a2": 320.0 + 100.0 + 200.0,
        "a3": 100.0 + 2560.0,
        "h1": 120.0 + 400.0 + 2460.0,
        "h2": 120.0 + 200.0 + 2460.0,
        "h3": 200.0 + 400.0,
    }
    assert game.plus_minus() == {"a1": -3, "a2": -4, "a3": 1, "h1": 4, "h2": 2, "h3": 0}
    # Each side's stints hold its whole score, and its players' time is the game's, twice.
    for side, final in (("home", (10, 7)), ("away", (7, 10))):
        stints = game.of(side)
        assert (sum(s.scored for s in stints), sum(s.conceded for s in stints)) == final
        assert sum(s.seconds * len(s.players) for s in stints) == 2 * game.played
    assert sum(game.plus_minus()[p] for p in game.players("home")) == 2 * (10 - 7)
    assert game.players() == ("a1", "a2", "a3", "h1", "h2", "h3")
    assert game.side("h3") == "home" and game.side("a3") == "away"
    # Who was on the floor at a time. At the instant of a change, those who came on.
    assert game.on("home", 0.0) == ("h1", "h2") and game.on("home", 119.9) == ("h1", "h2")
    assert game.on("home", 120.0) == ("h2", "h3") and game.on("away", 320.0) == ("a2", "a3")
    assert game.on("home", 720.0) == ("h1", "h2")
    assert game.on("away", 3180.0) == ("a1", "a2") and game.on("away", 3180.1) is None
    # Players together, and a side with one of them on and off the floor.
    assert game.together("h1", "h2") == Tally(120.0 + 2460.0, 7, 4)
    assert game.together("h3") == Tally(600.0, 3, 3) and game.together("h3").margin == 0
    assert game.split("h3") == {"on": Tally(600.0, 3, 3), "off": Tally(2580.0, 7, 4)}
    assert game.split("a3")["off"] == Tally(520.0, 3, 7)
    with pytest.raises(ValueError, match="of one side"):
        game.together("h1", "a1")
    with pytest.raises(ValueError, match="nobody was on the floor for neither side"):
        game.side("nobody")
    with pytest.raises(ValueError, match="name at least one player"):
        game.together()
    # Stints are listed in the order they began, and the record is plain data.
    assert json.loads(json.dumps(game.to_dict()))["stints"][0] == {
        "side": "home",
        "players": ["h1", "h2"],
        "start": 0.0,
        "end": 120.0,
        "scored": 2,
        "conceded": 0,
    }
    assert [s.start for s in game.stints] == sorted(s.start for s in game.stints)


def test_what_cannot_be_followed_is_listed_and_never_guessed():
    plays = [
        ("period_start", dict(period=1)),
        ("substitution", dict(period=1, clock=700, side="home", actors=("h3", "h9"))),
        ("substitution", dict(period=1, clock=650, side="home", actors=("h2", "h1"))),
        ("substitution", dict(period=1, clock=640, side="home", actors=("a1", "h3"))),
        ("substitution", dict(period=1, clock=600, side="away", actors=("a3",))),
        ("substitution", dict(period=1, clock=590, actors=("a3", "a1"))),
        ("score", dict(period=1, clock=500, side="away", points=2, actors=("a9",))),
        ("score", dict(period=1, clock=400, side="away", points=2)),
        ("score", dict(period=3, clock=400, side="away", points=2, actors=("a1",))),
        ("attempt", dict(period=1, clock=300, side="away", actors=("a8", "h2"))),
        ("turnover", dict(period=1, clock=200, side="home", actors=("h7",))),
        # A team turnover names nobody, and a foul may be called on the bench.
        ("turnover", dict(period=1, clock=190, side="home")),
        ("foul", dict(period=1, clock=180, side="home", actors=("h8",))),
        ("attempt", dict(period=1, clock=170, side="away", actors=("a2", "h9"))),
        ("period_end", dict(period=1, clock=0)),
    ]
    game = lineups(BASKETBALL_RULES, told(plays), STARTERS)
    assert [(f.at, f.side, f.reason) for f in game.faults] == [
        (20.0, "home", "h9 went off and was not on the floor"),
        (70.0, "home", "h2 came on and was already on the floor"),
        (80.0, "home", "a1 came on and was already on the floor"),
        (120.0, "away", "a substitution without its side or without both players"),
        (130.0, None, "a substitution without its side or without both players"),
        (220.0, "away", "a9 scored and was not on the floor"),
        (420.0, "away", "a8 shot and was not on the floor"),
        (520.0, "home", "h7 lost the ball and was not on the floor"),
    ]
    assert not game.sound and not game.finished
    # A score in a period that is not being played is passed over and counted.
    assert game.skipped == 1 and game.played == 720.0
    assert [f.sequence for f in game.faults] == [20, 30, 40, 50, 60, 70, 100, 110]
    # Each is applied as written, so the lineups after it are what the play list says.
    assert [s.players for s in game.of("home")] == [
        ("h1", "h2"),
        ("h1", "h2", "h3"),
        ("h2", "h3"),
        ("a1", "h2"),
    ]
    assert game.of("away")[0].scored == 4
    # A change made and undone at one instant leaves no stint behind. A shooter who came
    # on after the foul takes its free throws with no fault, for those on at the foul.
    quick = [
        ("period_start", dict(period=1)),
        ("substitution", dict(period=1, clock=600, side="home", actors=("h3", "h1"))),
        ("substitution", dict(period=1, clock=600, side="home", actors=("h1", "h3"))),
        ("foul", dict(period=1, clock=500, side="away")),
        ("substitution", dict(period=1, clock=500, side="home", actors=("h3", "h1"))),
        ("score", dict(period=1, clock=500, side="home", points=1, actors=("h3",), ft=True)),
        ("score", dict(period=1, clock=500, side="home", points=1, actors=("h1",), ft=True)),
        ("period_end", dict(period=1, clock=0)),
    ]
    brief = lineups(BASKETBALL_RULES, told(quick), STARTERS)
    assert brief.sound
    assert [(s.players, s.seconds, s.scored) for s in brief.of("home")] == [
        (("h1", "h2"), 120.0, 0),
        (("h1", "h2"), 100.0, 2),
        (("h2", "h3"), 500.0, 0),
    ]
    with pytest.raises(ValueError, match="a1 was on the floor for both sides"):
        game.side("a1")
    with pytest.raises(ValueError, match="home side and of the away side"):
        lineups(BASKETBALL_RULES, told(plays), {"home": ["h1"]})
    with pytest.raises(ValueError, match="same number of players"):
        lineups(BASKETBALL_RULES, told(plays), {"home": ["h1"], "away": []})
    with pytest.raises(ValueError, match="starts once, for one side"):
        lineups(BASKETBALL_RULES, told(plays), {"home": ["h1", "x"], "away": ["x", "a1"]})
    with pytest.raises(ValueError, match="starts once, for one side"):
        lineups(BASKETBALL_RULES, told(plays), {"home": ["h1", "h1"], "away": ["a2", "a1"]})
    with pytest.raises(ValueError, match="a sport of timed periods"):
        lineups(TENNIS_RULES, told(plays), STARTERS)
    with pytest.raises(ValueError, match="no actions to follow"):
        lineups(BASKETBALL_RULES, [], STARTERS)
    with pytest.raises(ValueError, match="a side is home or away"):
        game.of("left")


def test_a_reading_at_a_cutoff_is_the_game_as_it_stood_and_takes_corrections():
    actions = told()
    for n in (3, 8, 12, len(actions)):
        cutoff = actions[n - 1].available_at
        assert lineups(BASKETBALL_RULES, actions, STARTERS, cutoff=cutoff) == lineups(
            BASKETBALL_RULES, actions[:n], STARTERS
        )
    part = lineups(BASKETBALL_RULES, actions[:8], STARTERS)
    assert (part.played, part.finished) == (320.0, False)
    assert part.on("home", 320.0) == ("h1", "h3") and part.on("home", 321.0) is None
    # A correction names another player going off. The lineups follow it once it arrives.
    late = actions[-1].available_at + STEP
    fixed = edit(actions[2], actors=("h3", "h2"), revision=2, available_at=late)
    before = lineups(BASKETBALL_RULES, [*actions, fixed], STARTERS, cutoff=late - STEP)
    after = lineups(BASKETBALL_RULES, [*actions, fixed], STARTERS, cutoff=late)
    assert before == lineups(BASKETBALL_RULES, actions, STARTERS)
    assert after.of("home")[1].players == ("h1", "h3") and not after.sound
    # From the ledger, through the engine, at one instant.
    with Shop() as shop:
        engine = shop.build([a.fact("feed") for a in actions])
        event = engine.event("nba", GAME)
        assert event.lineups(STARTERS, as_of=actions[7].available_at) == part
        assert event.lineups(STARTERS, as_of=actions[-1].available_at) == lineups(
            BASKETBALL_RULES, actions, STARTERS
        )
        from statseye.engine.units import units

        seen = event.units(as_of=actions[7].available_at)
        assert seen == units(BASKETBALL_RULES, actions[:8]) and seen.check() == []


ROSTER = {"home": [f"h{n}" for n in range(1, 6)], "away": [f"a{n}" for n in range(1, 6)]}
STEPS = st.lists(
    st.tuples(
        st.sampled_from(["score", "score", "free", "tech", "foul", "sub", "sub", "sub"]),
        st.sampled_from(["home", "away"]),
        st.integers(0, 4),
        st.integers(0, 4),
        st.integers(0, 90),
    ),
    max_size=40,
)


@settings(max_examples=150, deadline=None)
@given(steps=STEPS, size=st.integers(1, 3))
def test_lineups_agree_with_a_reader_that_follows_each_player_alone(steps, size):
    """A second calculation, sharing nothing: each player's own comings and goings."""
    starters = {side: ROSTER[side][:size] for side in ("home", "away")}
    on = {side: list(starters[side]) for side in starters}
    plays = [("period_start", dict(period=1))]
    clock = 720
    moves: dict[str, list[tuple[int, bool]]] = {
        p: [(0, True)] for s in starters.values() for p in s
    }
    scores, last_foul = [], 0
    for kind, side, i, j, wait in steps:
        clock = max(clock - wait, 0)
        index = len(plays)
        if kind == "sub":
            bench = [p for p in ROSTER[side] if p not in on[side]]
            if not bench:
                continue
            enters, leaves = bench[i % len(bench)], on[side][j % len(on[side])]
            on[side][on[side].index(leaves)] = enters
            plays.append(
                ("substitution", dict(period=1, clock=clock, side=side, actors=(enters, leaves)))
            )
            moves.setdefault(enters, []).append((index, True))
            moves[leaves].append((index, False))
        elif kind == "foul":
            plays.append(("foul", dict(period=1, clock=clock, side=side)))
            last_foul = index
        else:
            points = 1 if kind != "score" else 1 + i % 3
            scorer = on[side][j % len(on[side])]
            how = dict(period=1, clock=clock, side=side, points=points)
            if kind == "score":
                when = index
                how["actors"] = (scorer,)
            elif kind == "free":
                when = last_foul
                how["ft"] = True
            else:
                when = index
                how["tech"] = True
            plays.append(("score", how))
            scores.append((when, side, points))
    plays.append(("period_end", dict(period=1, clock=0)))
    times = [0.0]
    for _, how in plays[1:]:
        times.append(max(times[-1], 720.0 - how.get("clock", 0)))
    game = lineups(BASKETBALL_RULES, told(plays), starters)
    assert game.sound and game.played == 720.0

    def present(player, index):
        """Whether a player was on the floor just after the play at an index."""
        state = False
        for at, came_on in moves.get(player, ()):
            if at <= index:
                state = came_on
        return state

    seconds, margin = {}, {}
    for player in moves:
        total = 0.0
        for index in range(1, len(plays)):
            if present(player, index - 1):
                total += times[index] - times[index - 1]
        side = "home" if player.startswith("h") else "away"
        seconds[player] = total
        margin[player] = sum(
            points if scored == side else -points
            for when, scored, points in scores
            if present(player, when)
        )
    mine = game.seconds()
    assert set(mine) <= set(seconds)
    for player in moves:
        assert mine.get(player, 0.0) == pytest.approx(seconds[player])
        assert game.plus_minus().get(player, 0) == margin[player]
    for side in ("home", "away"):
        assert sum(s.seconds * len(s.players) for s in game.of(side)) == pytest.approx(size * 720)
        assert all(len(s.players) == size for s in game.of(side))


@pytest.mark.skipif(
    not (ROOT / ".data" / "realtime" / "plays").is_dir(), reason="local NBA play archive"
)
def test_real_nba_lineups_match_the_box_scores_minutes_and_plus_minus(monkeypatch):
    from research.intermission.archive import summaries

    monkeypatch.chdir(ROOT)
    games = players = exact = 0
    off, minutes, reasons, unsound = {}, {}, {}, []
    for prefix in ("previous_", "") if EVERY else ("previous_",):
        found = summaries(prefix)
        for event, _, body in found if EVERY else islice(found, 160):
            if event in GAPS:
                continue
            cast = espn_cast(body)
            side_of = {team: side for side, team in cast["sides"].items()}
            starters = {"home": [], "away": []}
            for player in cast["players"]:
                if player["starter"]:
                    starters[side_of[player["team"]]].append(player["id"])
            key = EventKey("basketball", "nba", "all", event)
            game = lineups(BASKETBALL_RULES, espn_basketball(body, key), starters)
            games += 1
            assert game.finished and game.skipped == 0 and game.size == 5
            # Regulation and whole extra periods.
            assert game.played >= 2880 and (game.played - 2880) % 300 == 0
            sides = {t["homeAway"]: t for t in body["header"]["competitions"][0]["competitors"]}
            final = {side: int(sides[side]["score"]) for side in sides}
            assert {s: sum(x.scored for x in game.of(s)) for s in final} == final
            seconds, margin = game.seconds(), game.plus_minus()
            box = {}
            for group in body["boxscore"]["players"]:
                table = group["statistics"][0]
                columns = {name: n for n, name in enumerate(table["names"])}
                for row in table["athletes"]:
                    if row.get("stats") and row["stats"][columns["MIN"]].isdigit():
                        box[row["athlete"]["id"]] = (
                            int(row["stats"][columns["MIN"]]),
                            int(row["stats"][columns["+/-"]]),
                        )
            # Everyone with minutes in the box score was on the floor, and nobody else.
            assert set(seconds) == set(box)
            if not game.sound:
                # The play list disagrees with itself here. It is reported, not repaired,
                # and nothing more is claimed of these games.
                unsound.append(event)
                for fault in game.faults:
                    named = fault.reason[0].isdigit()
                    reason = fault.reason.split(" ", 1)[1] if named else fault.reason
                    reasons[reason] = reasons.get(reason, 0) + 1
                continue
            for side in ("home", "away"):
                # Five on the floor throughout, so each side's time is five players'.
                assert all(len(s.players) == 5 for s in game.of(side))
                total = sum(s.seconds * len(s.players) for s in game.of(side))
                assert total == pytest.approx(5 * game.played)
            for player, (played, plus) in box.items():
                players += 1
                exact += margin[player] == plus
                gap = abs(margin[player] - plus)
                off[gap] = off.get(gap, 0) + 1
                late = abs(seconds[player] / 60 - played)
                band = 0.5 if late <= 0.5001 else 1.0 if late <= 1.0001 else 9.0
                minutes[band] = minutes.get(band, 0) + 1
    # Where the play list is consistent, nearly every player is within a minute of the
    # box score, which gives whole minutes, and most within half of one.
    assert minutes[0.5] >= 0.99 * players
    assert minutes[0.5] + minutes.get(1.0, 0) >= 0.999 * players
    # Plus-minus is the same for nearly every player, and within two points for the rest
    # but a few: a change nobody recorded moves a stretch of play from one to another.
    assert exact >= 0.975 * players
    assert sum(count for gap, count in off.items() if gap <= 2) >= 0.999 * players
    assert len(unsound) <= (0.03 if EVERY else 0.05) * games
    if EVERY:
        assert (games, len(unsound), players, exact) == PINNED["counts"]
        assert off == PINNED["off"] and minutes == PINNED["minutes"]
        assert reasons == PINNED["faults"]


PINNED = {
    "counts": (1579, 44, 33393, 32704),
    "off": {0: 32704, 1: 509, 2: 153, 3: 18, 4: 6, 5: 1, 6: 2},
    "minutes": {0.5: 33297, 1.0: 89, 9.0: 7},
    "faults": {
        "went off and was not on the floor": 31,
        "came on and was already on the floor": 31,
        "scored and was not on the floor": 13,
        "lost the ball and was not on the floor": 11,
        "a substitution without its side or without both players": 10,
        "shot and was not on the floor": 10,
    },
}
"""Figures for the archive's two seasons, less the five games whose play lists do not
rebuild: games, games with faults, and for the rest the players, those whose plus-minus
is the box score's, how far off the others are, and how near each is in minutes."""
