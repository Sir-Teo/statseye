"""Optional NumPy training. Labels are attached to frozen decisions at season boundaries."""

from array import array
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import groupby

import numpy as np

from . import nba
from .core import canonical, digest, stamp
from .ledger import Ledger
from .nba_features import STATS, VERSION, frames, inputs
from .predict import MODEL

BASE = ("rating", "margin10", "margin3", "rest", "back_to_back", "short_rest")
NEWS = ("lost_minutes", "lost_points", "largest_loss")
GAMES = {
    "results": BASE,
    "sports": BASE + NEWS,
    "prior_prices": BASE + NEWS + ("previous_price_rating",),
}
GAME_KEYS = GAMES["prior_prices"]
PLAY = (
    "appearances",
    "games",
    "fraction",
    "gap",
    "role_min",
    "role_sd",
    "recent_min",
    "previous_min",
    "last_played_min",
    "rest",
    "team_report",
    "out",
    "doubtful",
    "questionable",
    "probable",
    "available",
    "other_minutes",
    "other_max",
)
ROLE = (
    *PLAY,
    "home",
    "career_window",
    "opponent_allowed",
    "other_points",
    *(f"{k}_{n}" for k in (*STATS, "fga", "fg3a", "fta") for n in (3, 10, 30)),
    *(f"{k}_rate" for k in STATS[1:]),
)


@dataclass
class Sample:
    season: int
    game: array = field(default_factory=lambda: array("d"))
    player: array = field(default_factory=lambda: array("d"))
    covered: int = 0
    appearances: int = 0
    reports: int = 0
    fingerprint: str = ""

    def add(self, row, result):
        game, players = inputs(row)
        teams = result.data
        h, a = row["home"], row["away"]
        if set(teams["teams"]) != {h, a}:
            raise ValueError("label sides do not match")
        winner = teams["teams"][h]["plus_minus"] > 0
        self.game.extend([*(game[k] for k in GAME_KEYS), winner])
        self.reports += int(row["report_at"] is not None)
        self.appearances += sum(v["min"] > 0 for v in teams["players"].values())
        for player, x in players.items():
            line = teams["players"].get(player)
            expected_team = h if x["home"] else a
            if not line or line["team_id"] != expected_team or line["min"] <= 0:
                labels = [0] * len(STATS)
            else:
                self.covered += 1
                labels = [line[k] for k in STATS[:-1]] + [line["pts"] + line["reb"] + line["ast"]]
            self.player.extend([*(x[k] for k in ROLE), *labels])
        self.fingerprint = digest(
            canonical([self.fingerprint, row["feature_id"], result.to_dict()])
        )

    def matrices(self):
        g = np.frombuffer(self.game, dtype=np.float64).reshape(-1, len(GAME_KEYS) + 1)
        p = np.frombuffer(self.player, dtype=np.float64).reshape(-1, len(ROLE) + len(STATS))
        return g[:, :-1], g[:, -1], p[:, : len(ROLE)], p[:, len(ROLE) :]


def _end(n):
    return datetime(n, 7, 1, tzinfo=UTC)


def samples(db: Ledger, *, first, last, lead, watermark, source=nba.SOURCE, mode="historical"):
    """All labels must exist at the freeze date. Refuse partial archive seasons."""
    if watermark is None:
        watermark = db.watermark
    stream = frames(
        db,
        first=first,
        year=last,
        until=_end(last),
        leads=[timedelta(minutes=lead)],
        mode=mode,
        watermark=watermark,
        source=source,
    )
    sizes = {}
    if source == nba.SOURCE:
        for batch in db.batches():
            if batch["watermark"] > watermark:
                break
            meta = batch["provenance"]
            if (
                meta.get("adapter") == source
                and type(meta.get("season")) is int
                and first <= meta["season"] <= last
            ):
                size = nba.season_size(meta.get("expected_games", nba.STANDARD_GAMES))
                if sizes.setdefault(meta["season"], size) != size:
                    raise ValueError("conflicting NBA season game counts")
    expected = first
    for year, rows in groupby(stream, key=lambda r: int(r["season"])):
        if year != expected:
            raise ValueError(f"missing training season {expected}")
        view = db.view(nba.scope(year), mode=mode, watermark=watermark)
        labels = {f.event_id: f for f in view.at(_end(year), kind="result") if f.source == source}
        block = Sample(year)
        for row in rows:
            result = labels.pop(row["event_id"], None)
            if result is None:
                raise ValueError("missing label or repeated decision")
            block.add(row, result)
        if labels or (
            source == nba.SOURCE
            and len(block.game) != sizes.get(year, nba.STANDARD_GAMES) * (len(GAME_KEYS) + 1)
        ):
            raise ValueError(f"missing decisions or incomplete season {year}")
        expected += 1
        yield block
    if expected != last + 1:
        raise ValueError(f"missing training season {expected}")


