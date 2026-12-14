"""C1. Isolate the effect of a stale report at a fixed decision time."""

import json
from datetime import timedelta
from pathlib import Path

import numpy as np

from statseye import Ledger, nba
from statseye.core import canonical, digest, parse_json
from statseye.nba_features import frames, inputs
from statseye.predict import _project, validate

from .arena.data import HORIZON, checksum, load, require
from .arena.metrics import intervals, losses
from .arena.rotation import evaluate

PLAN = "b134a8c4b3cf9259273aceda36029c25b8eeb5b6a3279a77f64c131faec94855"


def select(roles, old, new):
    out = {
        p
        for p, r in roles.items()
        if r["role_min"] >= 25 and old.get(p) != "Out" and new.get(p) == "Out"
    }
    peers = {p for p in roles if old.get(p) == new.get(p)} if out else set()
    return out, peers


def predict(row, control, bundle):
    g, profiles = inputs(row)
    model, people = _project(control, g, profiles, {})
    result = {}
    for p, r in profiles.items():
        base = people[p]["expected"]["min"]
        tree = base
        if r["team_report"]:
            play, mins = evaluate(bundle, [r[k] for k in bundle["keys"]], missing=False)
            tree = play * mins
        result[p] = (base, tree)
    return model["prior_prices"]["home_win"], result


def pairs(db):
    pending = {}
    for row in frames(
        db,
        first=2022,
        year=2027,
        until=HORIZON,
        leads=[timedelta(minutes=k) for k in (90, 30)],
        mode="historical",
        source=nba.SOURCE,
        emit_from=2025,
    ):
        g = row["event_id"]
        if row["lead_seconds"] == 5400:
            require(g not in pending, "duplicate 90m")
            pending[g] = (row["starts_at"], {k: v["listed"] for k, v in row["teams"].items()})
            continue
        start, old = pending.pop(g)
        require(start == row["starts_at"] and row["lead_seconds"] == 1800, "unmatched starts")
        yield row, old


def sample(folder):
    d = load(folder, "nba")
    indices = {v: i for i, v in enumerate(d["event"])}
    with np.load(folder / "games-nba.npz") as forecasts:
        games = dict(zip(forecasts["event"], forecasts["incumbent"], strict=True))
    players = {}
    for group in ("primary", "partial"):
        with np.load(folder / f"b1-players-nba-{group}.npz") as r:
            for g, p, y, b, v in zip(
                r["event"],
                r["player"],
                r["minutes"],
                r["min_base"],
                r["min_linear_gate"],
                strict=True,
            ):
                players[g, p] = (y, b, v)
    models = {}
    for year in range(2025, 2028):
        control = parse_json((folder.parent / "models" / f"nba-{year}.json").read_text())
        validate(control)
        bundle = parse_json((folder / f"minutes-{year}.json").read_text())
        require(
            bundle.pop("id") == digest(canonical(bundle))
            and bundle["control"] == control["model_id"],
            "model identity",
        )
        models[year] = (control, bundle)
    game_rows, people = [], []
    with Ledger(folder.parent / "dec13.sqlite") as db:
        for row, old in pairs(db):
            g = row["event_id"]
            i = indices[g]
            require(row["feature_id"] == d["feature"][i], "changed decision")
            if not np.isfinite(d["margin"][i]):
                continue
            yr = int(row["season"])
            stale = row | {"teams": {k: t | {"listed": old[k]} for k, t in row["teams"].items()}}
            early, a = predict(stale, *models[yr])
            fresh, b = predict(row, *models[yr])
            require(abs(games.pop(g) - fresh) < 1e-10, "game drift")
            any_out = False
            for k, t in row["teams"].items():
                out, peers = select(t["roles"], old[k], t["listed"])
                any_out |= bool(out)
                for p in t["roles"]:
                    y, base, tree = players.pop((g, p))
                    require(
                        abs(base - b[p][0]) < 1e-9 and abs(tree - b[p][1]) < 1e-9, "minutes drift"
                    )
                    people.append(
                        (g, yr, d["cut"][i], p, p in out, p in peers, p in old[k], y, *a[p], *b[p])
                    )
            game_rows.append((g, yr, d["cut"][i], any_out, d["margin"][i] > 0, early, fresh))
    require(not games and not players, "missing cases")
    return {
        key: np.asarray(col)
        for keys, rows in [
            ("event year cut affected win stale fresh", game_rows),
            (
                "pg py pc player out peer prior minutes linear_old tree_old linear_new tree_new",
                people,
            ),
        ]
        for key, col in zip(keys.split(), zip(*rows, strict=True), strict=True)
    }


def summarize(d, years):
    m = np.isin(d["year"], years)
    s = np.isin(d["py"], years)

    def compare(year, cut, old, new):
        pair = intervals(year, cut, old, {"update": new})["pairs"]["update"]
        return dict(
            stale=old.mean(), fresh=new.mean(), delta=pair["delta"], interval95=pair["interval95"]
        )

    def game(mask):
        y = d["win"][mask]
        return dict(
            n=len(y),
            log_loss=compare(
                d["year"][mask],
                d["cut"][mask],
                losses(d["stale"][mask], y),
                losses(d["fresh"][mask], y),
            ),
        )

    def players(mask):
        y = d["minutes"][mask]
        result = dict(
            n=len(y),
            games=len(set(d["pg"][mask])),
            appeared=int((y > 0).sum()),
            prior_listing=int(d["prior"][mask].sum()),
        )
        for k in ("linear", "tree"):
            result[k] = compare(
                d["py"][mask],
                d["pc"][mask],
                abs(d[k + "_old"][mask] - y),
                abs(d[k + "_new"][mask] - y),
            )
        return result

    return dict(
        all_games=game(m),
        affected_games=game(m & d["affected"]),
        candidates=players(s),
        newly_out=players(s & d["out"]),
        same_status_teammates=players(s & d["peer"]),
    )


if __name__ == "__main__":
    folder = Path(".data/arena")
    require(checksum(Path(__file__).with_name("late-news.md")) == PLAN, "changed C1 protocol")
    cases = sample(folder)
    file = folder / "late-news.npz"
    np.savez(file, **cases)
    report = dict(
        primary=summarize(cases, [2025, 2026]),
        partial=summarize(cases, [2027]),
        protocol=PLAN,
        evidence=checksum(file),
        source=checksum(Path(__file__)),
        input=checksum(folder / "nba.npz"),
    )
    (folder / "late-news.json").write_text(
        json.dumps(report, allow_nan=False, indent=2, sort_keys=True) + "\n"
    )
    print(folder / "late-news.json")
