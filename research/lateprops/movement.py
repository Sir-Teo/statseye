"""W171. Forecast the next five-minute price, censoring missing observations."""

import numpy as np

from research.arena.data import checksum
from research.combinations.source import write
from research.edge.execution import fee, intents
from research.linked.movement import interact, issue

from .archive import HERE, ROOT
from .grade import influence, paired, summarize
from .payout import revisions
from .quotes import decision, execution_data, inputs


def features(d, x):
    stat = d["stat"]
    q = d["midpoint"]
    sports = interact(stat, np.nan_to_num(d["W24"] - q))
    late = interact(stat, np.nan_to_num(d["late"] - q))
    news = interact(stat, *revisions(d))
    return dict(
        ladder=x,
        W24=np.column_stack((x, sports)),
        late=np.column_stack((x, late)),
        updates=np.column_stack((x, late, news)),
        combined=np.column_stack((x, sports, late, news)),
    )


def marks(d, target, p):
    q = d["midpoint"]
    active, side, edge = intents(p, d["ask"], np.ones(len(p), bool))
    cost = d["ask"][np.arange(len(q)), side]
    mark = np.where(side, 1 - target, target) - cost - fee(cost)

    def view(mask):
        valid = mask & np.isfinite(target)
        return dict(
            n=int(mask.sum()),
            marks=int(valid.sum()),
            mean=mark[valid].mean() if valid.any() else None,
        )

    return dict(hurdle=view(active), all_directions=view(abs(q - p) > 1e-10), max_edge=edge.max())


def run():
    tab, a, bars = inputs()
    d, x = decision(a, tab, bars, 14)
    target = execution_data(d, bars, 14)["target"]
    models, audit = issue(d, features(d, x), target, 5)
    q = d["midpoint"]
    pairs = (
        [(k, "midpoint") for k in models]
        + [(k, "ladder") for k in models if k != "ladder"]
        + [("updates", "late"), ("combined", "W24"), ("late", "W24")]
    )
    results = {}
    for k, y in [("observed", target), ("unchanged", np.where(np.isfinite(target), target, q))]:
        loss = {name: (v - y) ** 2 for name, v in dict(midpoint=q, **models).items()}
        results[k] = dict(
            n=int(np.isfinite(y).sum()),
            scores=summarize(d, loss),
            tests=paired(d, loss, pairs),
            impact={name: influence(d, loss[name] - loss["midpoint"]) for name in models},
        )
    file = ROOT / "motion.npz"
    np.savez_compressed(file, ticker=d["ticker"], midpoint=q, target=target, **models)
    write(
        ROOT / "movement.json",
        dict(
            file=checksum(file),
            plan=checksum(HERE / "plan.md"),
            sports=checksum(HERE / "sports.json"),
            archive=checksum(HERE / "archive.json"),
            results=results,
            audit=audit,
            marks={k: marks(d, target, p) for k, p in models.items()},
        ),
    )
    print(results["observed"]["n"], results["observed"]["scores"]["all"])


if __name__ == "__main__":
    run()