def _chunks(x, size=4096):
    for start in range(0, len(x), size):
        yield x[start : start + size]


def _fit(x, y, names, penalty, *, binary=False):
    """Standardize using training rows only. The intercept has no penalty."""
    if len(x) == 0 or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("empty or non-finite training data")
    if binary and len(np.unique(y)) != 2:
        raise ValueError("need both classes for logistic fit")
    center = x.mean(axis=0)
    scale = np.sqrt(sum(((chunk - center) ** 2).sum(axis=0) for chunk in _chunks(x)) / len(x))
    scale[scale < 1e-9] = 1

    def batches():
        for part, target in zip(_chunks(x), _chunks(y), strict=True):
            z = np.empty((len(part), len(names) + 1))
            z[:, 0] = 1
            z[:, 1:] = (part - center) / scale
            yield z, target

    reg = np.eye(len(names) + 1) * penalty
    reg[0, 0] = 0
    if binary:
        coef = np.zeros(len(names) + 1)
        for _ in range(50):
            curvature = reg.copy()
            gradient = -reg @ coef
            for z, target in batches():
                prob = 1 / (1 + np.exp(-np.clip(z @ coef, -35, 35)))
                curvature += (z.T * (prob * (1 - prob))) @ z
                gradient += z.T @ (target - prob)
            step = np.linalg.solve(curvature, gradient)
            coef += step
            if max(abs(step)) < 1e-8:
                break
        else:
            raise ValueError("logistic fit did not converge")
        coef = coef[:, None]
    else:
        gram = reg.copy()
        cross = np.zeros((len(names) + 1, y.shape[1]))
        for z, target in batches():
            gram += z.T @ z
            cross += z.T @ target
        coef = np.linalg.solve(gram, cross)
    result = []
    for col in coef.T:
        weights = col[1:] / scale
        result.append(
            {
                "intercept": round(float(col[0] - center @ weights), 12),
                "weights": {k: round(float(v), 12) for k, v in zip(names, weights, strict=True)},
            }
        )
    return result


def scores(model, x, columns):
    weights = np.array([model["weights"].get(k, 0.0) for k in columns])
    return x @ weights + model["intercept"]


def _pmfs(y, prediction):
    # Empirical count histograms by fitted-mean quantile. Keep discrete pushes.
    edges = np.unique(np.quantile(prediction, np.linspace(0, 1, 41)[1:]))
    indexes = np.searchsorted(edges, prediction)
    hist = np.zeros((len(edges), int(y.max()) + 1))
    np.add.at(hist, (indexes, y.astype(int)), 1)
    centers = np.bincount(indexes, weights=prediction, minlength=len(edges))
    return [
        [float(total / counts.sum()), (counts / counts.sum()).tolist()]
        for total, counts in zip(centers, hist, strict=True)
        if counts.sum()
    ]


def _distribution_scores(bins, pred, actual):
    centers = np.asarray([x for x, _ in bins])
    pmf = np.asarray([p for _, p in bins])
    limit = max(int(actual.max()) + 1, pmf.shape[1])
    support = np.arange(limit)
    hist_cdf = np.pad(pmf, ((0, 0), (0, limit - pmf.shape[1]))).cumsum(axis=1)
    empirical = poisson = 0
    for mu, y in zip(_chunks(pred), _chunks(actual), strict=True):
        obs = support[None, :] >= y[:, None]
        pos = np.interp(mu, centers, np.arange(len(centers)))
        lo = pos.astype(int)
        hi = np.minimum(lo + 1, len(centers) - 1)
        w = (pos - lo)[:, None]
        cdf = (1 - w) * hist_cdf[lo] + w * hist_cdf[hi]
        empirical += np.sum((cdf - obs) ** 2)
        masses = np.empty_like(cdf)
        masses[:, 0] = np.exp(-mu)
        for k in range(1, limit):
            masses[:, k] = masses[:, k - 1] * mu / k
        poisson += np.sum((masses.cumsum(axis=1) - obs) ** 2)
    return {
        "ranked_probability_score": float(empirical / len(actual)),
        "poisson_rps": float(poisson / len(actual)),
    }


