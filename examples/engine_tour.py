"""One interface for a pregame rating forecast and a halftime score forecast.

Runs on a small synthetic soccer league in a temporary ledger. Needs NumPy.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from statseye import Fact, Ledger, Scope
from statseye.core import stamp
from statseye.engine import SOCCER, Engine, FinishLive, OnlineOutcome, draw, home, result, total
from statseye.finish import Finish
from statseye.strength import Rules

LEAGUE = Scope("soccer", "demo", "2026")
KICKOFF = datetime(2026, 2, 1, 15, tzinfo=UTC)
CLUBS = ["ajax", "boca", "celtic", "derby"]
# Halftime and full-time scores, home side first.
MATCHES = [
    ((1, 0), (2, 0)),
    ((0, 0), (1, 1)),
    ((0, 1), (0, 3)),
    ((1, 1), (2, 1)),
    ((0, 0), (0, 0)),
    ((1, 1), (1, 2)),
    ((2, 0), (3, 1)),
    ((0, 1), (1, 1)),
]


def facts():
    for i, (half, final) in enumerate(MATCHES):
        tip = KICKOFF + timedelta(days=7 * i)
        sides = [CLUBS[i % 4], CLUBS[(i + 1 + i // 4) % 4]]
        base = dict(scope=LEAGUE, event_id=f"m{i}", source="league")
        yield Fact(
            **base,
            kind="schedule",
            revision=1,
            received_at=tip - timedelta(days=3),
            value={"status": "scheduled", "starts_at": stamp(tip), "participants": sides},
        )
        yield Fact(
            **base,
            kind="game_state",
            revision=1,
            received_at=tip + timedelta(minutes=47),
            value={"elapsed": 2700, "score": dict(zip(sides, half, strict=True))},
        )
        yield Fact(
            **base,
            kind="result",
            revision=1,
            received_at=tip + timedelta(hours=2),
            effective_at=tip,
            value={"points": dict(zip(sides, final, strict=True))},
        )


def tour(folder: Path) -> dict:
    with Ledger(folder / "tour.sqlite") as db:
        db.append(facts())
        view = db.view(LEAGUE)
        until = KICKOFF + timedelta(days=60)
        ratings = OnlineOutcome.from_ledger(
            SOCCER,
            [view],
            source="league",
            lead=timedelta(minutes=30),
            rules=Rules(1.65, 0.3, 0.325),
            until=until,
        )
        # Home and away roles differ in soccer, so the table is not mirrored.
        halftime = FinishLive(SOCCER, {"halftime": Finish(limit=6, cap=2, reflect=False)})
        for i, (half, final) in enumerate(MATCHES):
            # Every second half, stamped with the time its result arrived. A forecast
            # reads only the games released by its own cutoff.
            halftime.learn(
                "halftime",
                [half[0] - half[1]],
                [final[0] - half[0]],
                [final[1] - half[1]],
                released=KICKOFF + timedelta(days=7 * i, hours=2),
            )
        engine = Engine()
        engine.register("demo", SOCCER, [ratings, halftime], view=view, source="league")

        game = engine.event("demo", "m7")
        tip = KICKOFF + timedelta(days=49)
        before = game.forecast(as_of="pregame")
        at_half = game.forecast(as_of="halftime")
        change = before.compare(at_half)
        card = engine.score("demo", [result, home.wins(), draw()])
        return {
            "moments": game.checkpoints(),
            "pregame": before.outcome(),
            "halftime": at_half.outcome(),
            "halftime score": at_half.provenance.inputs,
            "home win and three or more goals": at_half.probability(home.wins() & (total >= 3)),
            "expected goals at halftime": at_half.expected(total),
            "home win change": change.probability(home.wins()).delta,
            "five minutes before the break": game.forecast(
                tip + timedelta(minutes=42)
            ).provenance.checkpoint,
            "halftime forecast issued": stamp(at_half.provenance.as_of),
            "earlier matches behind it": at_half.provenance.references["released_games"],
            "halftime replay": [
                f"{f.provenance.event_id} {f.probability(home.wins()):.2f}"
                for f in engine.replay("demo", as_of="halftime")
            ],
            "pregame log loss": card.track()["result"]["log_loss"],
            "assumptions": at_half.explain()["assumptions"],
        }


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for key, value in tour(Path(tmp)).items():
            print(f"{key}: {value}")
