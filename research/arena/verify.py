"""Reconcile the research control, immutable replay files, quote IDs and scorecards."""

import argparse
import json
from pathlib import Path

import numpy as np

from examples.grade_props import STATS, matched, score, select_quote
from statseye.core import canonical, digest, parse_json

from .contest import TARGETS
from .data import HERE, PROTOCOL, checksum, load, require
from .followup import HASH
from .players import MODELS


def compare(x, y):
    np.testing.assert_allclose(x, y, rtol=0, atol=1e-9)


def control(folder):
    data = load(folder, "nba")
    models = folder.parent / "models"
    games = players = 0
    ids = {}
    for i, (g, year) in enumerate(zip(data["event"], data["year"], strict=True)):
        if year >= 2025:
            ids[str(g)] = i
    feature_count = len(ids)
    with np.load(folder / "games-nba.npz") as g, np.load(folder / "players-nba.npz") as p:
        events = {event: i for i, event in enumerate(g["event"])}
        people = {
            (event, player): i
            for i, (event, player) in enumerate(zip(p["event"], p["player"], strict=True))
        }
        grouped = {name: g[name] for name in ("incumbent", "sports")}
        entry, minutes = p["play_linear"], p["min_linear"]
        for y in (2025, 2026, 2027):
            part = "-to-dec12" if y == 2027 else ""
            run = ""
            with (models / f"season-{y}{part}.jsonl").open() as f:
                for raw in f:
                    row = parse_json(raw)
                    claimed = row.pop("forecast_id")
                    require(digest(canonical(row)) == claimed, "changed baseline")
                    run = digest(canonical([run, claimed]))
                    event = row["event_id"]
                    index = ids.pop(event)
                    require(
                        data["feature"][index] == row["feature_id"], "feature identity mismatch"
                    )
                    if not np.isfinite(data["margin"][index]):
                        continue
                    i = events.pop(event)
                    games += 1
                    for k, control_name in (("incumbent", "prior_prices"), ("sports", "sports")):
                        require(
                            abs(grouped[k][i] - row["games"][control_name]["home_win"]) < 1e-10,
                            "game control mismatch",
                        )
                    for player, value in row["players"].items():
                        j = people.pop((event, player))
                        require(
                            abs(entry[j] - value["play"]) < 1e-10
                            and abs(minutes[j] - value["expected"]["min"]) < 1e-9,
                            "role control mismatch",
                        )
                        players += 1
            audit = parse_json((models / f"audit-{y}.json").read_text())
            require(audit["run_id"] == run, "incorrect baseline audit")
        require(not ids and not events and not people, "incomplete population")
    reference = parse_json((HERE.parent / "engine-results.json").read_text())
    current = parse_json((folder / "players-nba.json").read_text())["reports"]["primary"]
    for r in reference["backtest"]["30"]:
        actual = current["seasons"][str(r["season"])]
        require(
            r["candidates"] == actual["candidates"]
            and r["covered_appearances"] == actual["appearances"],
            "row count",
        )
        for stat in STATS.values():
            for key, metric in (("rps", "ranked_probability_score"), ("mae", "mae")):
                compare(
                    actual["stats"]["ridge"][key][stat], r["conditional_on_playing"][stat][metric]
                )
    return {"games": games, "players": players, "feature_ids": feature_count}


def props(folder):
    with np.load(folder / "prop-probabilities.npz") as records:
        key = {
            (g, p): i
            for i, (g, p) in enumerate(zip(records["event"], records["player"], strict=True))
        }
        cut = records["cut"]
        probabilities = {k: records[k].astype(float) for k in records.files if "_" in k}
    require(len(key) == len(cut), "duplicate players")
    rows = matched(folder.parent / "nba")
    samples = {k: [] for k in MODELS}
    for row in rows:
        _, event, player, stat = row[:4]
        if (event, player) not in key:
            continue
        i = key[event, player]
        quote = select_quote(cut[i] * 1e6, row[4:8], row[8:12])
        if quote is None:
            continue
        _, line, over, under = quote
        require(line % 1 == 0.5 and min(over, under) > 1, "invalid two-sided line")
        actual, pts, reb, ast, threes = row[12:]
        name = STATS[stat]
        checked = {"pts": pts, "reb": reb, "ast": ast, "fg3m": threes, "pra": pts + reb + ast}[name]
        if (actual > line) != (checked > line):
            continue
        for k in MODELS:
            pmf = probabilities[k + "_" + name][i]
            require(abs(pmf.sum() - 1) < 1e-6 and np.min(pmf) >= 0, "invalid probability mass")
            prob = float(pmf[int(line) + 1 :].sum() / pmf.sum())
            samples[k].append((event, prob, under / (over + under), actual > line))
    scores = {k: score(s) for k, s in samples.items()}
    reference = parse_json((HERE.parent / "engine-results.json").read_text())["props"]["scores"][
        "all"
    ]
    for k in ("quotes", "games", "market_brier", "model_brier"):
        compare(scores["ridge"][k], reference[k])
    return scores


