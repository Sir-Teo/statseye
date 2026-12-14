"""E1 development comparisons. Refit weekly on matured outcomes, score every candidate."""

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import binary, intervals
from research.frontier.gamebook import normalize, order

from .models import KINDS, PROTOCOL, ROOT, over, team_fit, training

SOURCE = Path(".data/frontier")
VARIANTS = ("calibration", "d3", "mid_model", "by_stat", "width", "nonlinear", "equal_games")


def basis(q, p, stat, width, k):
    base = [np.ones(len(q)), q - 0.5]
    if k != "calibration":
        base.append(p - q)
    if k == "by_stat":
        for name in ("pts", "reb", "ast", "fg3m", "pra"):
            mask = stat == name
            base.extend([mask, mask * (q - 0.5), mask * (p - q)])
    if k == "width":
        w = np.minimum(width, 0.20) * 10
        base.extend([w, w * (q - 0.5), w * (p - q)])
    if k == "nonlinear":
        base.extend([(q - 0.5) ** 2, (q - 0.5) ** 3, abs(p - q) * (p - q)])
    return np.column_stack(base)


def expanding(d):
    cut = d["cut"]
    week = (cut + 259200) // 604800
    labels = d["y"]
    out = {k: np.full(len(cut), np.nan) for k in VARIANTS}
    fits = []
    for w in np.unique(week):
        start = w * 604800 - 259200
        if start < min(cut) + 21 * 86400:
            continue
        tr = cut + 45000 <= start
        te = week == w
        require(tr.any() and not (tr & te).any(), "training overlap")
        item = dict(
            start=datetime.fromtimestamp(start, UTC).isoformat(),
            train=int(tr.sum()),
            test=int(te.sum()),
        )
        for k in VARIANTS:
            q = d["midpoint" if k == "mid_model" else "market"]
            x = basis(q, d["opportunity"], d["stat"], d["width"], k)
            a = x[tr]
            weights = np.ones(len(a))
            if k == "equal_games":
                _, index, n = np.unique(d["event"][tr], return_inverse=True, return_counts=True)
                weights = len(a) / len(n) / n[index]
            weighted = a.T * weights
            beta = np.linalg.solve(
                weighted @ a + 25 * np.eye(x.shape[1]), weighted @ (labels[tr] - q[tr])
            )
            out[k][te] = np.clip(q[te] + x[te] @ beta, 0.01, 0.99)
            item[k] = beta.tolist()
        fits.append(item)
    return out, fits


def compare(event, cut, y, probs):
    result = dict(n=len(y), scores={})
    if not len(y):
        return result
    games, index, n = np.unique(event, return_counts=True, return_inverse=True)
    result["games"] = len(games)
    week = (cut + 259200) // 604800
    losses = {k: (v - y) ** 2 for k, v in probs.items()}
    for k, v in probs.items():
        loss = losses[k]
        result["scores"][k] = dict(
            **binary(v, y),
            game_brier=float(np.mean(np.bincount(index, weights=loss) / n)),
            weekly_deltas=[
                float((loss[week == w] - losses["market"][week == w]).mean())
                for w in np.unique(week)
            ],
        )
    result["paired"] = intervals(np.full(len(y), 2027), cut, losses.pop("market"), losses)
    return result


def props():
    with np.load(SOURCE / "kalshi.npz") as a:
        d = dict(a)
    scores, folds = expanding(d)
    eligible = np.isfinite(scores["d3"])
    for k in ("market", "midpoint", "opportunity"):
        scores[k] = d[k]
    gap = d["opportunity"] - d["market"]
    narrow = d["width"] <= 0.05 + 1e-12
    masks = dict(
        all=eligible,
        tight_fresh=narrow & (d["age"] <= 120),
        wide=~narrow,
        tight=narrow,
        positive=gap > 0,
        negative=gap < 0,
    )
    masks.update({str(k): d["stat"] == k for k in np.unique(d["stat"])})
    out = {}
    for label, b in masks.items():
        z = b & eligible
        out[label] = compare(
            d["event"][z], d["cut"][z], d["y"][z], {k: v[z] for k, v in scores.items()}
        )
    ref = json.loads((Path(__file__).parents[1] / "frontier/results.json").read_text())["scores"][
        "diagnostics"
    ]["calibration"]
    require(
        abs(out["all"]["scores"]["d3"]["brier"] - ref["brier"]["augmented"]) < 1e-12, "D3 drift"
    )
    np.savez(ROOT / "development.npz", **scores, eligible=eligible)
    return dict(fits=folds, strata=out)


def game_cases(d):
    path = SOURCE / "gamebook.json"
    require(
        json.loads((SOURCE / "game-archive.json").read_text())["quotes"] == checksum(path),
        "quote drift",
    )
    kept = {}
    for row in json.loads(path.read_text()):
        g, cut, t, line, side, key, bid, ask, age, early = row
        q = normalize(bid, ask)
        rank = order(q, ask - bid, line, key)
        if (g, t) not in kept or rank < kept[g, t][0]:
            kept[g, t] = rank, cut, line * side, q if side == 1 else 1 - q
    full = {g: i for i, g in enumerate(d["event"])}
    models = {k: team_fit(d, k) for k in KINDS}
    test = {g: i for i, g in enumerate(models["independent"][1]["event"])}
    results = {}
    for kind in ("winner", "margin", "total"):
        data = []
        for (g, t), (_, cut, line, q) in kept.items():
            if t != kind:
                continue
            j = full[g]
            require(d["cut"][j] == cut, "wrong time")
            value = d["totals" if kind == "total" else "margin"][j]
            probs = []
            for k in KINDS:
                spec, held = models[k]
                i = test[g]
                if t == "winner":
                    p = held["home"][i]
                else:
                    p = over(held[kind][i], line, spec[kind + "_errors"])
                probs.append(p)
            data.append([j, cut, int(value > line), q, *probs, 0.9 * q + 0.1 * probs[0]])
        ids, cut, y, q, p, f, mix = np.array(data).T
        results[kind] = compare(
            d["event"][ids.astype(int)],
            cut,
            y,
            dict(market=q, independent=p, fallback=f, informed=mix),
        )
    return results


def run():
    d = training()
    result = dict(
        plan=PROTOCOL,
        games=game_cases(d),
        players=props(),
        evidence=checksum(ROOT / "development.npz"),
    )
    return json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"


if __name__ == "__main__":
    text = run()
    (ROOT / "experiments.json").write_text(text)
    reference = Path(__file__).with_name("experiments.json")
    if reference.exists():
        require(reference.read_text() == text, "different E1 results")
    print("Reproduced D3. Results saved to", ROOT / "experiments.json")
