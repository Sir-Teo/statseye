"""Compare the incremental information in sports projections and prices."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import binary, intervals
from research.frontier.gamebook import normalize, order
from research.race.experiments import expanding, game_cases
from research.race.models import training

from .fetch import D1, HERE, ROOT, previous

PLAN = "e12ae3a1391e7a87796d3d0f83ebbee51d380050aef8884d07f42faa6000ce88"


def fresh_cent(width, age):
    return (width <= 0.01 + 1e-12) & (age <= 120)


def designs(d, motion, related):
    q = d["midpoint"]
    w = 10 * np.minimum(d["width"], 0.20)
    z = q - 0.5
    base = np.column_stack([np.ones(len(q)), z, w, z * w])
    change, short, recent, span, count, volume, interest, opened = motion.T
    dynamics = np.column_stack(
        (
            base,
            change,
            short,
            recent,
            span,
            count,
            volume,
            interest,
            opened,
            z * span,
            z * count,
            z * interest,
        )
    )
    ladder = np.column_stack((dynamics, related))
    gap = d["opportunity"] - q

    def add(delta):
        return np.column_stack(
            (
                ladder,
                delta,
                delta * w,
                delta * interest,
                delta * volume,
                delta * span,
                delta * np.abs(change),
            )
        )

    # Permute only model gaps within one decision time and statistic. No access
    # to future events or realized outcomes, including in the placebo.
    rng = np.random.default_rng(20261213)
    shuffled = gap.copy()
    for cut in np.unique(d["cut"]):
        for stat in ("pts", "ast", "reb", "fg3m", "pra"):
            mask = (d["cut"] == cut) & (d["stat"] == stat)
            shuffled[mask] = rng.permutation(gap[mask])
    return dict(
        price=base,
        motion=dynamics,
        ladder=ladder,
        sports=add(gap),
        tight_only=add(gap),
        shuffled=add(shuffled),
    )


def fit(d, features):
    cut = d["cut"]
    y = d["y"]
    week = (cut + 259200) // 604800
    q = d["midpoint"]
    full = fresh_cent(d["width"], d["age"])
    p = {k: np.full(len(y), np.nan) for k in features}
    folds = []
    for w in np.unique(week):
        start = w * 604800 - 259200
        if start < cut.min() + 21 * 86400:
            continue
        a = cut + 45000 <= start
        b = week == w
        require(not np.any(a & b), "time leak")
        row = dict(start=int(start), n=int(a.sum()), tight=int((a & full).sum()), test=int(b.sum()))
        for k, x in features.items():
            train = a & full if k == "tight_only" else a
            z = x[train]
            beta = np.linalg.solve(z.T @ z + 25 * np.eye(z.shape[1]), z.T @ (y[train] - q[train]))
            p[k][b] = np.clip(q[b] + x[b] @ beta, 0.01, 0.99)
            row[k] = beta.tolist()
        folds.append(row)
    return p, folds


def paired(event, cut, y, probs, ref="midpoint", detail=False):
    out = dict(n=len(event), games=len(set(event)))
    if not len(event):
        return out
    loss = {k: (v - y) ** 2 for k, v in probs.items()}
    _, g, n = np.unique(event, return_inverse=True, return_counts=True)
    groups = (cut + 259200) // 604800
    weeks = np.unique(groups)
    out["brier"] = {k: float(e.mean()) for k, e in loss.items()}
    out["equal_game"] = {k: float((np.bincount(g, weights=e) / n).mean()) for k, e in loss.items()}
    out["log_loss"] = {k: float(binary(p, y)["log_loss"]) for k, p in probs.items()}
    if not detail:
        return out
    out["weeks"] = {
        str(int(w)): dict(
            n=int((groups == w).sum()),
            delta={k: float((e - loss[ref])[groups == w].mean()) for k, e in loss.items()},
        )
        for w in weeks
    }
    out["changes"] = intervals(
        np.full(len(y), 2027), cut, loss[ref], {k: v for k, v in loss.items() if k != ref}
    )
    if "ladder" in loss:
        out["vs_ladder"] = intervals(
            np.full(len(y), 2027),
            cut,
            loss["ladder"],
            {k: loss[k] for k in ("sports", "tight_only", "shuffled")},
        )
        # Post-hoc leverage check. Remove the five games contributing the largest gains.
        stress = {}
        for k in ("sports", "tight_only", "d3", "width"):
            contributions = np.bincount(g, weights=loss[k] - loss[ref])
            keep = np.argsort(contributions)[5:]
            if len(keep):
                stress[k] = float(contributions[keep].sum() / n[keep].sum())
        out["without_five_best_games"] = stress
    return out


def team():
    d = training()
    check = game_cases(d)
    from research.race.models import over, team_fit

    # Freeze lines by price only. Reconcile to E1 before slicing.
    kept = {}
    for event, cut, kind, line, side, key, bid, ask, age, _ in json.loads(
        (D1 / "gamebook.json").read_text()
    ):
        q = normalize(bid, ask)
        rank = order(q, ask - bid, line, key)
        if (event, kind) not in kept or rank < kept[event, kind][0]:
            kept[event, kind] = rank, cut, line * side, q if side == 1 else 1 - q, ask - bid, age
    models = {k: team_fit(d, k) for k in ("independent", "fallback")}
    idx = {g: i for i, g in enumerate(d["event"])}
    test = {g: i for i, g in enumerate(models["independent"][1]["event"])}
    result = {}
    for target in ("winner", "margin", "total"):
        samples = []
        for (event, t), (_, cut, line, q, width, age) in kept.items():
            if target != t:
                continue
            i = idx[event]
            j = test[event]
            y = d["totals" if target == "total" else "margin"][i] > line
            values = []
            for spec, hold in models.values():
                values.append(
                    hold["home"][j]
                    if t == "winner"
                    else over(hold[t][j], line, spec[t + "_errors"])
                )
            samples.append([i, cut, q, width, age, y, *values])
        event, cut, q, width, age, y, p, f = np.array(samples).T
        preds = dict(market=q, independent=p, fallback=f, informed=0.9 * q + 0.1 * p)
        require(
            all(
                abs(np.mean((v - y) ** 2) - check[target]["scores"][k]["brier"]) < 1e-10
                for k, v in preds.items()
            ),
            "E1 team score drift",
        )
        masks = dict(
            fresh_cent=fresh_cent(width, age),
            one_cent=width <= 0.01 + 1e-12,
            balanced=np.abs(q - 0.5) <= 0.05 + 1e-12,
        )
        result[target] = {
            name: paired(
                event[b], cut[b], y[b], {k: v[b] for k, v in preds.items()}, "market", True
            )
            for name, b in masks.items()
        }
    return result


def players():
    d = previous()
    with np.load(ROOT / "history.npz") as a:
        require(np.array_equal(a["ticker"], d["ticker"]), "wrong features")
        features = designs(d, a["motion"], a["ladder"])
    preds, folds = fit(d, features)
    legacy, _ = expanding(d)
    preds.update(
        midpoint=d["midpoint"],
        market=d["market"],
        independent=d["opportunity"],
        d3=legacy["d3"],
        width=legacy["width"],
    )
    valid = np.isfinite(preds["sports"])
    require(valid.sum() == 9933, "test size drift")
    # Predictions are persisted before the T-5 file is opened.
    np.savez(ROOT / "forecasts.npz", **preds, ticker=d["ticker"])
    with np.load(ROOT / "later.npz") as future:
        require(np.array_equal(future["ticker"], d["ticker"]), "wrong later quotes")
        early, late = future["early"], future["late"]
    q = d["midpoint"]
    age = d["age"]
    width = d["width"]
    tight = fresh_cent(width, age)
    masks = dict(
        all=valid,
        fresh_cent=tight,
        one_cent=width <= 0.01 + 1e-12,
        exact=tight & (age == 0),
        balanced=tight & (abs(q - 0.5) <= 0.05 + 1e-12),
        two_cent=(width <= 0.02 + 1e-12) & (age <= 120),
        five_cent=(width <= 0.05 + 1e-12) & (age <= 120),
        wider=width > 0.05 + 1e-12,
        large_move=tight & (abs(q - early) >= 0.05),
        stable=tight & (abs(q - early) < 0.05),
    )
    masks.update(
        {stat: tight & (d["stat"] == stat) for stat in ("pts", "reb", "ast", "pra", "fg3m")}
    )
    results = {}
    for name, mask in masks.items():
        b = mask & valid
        r = paired(
            d["event"][b],
            d["cut"][b],
            d["y"][b],
            {k: v[b] for k, v in preds.items()},
            detail=name in ("fresh_cent", "balanced", "one_cent", "exact", "all"),
        )
        use = b & np.isfinite(late)
        r["later"] = dict(
            n=int(use.sum()),
            mse={k: float(((v[use] - late[use]) ** 2).mean()) for k, v in preds.items()},
            later_brier=float(((late[use] - d["y"][use]) ** 2).mean()),
            earlier_brier=float(((q[use] - d["y"][use]) ** 2).mean()),
        )
        results[name] = r
    return dict(folds=folds, slices=results)


if __name__ == "__main__":
    require(checksum(HERE / "plan.md") == PLAN, "plan changed")
    s = dict(
        plan=PLAN,
        archive=checksum(ROOT / "archive.json"),
        games=team(),
        players=players(),
        forecasts=checksum(ROOT / "forecasts.npz"),
    )
    raw = json.dumps(s, indent=2, sort_keys=True, allow_nan=False) + "\n"
    (ROOT / "results.json").write_text(raw)
    if (HERE / "results.json").is_file():
        require(raw == (HERE / "results.json").read_text(), "F1 results changed")
    print(s["players"]["slices"]["fresh_cent"]["brier"])
