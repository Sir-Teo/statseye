"""The same past games replayed many times over, each time with other settings.

``adapt.fit`` asks one thing of a replay: the summed loss of who won. What happens when, who is
new and how many days go by are alike whatever the settings, so they are worked out once. Only
games of one named part a side, with a score and at most a ``Box``, can be told this way. For others
``plan`` gives nothing, and :func:`statseye.adapt.replay` is used. Both give the same numbers. So does
the compiled loop of :mod:`statseye._fast`, which is used where somebody has built it.

``Parts`` does it for sides of several parts, competitions beside each other and all that is known of
people. Who was seen how often, and what they did, is alike whatever the settings, too.
"""

from collections.abc import Sequence
from copy import copy
from math import erf, exp, log, sqrt
from threading import Lock

import numpy as np

from . import _fast
from .skill import BATCH, BEND, DAY, FACTOR, HOME, Settings, Skill

HALF = sqrt(0.5)
TURN, ASK, LEARN = range(3)


def plan(games: Sequence, about: str = "") -> "Rerun | None":
    """What does not hang on the settings, or None where a game has more than two names and a score.
    With ``about`` only games of that competition count, or teach how wide a draw is."""
    for g in games:
        c = g.contest
        if c.factors or c.long or len(c.home) != 1 or len(c.away) != 1:
            return None
        (h, x), (a, y) = *c.home.items(), *c.away.items()
        if h == a or x != 1 or y != 1 or not (h.startswith("team:") and a.startswith("team:")):
            return None
        if not g.ready > c.at:
            return None
    return Rerun(games, about)


def _lines(games: Sequence) -> np.ndarray:
    """The closing line of each game, and not a number where there is none."""
    return np.array([np.nan if g is None or g.line is None else g.line for g in games], float)


