"""W360. Issue from the locked pregame chain and first received break."""

from collections import Counter

import numpy as np

from research.arena.data import require
from research.intermission import plays, receipts
from research.intermission.model import designs
from research.prior.select import parse
from research.realtime.grade import revise
from statseye.core import instant
from statseye.remainder import partial_count

from .export import ARMS, STATS, correction, smooth


def state(game, body, parent, mapping):
    first = receipts.prefix(body)
    stats, club, issues = plays.prefix(first, len(first) - 1)
    directory = plays.athletes(body, mapping)
    lookup = {
        team["id"]: mapping.teams[game[team["homeAway"]]]
        for team in body["header"]["competitions"][0]["competitors"]
    }
    home, away = first[-1]["homeScore"], first[-1]["awayScore"]
    rows = {}
    for athlete, a in stats.items():
        pid = directory.get(athlete)
        if not pid or pid not in parent["players"]:
            issues["missing_candidate"] += 1
            continue
        team = lookup.get(club.get(athlete))
        if not team or parent["players"][pid]["team"] != team:
            issues["different_club"] += 1
            continue
        score = (home - away) * (1 if team == game["teams"][0] else -1)
        require(pid not in rows, "duplicate candidate")
        rows[pid] = dict(
            **{k: a[k] for k in (*STATS, *plays.EXTRAS)},
            lead=score,
            total=home + away,
            prior_minutes=parent["minutes"][pid],
        )
    require(rows, "no first-half candidates")
    ids = sorted(rows)
    return ids, {k: np.array([rows[i][k] for i in ids]) for k in rows[ids[0]]}, dict(issues)


def estimate(models, d, priors):
    out = {}
    for k in STATS:
        prior = priors[k]
        x = designs(d, k, prior)
        seen = d[k]
        half = partial_count(prior, seen, 0.5)
        by_model = dict(half=correction(half, prior))
        for arm in ARMS:
            learned = models[k][arm].predict(x[arm], seen, fallback=half)
            by_model[arm] = correction(0.9 * learned + 0.1 * half, prior)
        for p in by_model.values():
            require(
                np.isfinite(p).all()
                and (p > 0).all()
                and np.allclose(p.sum(1), 1, atol=1e-12, rtol=0),
                "invalid count forecast",
            )
        out[k] = by_model
    return out


def prices(mark, t, game, mapping, people):
    if mark is None or not mark.fresh_price(t):
        return [], dict(unavailable=1)
    expected = "KXNBAPTS-" + game["markets"][0].split("-")[1]
    b = mark.body
    lines = []
    issues = Counter()
    seen = set()
    for r in b["markets"]:
        try:
            require(r["event_ticker"] == expected, "different event")
            ok = receipts.quotes(dict(markets=[r]))
            if not ok:
                issues["incomplete"] += 1
                continue
            require(
                instant(r["open_time"]).timestamp() <= mark.at
                and t < instant(r["close_time"]).timestamp()
                and instant(r["updated_time"]).timestamp() <= mark.at,
                "not live",
            )
            info = parse(r, mapping)
            require(info is not None, "strike")
            _, team, pid, stat, k = info
            require(stat == "pts" and pid in people and team == people[pid]["team"], "identity")
            ticker = r["ticker"]
            require(k < len(people[pid]["mass"][stat]["role"]), "unsupported threshold")
            asks = ok[ticker]
        except (ValueError, TypeError, KeyError, IndexError):
            issues["invalid_or_unmatched"] += 1
            continue
        if ticker in seen:
            return [], dict(duplicate=1)
        seen.add(ticker)
        mid = (1 + asks[0] - asks[1]) / 2
        p = {name: sum(v[k:]) for name, v in people[pid]["mass"][stat].items()}
        lines.append(
            dict(
                key=ticker,
                pid=pid,
                strike=k,
                asks=list(asks),
                mid=mid,
                width=sum(asks) - 1,
                quarter=float(revise(p["role"], mid, 0.25)),
                half25=float(revise(p["half"], mid, 0.25)),
                **p,
            )
        )
    return sorted(lines, key=lambda v: v["key"]), dict(issues)


def forecast(tracker, parent, mapping, models):
    game = tracker.game
    ids, d, issues = state(game, tracker.first.body, parent, mapping)
    prior = {
        k: smooth(np.array([parent["players"][p]["mass"][k] for p in ids]), models[k]["weights"])
        for k in STATS
    }
    result = estimate(models, d, prior)
    people = {
        pid: dict(
            team=parent["players"][pid]["team"],
            state={name: v[i].item() for name, v in d.items()},
            mass={
                k: {arm: p[i].tolist() for arm, p in group.items()} for k, group in result.items()
            },
        )
        for i, pid in enumerate(ids)
    }
    lines, skipped = prices(tracker.price, tracker.cut, game, mapping, people)
    return dict(
        event=game["event"],
        espn=game["espn"],
        teams=game["teams"],
        tip=game["tip"],
        cut=tracker.cut,
        pins=tracker.pins(),
        parent=parent["hash"],
        pregame_finished=parent["finished"],
        watermark=parent["watermark"],
        people=people,
        issues=issues,
        lines=lines,
        skipped=skipped,
    )
