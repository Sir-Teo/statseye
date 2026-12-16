"""From one possession to the champion, and back down to the possessions. Asks no network.

    python examples/possession_to_title.py                     # invented teams, no data needed
    python examples/possession_to_title.py --archive           # a game of the local NBA archive

One game is under way. The run goes from its recorded actions to where
it stands, to the table, to who may win the title, to what winning the game
would do to that, to what the next possession would, and to one whole
season in which the team wins it all, every possession of it
written out and checked against the rules.

How a possession goes is supplied, the same for both sides, and fitted
to nothing. So this shows how the parts fit together. It says nothing
about what would have happened.
"""

import argparse
import gzip
import json
import time
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from statseye.engine.future import EventKey
from statseye.engine.grammar import Action, current
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.season import Matchup, Strengths, synthetic
from statseye.engine.season.story import Attacks, stakes, tell
from statseye.engine.trajectory import Attack, Possessions, prospects
from statseye.engine.translate import espn_basketball
from statseye.engine.units import units

ALIKE = Attack(two=0.38, three=0.12, lost=0.13)
"""What a try at scoring comes to. Supplied."""
GAME, SOURCE, TEAM = "0022500817", "401810672", "1610612760"
"""Cleveland at Oklahoma City, 22 February 2026, by the league's ID and by the source's."""


def invented():
    """Four teams with their next game in its last two minutes."""
    season = synthetic.four()
    fixture = season.remaining[0]
    event = EventKey("basketball", season.competition.key, season.competition.season, fixture.id)
    rows, sequence = [], 0

    def add(kind, period, clock=None, side=None, points=0, text=None):
        nonlocal sequence
        sequence += 1
        detail = {} if text is None else {"type": text}
        rows.append(Action(event, sequence, kind, period=period, clock=clock, side=side,
                           points=points, detail=detail))  # fmt: skip

    for period in (1, 2, 3, 4):
        add("period_start", period)
        for n in range(22 if period < 4 else 18):
            side, clock = ("home", "away")[n % 2], 700 - 32 * n
            if (n + period) % 4 < 2:
                add("score", period, clock, side, 2 + (n % 5 == 0), "Jump Shot")
            else:
                add("turnover", period, clock, side, text="Bad Pass")
        if period < 4:
            add("period_end", period, 0)
    under_way = tuple(
        replace(f, status="in_progress") if f.id == fixture.id else f for f in season.fixtures
    )
    ids = season.competition.ids
    attacks = Attacks(
        {t: replace(ALIKE, two=0.40 - 0.01 * i) for i, t in enumerate(ids)}, home=0.015
    )
    policy = attacks.policy
    return replace(season, fixtures=under_way), fixture.id, rows, attacks, policy, fixture.home


def archived(folder: Path, plays: Path, clock: float):
    """A real season as of a moment in one of its games. Nothing later is read into it."""
    from statseye.engine.season.nba import archive

    summary = json.loads(gzip.decompress((plays / f"{SOURCE}.gz").read_bytes()))
    every = current(espn_basketball(summary, EventKey("basketball", "nba", "2026", GAME)))
    end = next(
        i for i, a in enumerate(every) if a.period == 4 and a.clock is not None and a.clock < clock
    )
    recorded = every[:end]
    moment = max(a.available_at for a in recorded if a.available_at) + timedelta(seconds=1)
    season = archive(folder, 2026, as_of=moment)
    policy = lambda matchup: Possessions(ALIKE, ALIKE)  # noqa: E731
    return season, GAME, recorded, Strengths.learned(season, scale=13.0, home=2.0), policy, TEAM


