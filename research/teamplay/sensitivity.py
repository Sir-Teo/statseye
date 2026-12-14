"""Display data for the W204 historical sensitivity experiment."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write

from .data import HERE, ROOT
from .scenario import settings, simulate

# Display labels only. Keep the same six highest baseline minute forecasts in every run.
LABELS = {
    "203999": "Nikola Jokić",
    "1627750": "Jamal Murray",
    "1631212": "Peyton Watson",
    "1629661": "Cameron Johnson",
    "203501": "Tim Hardaway Jr.",
    "1628971": "Bruce Brown",
}


def run():
    path = HERE / "scenario.json"
    saved = json.loads(path.read_text())["results"]
    ref = saved["baseline"]
    config = settings(ref["event"])
    rows = []
    for x in [None, 0, 0.25, 0.5, 0.75, 1]:
        changes = {} if x is None else {"203999": float(x)}
        result, arrays = simulate(config, changes, ref["draws"], ref["seed"])
        if x is None or x == 0:
            require(result == saved["baseline" if x is None else "scenario"], "scenario drift")
        away = result["away"]["players"]
        if x is None:
            order = sorted(away, key=lambda k: -away[k]["sampled"]["minutes"])
            require(set(order[:6]) == set(LABELS), "display roster changed")
        score = arrays["away_score"]
        low, high = np.quantile(score, [0.1, 0.9], method="inverted_cdf")
        rows.append(
            dict(
                prior=x,
                play=away["203999"]["chance"],
                win=1 - result["home_win"],
                margin=-result["home_margin"],
                total=result["expected_total"],
                scores=np.bincount(score).tolist(),
                low=int(low),
                high=int(high),
                players=[
                    dict(name=name, minutes=away[k]["sampled"]["minutes"], points=away[k]["points"])
                    for k, name in LABELS.items()
                ],
            )
        )
        print(x, rows[-1]["win"], rows[-1]["play"], flush=True)
    write(
        ROOT / "sensitivity.json",
        dict(
            scenario=checksum(path),
            event=ref["event"],
            cut=ref["cut"],
            draws=ref["draws"],
            rows=rows,
        ),
    )


if __name__ == "__main__":
    run()