def _with(s: Settings, shown: np.ndarray, noise: np.ndarray, lines: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """What each game showed and the noise in it, squared, with its closing line taken in as well."""
    has = np.isfinite(lines)
    if not s.line or not has.any():
        return shown, noise
    with np.errstate(divide="ignore", invalid="ignore"):  # Without noise nothing can be told, and that is said later.
        info = 1 / noise + has / s.line**2
        return (shown / noise + np.where(has, lines, 0.0) / s.scale / s.line**2) / info, 1 / info


class Shown:
    """What each game showed of its sides: its margin, its other numbers and its closing line as one."""

    def __init__(self, games: Sequence):
        self.games, self.held = games, {}
        self.margins, self.lines = np.array([g.margin for g in games], float), _lines(games)

    def table(self, names: tuple[str, ...]) -> np.ndarray:
        """These numbers of every game, and not a number where one is missing."""
        if names not in self.held:
            self.held[names] = np.array([[(g.measures or {}).get(n, np.nan) for n in names] for g in self.games], float)
        return self.held[names]

    def read(self, s: Settings, own: np.ndarray | float = 1.0) -> tuple[np.ndarray, np.ndarray]:
        """That of every game, with the noise squared. ``own`` is by how much the noise of each is larger."""
        alone = s.cap * np.tanh(self.margins / s.scale / s.cap)
        noise = np.full(len(alone), s.noise) * own
        if s.box:
            worth, usual = np.array(list(s.box.worth.values())).T
            both = s.box.margin * alone + (BEND * np.tanh(self.table(tuple(s.box.worth)) / usual / BEND)) @ worth
            full = np.isfinite(both)
            alone, noise = np.where(full, both, alone), np.where(full, noise, s.box.alone * own)
        return _with(s, alone, noise**2, self.lines)


class Rerun:
    def __init__(self, games: Sequence, about: str = ""):
        asked = sorted(games, key=lambda g: (g.contest.at, g.contest.event))
        done = sorted(asked, key=lambda g: (g.ready, g.contest.event))
        self.games, self.steps, index = len(asked), [], {}
        self.asked, self.flat, self.what, place = asked, None, Shown(asked), {id(g): i for i, g in enumerate(asked)}
        now = season = began = None
        seasons = set()
        days, cursor = 0.0, 0

        def move(to, year):
            nonlocal now, season, began, days
            if season is None:
                began = to
            elif year not in seasons:
                self.steps.append((TURN, days))
                days, now = 0.0, to
            season = year
            seasons.add(year)
            if now is not None and to > now:
                days += (to - now) / DAY
            now = to if now is None else max(now, to)

        def step(what, g):
            nonlocal days
            h, a = (next(iter(side)) for side in (g.contest.home, g.contest.away))
            late = len(seasons) > 1 or now - began > 90 * DAY
            i, j = index.get(h, -1), index.get(a, -1)
            if what == LEARN:
                for name in (h, a):
                    index.setdefault(name, 1 + len(index))
            self.steps.append((what, days, i, j, not g.contest.neutral, late, g.margin, index.get(h), index.get(a),
                               not about or g.contest.where == about, place[id(g)]))
            days = 0.0

        for g in asked:
            while cursor < len(done) and done[cursor].ready <= g.contest.at:
                r = done[cursor]
                cursor += 1
                if season is None or r.contest.season == season or r.contest.at > now:
                    move(r.contest.at, r.contest.season)
                step(LEARN, r)
            if now is None or g.contest.at > now or g.contest.season != season:
                move(g.contest.at, g.contest.season)
            step(ASK, g)
        # What comes out after the last question changes no answer.
        self.size = 1 + len(index)

    def shown(self, s: Settings) -> tuple[np.ndarray, np.ndarray]:
        """What every game showed, in order of time, with the noise squared."""
        return self.what.read(s)

    def _fast(self, s: Settings, shown, noise, skip: int, gaps: list[float] | None, price) -> float:
        """:meth:`loss` as compiled."""
        if self.flat is None:
            rows = [(t[0], *t[2:6], t[7] or 0, t[8] or 0, *t[9:]) if t[0] != TURN else (TURN,) + (0,) * 8 for t in self.steps]
            self.flat = (np.array(rows, np.int32), np.array([t[1] for t in self.steps], float),
                         np.array([0.0 if t[0] == TURN else t[6] for t in self.steps], float))
        steps, days, margins = self.flat
        k, told = s.kinds["team"], np.empty(self.games if gaps is not None else 0)
        told[:] = np.nan
        own = np.array([s.home, s.home_sd, s.home_drift, k.sd, k.drift, k.carry, k.new, k.meet, s.out, s.band,
                        *(s.ends or (0.0,) * 4)], float)
        total = _fast.kernel(len(steps), steps.ctypes.data, days.ctypes.data, margins.ctypes.data, shown.ctypes.data,
                             noise.ctypes.data, self.size, own.ctypes.data, skip, told.ctypes.data if gaps is not None else None,
                             None if price is None else price.ctypes.data)
        if total < 0:
            raise MemoryError("no room for so many sides")
        if total != total:
            raise ValueError("no filter can have these settings")
        if gaps is not None:
            gaps += told[~np.isnan(told)].tolist()
        return total

    def loss(self, s: Settings, skip: int = 0, gaps: list[float] | None = None,
             price: np.ndarray | None = None) -> float:
        """The summed loss of who won, over all games but the first ``skip``. The gap that was
        expected in each of these is put into ``gaps``, in scales. It does not count who was seen.
        ``price`` has a row for each game in order of time: the chances of a loss, a level end and a win
        to be told instead of what came, or -1 for all three where there are none."""
        if s.people or s.elsewhere or s.sides:
            raise ValueError("this way counts neither people nor sides")
        k = s.kinds["team"]
        size, wide = self.size, k.sd**2
        shown, noise = self.shown(s)
        if _fast.kernel:
            return self._fast(s, shown, noise, skip, gaps, price)
        shown, noise = shown.tolist(), noise.tolist()
        mean = np.zeros(size)
        cov = np.zeros((size, size))
        # Updates held back: the covariance is ``cov`` less ``held`` times itself turned over.
        held = np.zeros((size, BATCH))
        mean[0], cov[0, 0] = s.home, s.home_sd**2
        drift, home_drift = k.drift**2, s.home_drift**2
        n, m, asked, total = 1, 0, 0, 0.0
        # What days have added to each side's own variance, and to the home edge's, not yet put in.
        grown = grown_home = 0.0
        teller = Skill(s)  # It only tells chances, and learns how wide a draw is.
        for step in self.steps:
            days = step[1]
            if days:
                grown += drift * days
                grown_home += home_drift * days
            if step[0] == TURN:
                live = cov[:n, :n]
                live -= held[:n, :m] @ held[:n, :m].T
                m = 0
                live[1:, 1:] *= k.carry**2
                live[0, 1:] *= k.carry
                live[1:, 0] *= k.carry
                at = np.arange(1, n)
                live[at, at] += k.carry**2 * grown + (1 - k.carry**2) * wide
                live[0, 0] += grown_home
                mean[1:n] *= k.carry
                grown = grown_home = 0.0
                continue
            what, _, i, j, home, late, margin, hi, aj, mine, game = step
            if what == ASK:
                asked += 1
                if asked <= skip or not mine:
                    continue
            elif i < 0 or j < 0:
                # Read before either is set. Two that are both new say nothing of each other.
                level = mean.item(j) if j >= 0 else mean.item(i) if i >= 0 else 0.0
                for new, at in ((i, hi), (j, aj)):
                    if new < 0:
                        mean[at] = (k.new if late else 0.0) + k.meet * level
                        cov[at, at] = wide - grown
                        n += 1
                i, j = hi, aj
            if i >= 0 and j >= 0:
                gap = mean.item(i) - mean.item(j)
                var = cov.item(i, i) + cov.item(j, j) - 2 * cov.item(i, j) + 2 * grown
                if home:
                    gap += mean.item(0)
                    var += cov.item(0, 0) + grown_home + 2 * (cov.item(i, 0) - cov.item(j, 0))
                if m:
                    way = held[i, :m] - held[j, :m]
                    if home:
                        way += held[0, :m]
                    var -= float(way @ way)
            else:  # Asked of a side nobody has met.
                level = mean.item(j) if j >= 0 else mean.item(i) if i >= 0 else 0.0
                start = (k.new if late else 0.0) + k.meet * level
                gap, var, way = 0.0, 0.0, np.zeros(m)
                for x, at in ((1, i), (-1, j)):
                    if at < 0:
                        gap += x * start
                        var += wide
                    else:
                        gap += x * mean.item(at)
                        var += cov.item(at, at) + grown
                        way += x * held[at, :m]
                        if home:
                            var += 2 * x * cov.item(at, 0)
                if home:
                    gap += mean.item(0)
                    var += cov.item(0, 0) + grown_home
                    way += held[0, :m]
                var -= float(way @ way)
            if what == ASK:
                if gaps is not None:
                    gaps.append(gap)
                q = price[game] if price is not None and price[game][0] >= 0 else None
                if s.band:
                    p = teller._three(gap, max(var, 0.0), teller._ends)
                    if q is not None:
                        total -= sum(float(x) * log(y) for x, y in zip(q, p, strict=True))
                        continue
                    total -= log(p[2 if margin > 0 else 0 if margin < 0 else 1])
                    continue
                out = s.out * exp(teller._ends[1])
                up = 0.5 * (1 + erf(gap / sqrt(out**2 + max(var, 0.0)) * HALF))
                up, down = max(1e-9, up), max(1e-9, 1 - up)
                if q is not None:
                    total -= float(q[0] + q[1] / 2) * log(down / (up + down)) + float(q[2] + q[1] / 2) * log(up / (up + down))
                elif margin:
                    total -= log((up if margin > 0 else down) / (up + down))
                else:
                    total -= (log(up / (up + down)) + log(down / (up + down))) / 2
                continue
            if s.ends and mine and (s.band or margin):
                teller._learn_ends(gap, max(var, 0.0), margin)
            col = cov[i, :n] - cov[j, :n]
            if home:
                col += cov[0, :n]
                col[0] += grown_home
            col[i] += grown
            col[j] -= grown
            if m:
                col -= held[:n, :m] @ way
            seen = var + noise[game]
            mean[:n] += col * ((shown[game] - gap) / seen)
            held[:n, m] = col / sqrt(seen)
            held[n:, m] = 0
            m += 1
            if m == BATCH:
                cov[:n, :n] -= held[:n] @ held[:n].T
                m = 0
        return total


class Parts:
    """Replays of the same games with ``statseye_parts``, for settings that are ``about`` one competition."""

    def __init__(self, games: Sequence, about: str):
        self.about, self.held, self.one = about, {}, Lock()
        self.games = sorted(games, key=lambda g: (g.contest.at, g.contest.event))
        self.asked = [g for g in self.games if not about or g.contest.where == about]
        self.what, self.place = Shown(self.games), {id(g): i for i, g in enumerate(self.games)}

    def moved(self, margins: np.ndarray) -> "Parts":
        """The same games with other margins, in order of time. All that was worked out of them is kept."""
        out = copy(self)
        out.what = copy(self.what)
        out.what.margins = margins
        return out

    def can(self, s: Settings) -> bool:
        """Whether this way counts all there is to count."""
        return bool(_fast.parts) and s.about == self.about and not s.measures and not s.each and all(
            g.ready > g.contest.at and all(w > 0 for side in (g.contest.home, g.contest.away) for w in side.values()) for g in self.games)

    @property
    def size(self) -> int:
        """How many parts there are."""
        return len({p for g in self.games for side in (g.contest.home, g.contest.away) for p in side})

    def loss(self, s: Settings, skip: int = 0, gaps: list[float] | None = None, price: np.ndarray | None = None) -> float:
        """As :meth:`Rerun.loss`."""
        seen = None if gaps is None else np.empty((len(self.asked), 2))
        told = self.told(s, price, seen)
        if gaps is not None:
            gaps += seen[skip:, 0].tolist()
        return float(told[skip:].sum())

    def _rows(self, s: Settings) -> tuple:
        """Every step with its parts, their weights and what kind each is of. The filter itself says what these
        are. It is not asked how strong anybody is, and so is left without its sums."""
        model, about = Skill(s), self.about
        index, kinds, steps, parts, games = {HOME: 0}, {HOME: 0}, [], [], []
        known, days, done, cursor = False, 0.0, sorted(self.games, key=lambda g: (g.ready, g.contest.event)), 0

        def move(at, season):
            nonlocal days, known
            if model.season is None:
                model.first, model.began = season, at
            elif season not in model.seasons:
                steps.append((TURN, days, 0, len(parts), 0))
                days, model.at = 0.0, at
            model.season = season
            model.seasons.add(season)
            if model.at is not None and at > model.at:
                days += (at - model.at) / DAY
            model.at = at if model.at is None else max(model.at, at)
            known = len(model.seasons) > 1 or model.at - model.began > 90 * DAY

        def step(what, g):
            nonlocal days
            names, weights = model._design(g.contest)
            steps.append((what, days, known, len(parts), not about or g.contest.where == about))
            days = 0.0
            games.append(g)
            for name, weight in zip(names, weights.tolist(), strict=True):
                sort = name if name == HOME or name.startswith(FACTOR) else name.split(":", 1)[0] + ":"
                if what == LEARN:
                    index.setdefault(name, len(index))
                parts.append((index.get(name, -1), kinds.setdefault(sort, len(kinds)), weight))

        for g in self.asked:
            while cursor < len(done) and done[cursor].ready <= g.contest.at:
                r = done[cursor]
                cursor += 1
                other = bool(about) and r.contest.where != about
                if s.apart or not other:
                    if model.season is None or r.contest.season == model.season or r.contest.at > model.at:
                        move(r.contest.at, r.contest.season)
                    step(LEARN, r)
                    if not other:
                        model._meet(r.contest)
                        model._do(r.did)
                        continue
                model._meet(r.contest)
            if model.at is None or g.contest.at > model.at or g.contest.season != model.season:
                move(g.contest.at, g.contest.season)
            step(ASK, g)
        what, days_, late, begins, mine = zip(*steps, strict=True)
        ids, sorts, weights = zip(*parts, strict=True)
        at = iter(games)
        came = np.array([-1 if w == TURN else self.place[id(next(at))] for w in what])
        flat = [np.array(x, t) for x, t in ((what, np.int32), (days_, float), (late, np.int32), ((*begins, len(parts)), np.int32), (ids, np.int32),
                                          (sorts, np.int32), (weights, float), (mine, np.int32))]
        return *flat, came, len(index), list(kinds)

    def told(self, s: Settings, price: np.ndarray | None = None, seen: np.ndarray | None = None) -> np.ndarray:
        """The loss of who won in every game that is asked about, in order of time, or with ``price`` as in
        :meth:`Rerun.loss` that to be expected. What each was expected to be, and how unsure that was, squared,
        is put into ``seen``, two numbers a game, in units of the scale."""
        key = (bool(s.apart), s.long, s.together, *(bool(k.sd or k.drift) for k in s.kinds.values()), tuple(sorted((k, bool(v)) for k, v in s.factors.items())),
               bool(s.people), bool(s.elsewhere), bool(s.sides), tuple((n, *v[:3], bool(v[3])) for n, v in s.did.items()))
        with self.one:  # Several settings may be counted at once, and the steps are the same for many.
            if key not in self.held:
                self.held[key] = self._rows(s)
        what, days, late, begins, ids, sorts, weights, mine, came, size, kinds = self.held[key]
        teller, table = Skill(s), [[s.home_sd, s.home_drift, 1.0, s.home, 0.0, 0.0]]
        for sort in kinds[1:]:
            if sort.startswith(FACTOR):
                kind, worth = teller._prior(sort)
                table.append([kind.sd, kind.drift, kind.carry, worth, 0.0, 0.0])
            else:
                k = s.kinds[sort[:-1]]
                table.append([k.sd, k.drift, k.carry, 0.0, k.new, k.meet])
        table = np.array(table, float)
        numbers = np.array([*[0.0] * 8, s.out, s.band, *(s.ends or (0.0,) * 4)], float)
        own = np.array([1.0 if not self.about or g.contest.where == self.about else s.apart for g in self.games], float)
        margins, shown, noise = (np.where(came < 0, 0.0, x[came]) for x in (self.what.margins, *self.what.read(s, own)))
        out = np.empty(len(self.asked))
        held = [x.ctypes.data for x in (what, days, late, begins, ids, sorts, weights, margins, shown, noise, mine)]
        bad = _fast.parts(len(what), *held, size, len(table), table.ctypes.data, numbers.ctypes.data, out.ctypes.data,
                          None if price is None else price.ctypes.data, None if seen is None else seen.ctypes.data)
        if bad:
            raise MemoryError("no room for so many parts") if bad == 1 else ValueError("no filter can have these settings")
        return out


__all__ = ["Parts", "Rerun", "plan"]
