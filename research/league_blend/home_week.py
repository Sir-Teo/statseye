"""Basketball home teams and the previous week. See home_week.md."""

import argparse
from collections import defaultdict, deque
from math import exp, fsum
from pathlib import Path

from statseye import any_sport
from statseye.adaptive import Chances
from statseye.league_blend import _clip

from . import surprises, switches
from .favorites import check_control
from .sports import VERSIONS

Baseline = VERSIONS["v25"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.week = defaultdict(deque) if sport == "basketball" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.week is None:
            return
        for g in games:
            c = g.contest
            home, away = any_sport.names(c)
            for name, margin in ((home, g.margin), (away, -g.margin)):
                rows = self.week[name]
                while rows and c.at - rows[0][0] > 7 * any_sport.DAY:
                    rows.popleft()
                rows.append((c.at, c.season, margin))

    def components(self, game):
        q, a, old = super().components(game)
        if self.week is None or game.neutral or not self._adaptive._scale:
            return q, a, old
        home, away = any_sport.names(game)
        gap = self._adaptive.days_since(away, game)
        if gap is None or not 0 < gap <= 9:
            return q, a, old
        signal = fsum(
            _clip(margin / self._adaptive._scale, 2)
            for at, season, margin in self.week.get(home, ())
            if season == game.season and 0 < game.at - at <= 7 * any_sport.DAY
        )
        if not signal:
            return q, a, old
        shift = _clip(0.01 * signal, 0.10)
        win = old.home / (old.home + old.away * exp(-shift))
        return q, a, Chances((1 - old.draw) * win, old.draw, (1 - old.draw) * (1 - win))


def pick_changes(rows, samples):
    changes = {}
    for mode in ("restart", "continuous"):
        selected = [r for r in rows[1:] if r[0] in samples and r[1] == mode]
        if sorted(r[0] for r in selected) != sorted(samples):
            raise ValueError("Missing or repeated basketball sample")
        changes[mode] = fsum(float(r[9]) for r in selected)
    return changes


def verify_switches(archive, changes):
    expected = [r for r in archive[1:] if not r[0].endswith("-swing")]
    observed = [["basketball" if r[0] == "pooled" else r[0], *r[1:10]] for r in changes[1:]]
    if expected != observed:
        raise ValueError("Pick counts or scores differ between basketball replays")


def main():
    run(__file__, __doc__, (Baseline, Trial), "v25", 0.10, expected=False)


def run(
    source,
    description,
    models,
    version,
    cap,
    *,
    expected,
    openings=None,
    control="surprises.csv",
    affected_tolerance=0.0,
):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--archive", action="store_true")
    mode.add_argument("--switches", action="store_true")
    mode.add_argument("--check", action="store_true")
    if openings:
        mode.add_argument("--openings", action="store_true", help="Check shorter archive windows")
    args = parser.parse_args()
    path = Path(source)
    if openings and args.openings:
        openings().check(path.with_name(f"{path.stem}-openings.csv"))
        return
    if args.switches or args.check:
        changes = switches.by_history(
            args.workers, models=models, expected_label="expected_net_at_trial"
        )
        if args.check:
            changes.check(path.with_name(f"{path.stem}-switches.csv"))
        else:
            for row in changes.rows:
                print(",".join(row))
            return
    if args.archive or args.check:
        wide, archive_decisions = surprises.by_history(args.workers, models, [(version, 3)])
        archive_picks = pick_changes(wide.rows, ("basketball",))
        print("Archive comparisons", archive_decisions, "net picks", archive_picks)
        if args.check:
            wide.check(path.with_name(f"{path.stem}-archive.csv"))
            verify_switches(wide.rows, changes.rows)
        else:
            for row in wide.rows:
                print(",".join(row))
            return
    results, decisions = surprises.run_samples(
        args.workers, args.development, models, cap, affected_tolerance=affected_tolerance
    )
    if not args.development:
        check_control(results.rows, control)
    picks = pick_changes(results.rows, ("nba_recent", "nba" if args.development else "transfer"))
    print("Required comparisons", decisions, "net picks", picks)
    if args.check:
        results.check(source)
        if passed(decisions, picks, archive_decisions, archive_picks) != expected:
            parser.exit(1, "Unexpected basketball result\n")
        print("Confirmed joint probability and pick decision", expected)
    else:
        for row in results.rows:
            print(",".join(row))


def passed(decisions, picks, archive_decisions, archive_picks):
    return (
        decisions == [True] * 4
        and archive_decisions == [True] * 2
        and min(picks.values()) > 0
        and min(archive_picks.values()) >= 0
    )


if __name__ == "__main__":
    main()