def validate_evidence(folder):
    evidence = {}
    for tag, years in TARGETS.items():
        cache = json.loads((folder / "cache.json").read_text())
        require(cache[tag] == checksum(folder / f"{tag}.npz"), "changed matrices")
        followup = parse_json((folder / f"b1-{tag}.json").read_text())
        require(followup["protocol"] == HASH == checksum(HERE / "followup.md"), "B1 plan changed")
        for kind in ("games", "players"):
            if kind == "players" and tag == "nfl":
                continue
            label = kind + "-" + tag
            control = parse_json((folder / f"{label}.json").read_text())
            require(
                control["protocol"] == PROTOCOL == checksum(HERE / "plan.md"), "A1 plan changed"
            )
            require(
                control["input"] == cache[tag]
                and control["evidence"] == checksum(folder / f"{label}.npz"),
                "changed run",
            )
            require(
                followup["input"] == control["input"]
                and followup["source"] == control["source"]
                and followup[kind]["parent"] == control["evidence"],
                "B1 lineage mismatch",
            )
            for name, sha in control["source"].items():
                require(sha == checksum(HERE / name), f"stale source {name}")
            if kind == "players" and tag == "nba":
                require(
                    control["probabilities"] == checksum(folder / "prop-probabilities.npz"),
                    "changed distribution",
                )
                for year in years:
                    require(
                        checksum(folder / f"minutes-{year}.json")
                        == followup[kind]["cost"][str(year)]["model_sha"],
                        "changed model export",
                    )
            for group in control["reports"]:
                require(
                    followup[kind][group]["evidence"]
                    == checksum(folder / f"b1-{label}-{group}.npz"),
                    "changed B1 run",
                )
            evidence[label] = control
        evidence["b1-" + tag] = followup
    return evidence


def gates(report):
    """Apply the frozen screens. A pass here qualifies only as a research finalist."""
    g = report["games-nba"]["reports"]
    p = report["players-nba"]["reports"]
    b = report["b1-nba"]
    verdict = {}

    def test(name, results, family, threshold, value, ref=None):
        primary = results["primary"]
        for model, m in primary[family]["pairs"].items():

            def delta(row, model=model):
                return value(row, model) - (value(row, ref) if ref else 0)

            checks = {
                "material": m["delta"] <= -threshold,
                "interval": m["simultaneous"][1] < 0,
                "both_seasons": all(delta(row) < 0 for row in primary["seasons"].values()),
                "partial": delta(results["partial"]["total"]) <= threshold,
            }
            verdict[name + "/" + model] = {"passed": all(checks.values()), **checks}

    def ll(row, key):
        return row["models"][key]["log_loss"]

    def rps(row, key):
        return row["stats"][key]["relative_rps"]

    def minutes(row, key):
        return row["minutes"][key]

    def appearance(row, key):
        return row["appearance"][key]

    test("a1/price", g, "price_family", 0.002, ll, "incumbent")
    test("a1/sports", g, "sports_family", 0.002, ll, "sports")
    test("a1/rps", p, "rps_family", 0.005, rps)
    test("a1/minutes", p, "minutes_family", 0.1, minutes, "linear")
    test("a1/play", p, "appearance_family", 0.002, appearance, "linear")
    test("b1/teacher", b["games"], "family", 0.002, lambda r, k: r[k]["log_loss"], "base")
    test("b1/minutes", b["players"], "min_family", 0.1, minutes, "base")
    test("b1/play", b["players"], "play_family", 0.002, appearance, "base")
    return verdict


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, default=Path(".data/arena"))
    args = parser.parse_args()
    report = validate_evidence(args.folder)
    report["baseline_check"] = control(args.folder)
    report["quotes"] = props(args.folder)
    report["screens"] = gates(report)
    out = args.folder / "results.json"
    out.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n")
    print(out, report["baseline_check"])
    print("research finalists", [k for k, m in report["screens"].items() if m["passed"]])
    print({k: round(v["model_brier"], 6) for k, v in report["quotes"].items()})


if __name__ == "__main__":
    main()