def main(argv=None) -> dict:
    root = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    root.add_argument("--archive", action="store_true", help="use the local NBA archive")
    root.add_argument("--data", type=Path, default=Path(".data/nba"))
    root.add_argument("--plays", type=Path, default=Path(".data/realtime/plays"))
    root.add_argument("--clock", type=float, default=540, help="seconds left in the last period")
    root.add_argument("--draws", type=int, default=20_000)
    root.add_argument("--seed", type=int, default=42)
    args = root.parse_args(argv)
    if args.archive:
        season, fixture, recorded, provider, policy, team = archived(
            args.data, args.plays, args.clock
        )
    else:
        season, fixture, recorded, provider, policy, team = invented()
    rules, how = BASKETBALL_RULES, dict(draws=args.draws, seed=args.seed, provider=provider)
    f = season.fixture(fixture)
    name = lambda t: season.competition.team(t).name  # noqa: E731

    plays = policy(Matchup(f.home, f.away, f.stage, f.neutral))
    now = plays.begin(rules, recorded)
    so_far = units(rules, recorded)
    print(f"1. The game under way, from {len(recorded)} recorded actions")
    print(f"   {name(f.away)} {now.away}, {name(f.home)} {now.home}, {now.clock:.0f} seconds left "
          f"in period {now.period}. Ball: {now.possession or 'not said'}")  # fmt: skip
    print(f"   {len(so_far.level('possession'))} possessions. Accounts that do not balance: "
          f"{len(so_far.check())}")  # fmt: skip
    law = plays.law(now)
    print(f"   {name(f.home)} win from here: {law.wins():.4f}, by supplied chances")

    print(f"\n2. The season around it, as of {season.cutoff}")
    print("   " + str(season.audit()).replace("\n", "\n   "))
    print("   " + str(season.standings()).replace("\n", "\n   "))

    began = time.perf_counter()
    future = season.simulate(live={fixture: law}, **how)
    took = time.perf_counter() - began
    again = season.simulate(live={fixture: law}, workers=3, batch=997, **how)
    odds = future.championship_odds()
    print(f"\n3. Who wins the title, in {future.draws:,} seasons ({took:.1f} s)")
    for t, chance in list(odds.items())[:6]:
        print(f"   {name(t):24} {chance}")
    print(f"   all teams together {sum(c.probability for c in odds.values()):.6f}, and the same "
          f"again in other batches: {again.championship_odds() == odds}")  # fmt: skip

    title = lambda future: future.team(team).champion  # noqa: E731
    rival = f.away if team == f.home else f.home
    won, lost = (
        season.scenario(force={fixture: side}).simulate(live={fixture: law}, **how)
        for side in (team, rival)
    )
    change = lost.compare(won).probability(title(won))
    print(f"\n4. {name(team)}'s title with this game lost and won, and the same luck in all others")
    print(f"   {change.before:.4f} and {change.after:.4f}: {change.delta:+.4f} "
          f"(error {change.standard_error:.4f})")  # fmt: skip

    nexts = prospects(rules, plays, now, recorded[-1])
    endings = {"as it stands": plays.law(now, recorded[-1]), **{p.label: p.law for p in nexts}}
    held = stakes(season, fixture, endings, title, **how)
    chance = {p.label: p.chance for p in nexts}
    print("\n5. What the next thing to happen does to it")
    print(f"   {'':16}{'chance':>8}{'game':>9}{'title':>9}{'change':>10}{'error':>9}"
          f"{'through the winner':>21}{'error':>9}")  # fmt: skip
    way, rows = 1 if team == f.home else -1, []
    for s in held:
        # A game matters by who wins it, and beyond that only where margins break a tie. Its
        # chance times what winning is worth is therefore near, and far less noisy.
        moved = way * (s.wins - held[0].wins)
        rows.append((s.name, moved * change.delta, abs(moved) * change.standard_error))
        print(f"   {s.name:16}{chance.get(s.name, 1):8.3f}{s.wins:9.4f}{s.probability:9.4f}"
              f"{s.change.delta:+10.4f}{s.change.standard_error:9.4f}"
              f"{rows[-1][1]:+21.5f}{rows[-1][2]:9.5f}")  # fmt: skip
    mean = sum(chance[s.name] * s.wins for s in held[1:])
    print(f"   the game's chance after each, weighted: {mean:.4f}")

    path = future.path(future.first_draw(title(future)))
    began = time.perf_counter()
    story = tell(path, None if hasattr(provider, "policy") else policy,
                 recorded={fixture: recorded})  # fmt: skip
    told = sum(len(g.trajectory.simulated) for g in story.games)
    wrong = story.check()
    print(f"\n6. Season {path.draw}, in which {name(path.champion)} win the title")
    print(f"   {len(story.games)} games and {told:,} invented actions "
          f"({time.perf_counter() - began:.1f} s)")  # fmt: skip
    game = story.game(fixture)
    print(f"   The game under way ends {game.state.away}-{game.state.home}. What came next:")
    for step in game.steps()[:4]:
        print(f"     {step.label:18} {step.before:.3f} to {step.after:.3f}")
    last = story.games[-1]
    print(f"   {last.slot}: {name(last.away)} {last.trajectory.state.away}, "
          f"{name(last.home)} {last.trajectory.state.home}")  # fmt: skip
    print(f"   Played again from the actions alone, the table, bracket and champion differ in: "
          f"{wrong or 'nothing'}")  # fmt: skip
    if not story.coherent:
        print("   The season's own chances said who won. The possessions say how it may have gone.")
    print(f"\nsnapshot {season.id[:16]}  simulation {future.id[:16]}  story {story.id[:16]}")
    return {
        "snapshot": season.id, "simulation": future.id, "story": story.id, "wrong": wrong,
        "champion": path.champion, "team": team, "stakes": held, "weighted": mean,
        "total": sum(c.probability for c in odds.values()), "swing": change.delta,
        "through": rows, "now": law.wins(), "same": again.championship_odds() == odds,
    }  # fmt: skip


if __name__ == "__main__":
    main()
