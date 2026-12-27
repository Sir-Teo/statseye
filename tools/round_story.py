"""Record one fictional round with a fixed forecast and three possible result files."""

import csv
import io
from datetime import date, timedelta

from statseye import rounds
from statseye.core import canonical
from statseye.gui import league
from statseye.gui.read import read
from statseye.gui.samples import practice


def _scenario(rows, state):
    # Keep one blank result and move the last game one week in the partial file.
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=rows[0])
    writer.writeheader()
    for i, row in enumerate(rows):
        if state == "pending" or (state == "partial" and i == 1):
            row = dict(row, home_score="", away_score="")
        elif state == "partial" and i == 2:
            when = date.fromisoformat(row["date"]) + timedelta(days=7)
            row = dict(row, date=when.isoformat())
        writer.writerow(row)
    return read(output.getvalue().encode(), "results.csv")


def record() -> dict:
    """Use the local app's scorer. Save no timestamps, version strings or round IDs."""
    files = practice()
    fixtures = read(files["fixtures"].encode(), "adaptive.csv")
    rows = list(csv.DictReader(io.StringIO(files["results"])))
    settings = dict(sport="soccer", promotion=True)
    forecast = league.forecast(fixtures.rows, **settings)
    saved = rounds.issue(fixtures, forecast, **settings, practice=True)
    scores = {(r["date"], r["home"], r["away"]): (r["home_score"], r["away_score"]) for r in rows}
    states = {}
    for state in ("pending", "partial", "final"):
        report = rounds.grade(_scenario(rows, state), [canonical(saved)])
        states[state] = {
            "scored": report["scored"],
            "statuses": [game["status"] for game in report["games"]],
            "errors": {
                name: report["groups"]["all"][name]["brier"]
                for name in rounds.METHODS
                if report["scored"]
            },
        }
    return {
        "through": saved["through"],
        "prior": saved["prior"],
        "states": states,
        "games": [
            {
                "home": g["home"],
                "away": g["away"],
                "date": g["date"],
                "probabilities": g["probabilities"],
                "score": "–".join(scores[g["date"], g["home"], g["away"]]),
            }
            for g in report["games"]
        ],
    }