def train(blocks, *, lead, watermark, source=nba.SOURCE, mode="historical"):
    if not blocks or [b.season for b in blocks] != list(
        range(blocks[0].season, blocks[-1].season + 1)
    ):
        raise ValueError("need consecutive training seasons")
    gx, gy, px, py = [
        np.concatenate(parts) for parts in zip(*(b.matrices() for b in blocks), strict=True)
    ]
    games = {
        name: _fit(gx[:, [GAME_KEYS.index(k) for k in keys]], gy, keys, 10, binary=True)[0]
        for name, keys in GAMES.items()
    }
    played = py[:, 0] > 0
    appearance = _fit(px[:, : len(PLAY)], played, PLAY, 25, binary=True)[0]
    reported_out = px[:, ROLE.index("out")] == 1
    # A weak rare-event prior keeps the fallback conservative in tiny feeds.
    exception_rate = (float(played[reported_out].sum()) + 0.1) / (int(reported_out.sum()) + 100)
    px, py = px[played], py[played]
    stats = dict(zip(STATS, _fit(px, py, ROLE, 200), strict=True))
    distributions = {
        k: _pmfs(py[:, i], scores(stats[k], px, ROLE)) for i, k in enumerate(STATS) if k != "min"
    }
    last = blocks[-1].season
    body = {
        "features": VERSION,
        "version": MODEL,
        "lead_seconds": lead * 60,
        "source": source,
        "mode": mode,
        "first": blocks[0].season,
        "target": last + 1,
        "trained_through": stamp(_end(last)),
        "training_watermark": watermark,
        "training": {str(b.season): b.fingerprint for b in blocks},
        "games": games,
        "appearance": appearance,
        "reported_out_play_rate": exception_rate,
        "stats": stats,
        "distributions": distributions,
    }
    return {**body, "model_id": digest(canonical(body))}


def _metrics(y, score):
    prob = 1 / (1 + np.exp(-np.clip(score, -35, 35)))
    return {
        "log_loss": float(np.mean(np.logaddexp(0, score) - score * y)),
        "brier": float(np.mean((y - prob) ** 2)),
        "accuracy": float(np.mean((prob >= 0.5) == y)),
    }


def evaluate(bundle, block):
    if block.season != bundle["target"]:
        raise ValueError("evaluation season must follow training")
    gx, gy, px, py = block.matrices()
    games = {k: _metrics(gy, scores(m, gx, GAME_KEYS)) for k, m in bundle["games"].items()}
    plays = py[:, 0] > 0
    if not plays.any():
        raise ValueError("no covered appearances")
    play = 1 / (1 + np.exp(-np.clip(scores(bundle["appearance"], px, ROLE), -35, 35)))
    reported_out = px[:, ROLE.index("out")] == 1
    play[reported_out] = bundle["reported_out_play_rate"]
    minute_prediction = np.maximum(0, scores(bundle["stats"]["min"], px, ROLE)) * play
    role = px[:, ROLE.index("role_min")]

    def mae(prediction, target):
        return float(np.mean(abs(prediction - target)))

    stats = {}
    for i, k in enumerate(STATS):
        pred = np.maximum(0, scores(bundle["stats"][k], px[plays], ROLE))
        actual = py[plays, i]
        naive = px[plays, ROLE.index(f"{k}_10")]
        stats[k] = {"mae": mae(pred, actual), "last10_mae": mae(naive, actual)}
        if k == "min":
            continue
        stats[k].update(_distribution_scores(bundle["distributions"][k], pred, actual))
    return {
        "model_id": bundle["model_id"],
        "trained_through": bundle["trained_through"],
        "season": block.season,
        "test_id": block.fingerprint,
        "games": len(gy),
        "reports": block.reports,
        "game_models": games,
        "candidates": len(plays),
        "covered_appearances": block.covered,
        "reported_out": int(reported_out.sum()),
        "played_despite_out": int(plays[reported_out].sum()),
        "total_appearances": block.appearances,
        "appearance_brier": float(np.mean((plays - play) ** 2)),
        "minutes_including_dnp": {
            "mae": mae(minute_prediction, py[:, 0]),
            "last10_mae": mae(role, py[:, 0]),
        },
        "conditional_on_playing": stats,
    }
