"""A season's projection followed through one night, kept, and looked back on. Asks no network.

    python examples/projection_timeline.py                          # invented, no data needed
    python examples/projection_timeline.py --followed FOLDER        # a real game a follower kept

The season is invented either way, and so is every chance. One game of
it is under way. Its actions go into a ledger with the times they
arrived, and the projection is made again as they do: from the actions
to where the game stands, to how it may end, to the season and the title.

With ``--followed`` the actions are those of a real game, taken again
from the answers a follower kept that night, with the times it received
them. The two sides are given the names of invented teams.

Everything is written to a temporary folder unless ``--out`` names one.
"""

import argparse
import json
import tempfile
import time
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from statseye import Ledger
from statseye.core import Fact, Scope, stamp
from statseye.engine.follow import Follower, polls, retake
from statseye.engine.grammar import Action
from statseye.engine.intake import Intake
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.season import synthetic
from statseye.engine.season.story import Attacks
from statseye.engine.season.timeline import Projector, Records, Source, Store
from statseye.engine.trajectory import Attack
from statseye.engine.translate import espn_basketball, espn_board

GAME = "401910115"
"""San Antonio at Cleveland, 15 December 2026, by the source's ID."""


def listed(ledger, season, scope, shift, names):
    """Put the schedule and results of an invented season into a ledger, as a source would."""
    known = season.cutoff + shift - timedelta(days=30)
    facts = []
    for f in season.fixtures:
        starts, id = f.starts + shift, names.get(f.id, f.id)
        said = dict(scope=scope, event_id=id, source="espn", basis="recorded", revision=1)
        facts.append(
            Fact(**said, kind="schedule", received_at=known, value={
                "participants": list(f.sides), "starts_at": stamp(starts), "status": "scheduled",
            })
        )  # fmt: skip
        if f.result is not None:
            facts.append(
                Fact(**said, kind="result", received_at=starts + timedelta(hours=3), value={
                    "score": {f.home: f.result.home, f.away: f.result.away},
                })
            )  # fmt: skip
    ledger.append(facts)


def invented(plays, event, starts):
    """A close game in eight answers, with one basket corrected and a quarter of an hour's
    silence. Returns when each answer arrived."""
    rows, number = [], 0

    def add(kind, period, clock=None, side=None, points=0, text=None):
        nonlocal number
        number += 1
        rows.append(
            Action(event, number, kind, period=period, clock=clock, side=side, points=points,
                   detail={} if text is None else {"type": text}, key=f"p{number}")
        )  # fmt: skip

    for period in (1, 2, 3, 4):
        add("period_start", period)
        for n in range(22):
            side, clock = ("home", "away")[n % 2], 700 - 32 * n
            if (n + period) % 4 < 2:
                add("score", period, clock, side, 2 + (n % 5 == 0), "Jump Shot")
            else:
                add("turnover", period, clock, side, text="Bad Pass")
        add("period_end", period, 0)
    three = next(a for a in rows if a.points == 3)
    intake, times = Intake(plays, Scope(*event[:3]), "espn"), []
    for n, share in enumerate((0.1, 0.25, 0.4, 0.55, 0.7, 0.85, 0.95)):
        shown = rows[: int(len(rows) * share)]
        if n >= 4:
            # The source takes a three back to two, long after it was counted.
            shown = [replace(a, points=2) if a == three else a for a in shown]
        at = starts + timedelta(minutes=12 + 18 * n)
        intake.take(event.event_id, shown, received=at)
        times.append(at)
    return [*times[:3], times[2] + timedelta(minutes=15), *times[3:]]


def followed(plays, folder, event):
    """The kept answers of a real night, taken again. Returns when some of them arrived."""
    follower = Follower(
        Intake(plays, Scope(*event[:3]), "espn"),
        lambda answer, key: espn_basketball(answer, key, keys=True),
        board=espn_board,
    )
    taken = retake(folder, follower, events=[event.event_id])
    changed = [p.received for p in taken if p.taken is not None and p.taken.changed]
    return changed


def main(argv=None) -> dict:
    root = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    root.add_argument("--followed", type=Path, metavar="FOLDER", help="a follower's kept answers")
    root.add_argument("--every", type=int, default=10, help="use one answer in so many (10)")
    root.add_argument("--draws", type=int, default=20_000)
    root.add_argument("--out", type=Path, help="keep the projections and ledgers in this folder")
    args = root.parse_args(argv)
    with tempfile.TemporaryDirectory() as temporary:
        return _run(args, args.out or Path(temporary))


def _run(args, folder: Path) -> dict:
    from statseye.engine.future import EventKey

    folder.mkdir(parents=True, exist_ok=True)
    rules = synthetic.four().competition
    season, scope = synthetic.four(), Scope("basketball", "nba", "2027")
    first = season.remaining[0]
    event = EventKey(*(scope.sport, scope.competition, scope.season), GAME)
    ids = rules.ids
    provider = Attacks(
        {t: Attack(two=0.39 - 0.01 * i, three=0.12, lost=0.13) for i, t in enumerate(ids)},
        home=0.015, note="supplied, and fitted to nothing",
    )  # fmt: skip
    with Ledger(folder / "season.sqlite") as games, Ledger(folder / "plays.sqlite") as plays:
        shift = timedelta(0)
        if args.followed:
            asked = min(p["asked"] for p in polls(args.followed, GAME))
            begun = _time(asked) - timedelta(minutes=95)
            shift = begun - first.starts
        listed(games, season, scope, shift, {first.id: GAME})
        if args.followed:
            changed = followed(plays, args.followed, event)
            times = [*changed[:: args.every], changed[-1]] if changed[-1] else changed
            times = list(dict.fromkeys(times))
        else:
            times = invented(plays, event, first.starts + shift)
        records = Records(
            rules, [Source(games, scope, "espn", rules=BASKETBALL_RULES, plays=plays)]
        )
        store = Store(folder / "projections")
        projector = Projector(records, provider, draws=args.draws, seed=42, store=store)

        print("1. The night, projected again as its actions arrived")
        print("   time      score    home side wins   "
              f"{rules.team(first.home).name} title   played again   seconds")  # fmt: skip
        for at in [times[0] - timedelta(hours=3), *times]:
            p = projector.at(at)
            game = p.record["live"].get(GAME)
            score = f"{game['away']:>3}-{game['home']:<3}" if game else "       "
            chance = f"{game['chance']:8.1%}" if game else "        "
            told = p.chance(first.home)
            again = f"{p.reuse.seasons / p.reuse.draws:10.1%}" if p.reuse else ""
            print(f"   {at:%H:%M:%S}  {score}  {chance}       "
                  + (f"{told:8.2%}" if told is not None else "    none")
                  + f"      {again}    {sum(p.cost.values()):6.2f}"
                  + "".join(f"\n             {f.kind}: {f.why}" for f in p.flags))  # fmt: skip

        print("\n2. What was corrected since, and which projections rest on it")
        causes = [c for told in projector.corrected.values() for c in told.causes]
        for cause in dict.fromkeys(causes):
            n = causes.count(cause)
            print(f"   {cause.why}: {n} projections, marked and left as they were")
        if not projector.corrected:
            print("   nothing")

        print("\n3. Why the title chance moved, from the first that still stands to the last")
        told = projector.explain(first.home, since=projector.projections[0].at)
        print("   " + str(told).replace("\n", "\n   "))
        if projector.corrected:
            print("   And with everything corrected since put right at both ends")
            right = projector.explain(first.home, since=projector.projections[0].at, corrected=True)
            print("   " + str(right).replace("\n", "\n   "))

        print("\n4. Opened again from disk, as after a restart")
        clock = time.perf_counter()
        again = Projector(records, provider, draws=args.draws, seed=42, store=store)
        last = again.future(again.projections[-1])
        same = last.id == projector.projections[-1].record["simulation"]
        print(f"   {len(again.projections)} projections, the last with the same seasons: {same} "
              f"({time.perf_counter() - clock:.2f} s)")  # fmt: skip

        print("\n5. The night replayed from the same records, with nothing kept of the first time")
        fresh = Projector(records, provider, draws=args.draws, seed=42)
        for p in projector.projections:
            fresh.at(p.at, watermarks=p.record["watermarks"])
        one, two = ([p.id for p in x.projections] for x in (projector, fresh))
        print(f"   every projection has the same ID: {one == two}")
        size = sum(f.stat().st_size for f in (folder / "projections").rglob("*") if f.is_file())
        print(f"   kept on disk: {size / 1e6:.1f} MB for {len(one)} projections")
        return {"ids": one, "same": one == two, "corrected": {k: c.to_dict() for k, c in projector.corrected.items()},
                "history": [p._asdict() for p in projector.history(first.home)],
                "explained": json.loads(json.dumps(told.to_dict()))}  # fmt: skip


def _time(text):
    from datetime import datetime

    return datetime.fromisoformat(text.replace("Z", "+00:00"))


if __name__ == "__main__":
    main()
