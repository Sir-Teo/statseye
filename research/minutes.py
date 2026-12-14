"""CPU-only NBA minutes study. See design.md for assumptions, limitations and setup."""

import argparse
import os

os.environ.update(OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1",MKL_NUM_THREADS="1",VECLIB_MAXIMUM_THREADS="1")

from collections import defaultdict, deque
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

import duckdb
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits


def fetch(folder):
    for line in Path(__file__).with_name("minutes.sha256").read_text().splitlines():
        expected, name = line.split()
        source, end = name[:-8].split("-")
        url = f"https://basketball-data.billmill.org/nba/stats/{source}/season={end}/data.parquet"
        with urlopen(url, timeout=60) as response:
            data = response.read()
        if sha256(data).hexdigest() != expected:
            print("Archive bytes changed since the study:", name)
        (folder / name).write_bytes(data)


def load(folder):
    with duckdb.connect(config={"threads": 1, "memory_limit": "512MB"}) as db:
        for name in ("schedule", "player_game_logs", "injury_report"):
            db.read_parquet(str(folder / f"{name}-*.parquet")).filter(
                "game_id LIKE '002%'"
            ).create_view(name)
        games = db.execute(
            """
            SELECT season,game_date,game_id,home_team_id,away_team_id
            FROM schedule ORDER BY season,game_date,game_id
        """
        ).fetchall()
        # Use one saved report per game. Carrying a player's last mention forward
        # across reports could resurrect an old injury after the player was cleared.
        reports = db.execute(
            """
            SELECT game_id, team_id, player_id, i.status,
                   epoch(start_time - report_time)/60 AS age_at_tip
            FROM injury_report i JOIN schedule USING (season,game_id)
            WHERE report_time <= start_time - INTERVAL '30 minutes'
            QUALIFY report_time=max(report_time) OVER (PARTITION BY game_id)
        """
        ).fetchall()
        logs = db.execute(
            """
            SELECT game_id,team_id,player_id,min FROM player_game_logs
        """
        ).fetchall()
    minutes, status, age = defaultdict(dict), defaultdict(dict), {}
    for game, team, player, m in logs:
        assert m is not None and player not in minutes[game, team]
        minutes[game, team][player] = m
    for game, team, player, state, lag in reports:
        assert lag >= 30 and player not in status[game, team]
        status[game, team][player] = state
        age[game] = lag
    assert len(games) == len({g[2] for g in games}) == 6150
    return games, minutes, status, age


def features(history, day, states, lag):
    assert len(history) == 10 and history[-1][0] < day
    past = {}
    for player in sorted(set().union(*(box for _, box in history))):
        played = sum(player in box for _, box in history)
        if played >= 5:
            x = np.array([box.get(player, 0.0) for _, box in history])
            past[player] = [
                x.mean(),
                x.std(),
                played,
                x[-3:].mean(),
                x[-1],
                (day - history[-1][0]).days,
            ]
    # Only an aggregate measure of potential opportunity. Each player is
    # excluded from their own missing-teammate totals.
    out = {p: f[0] for p, f in past.items() if states.get(p) == "Out"}
    for p, base in past.items():
        indicators = [
            int(states.get(p) == s)
            for s in ("Out", "Doubtful", "Questionable", "Probable", "Available")
        ]
        other = [m for q, m in out.items() if q != p]
        yield p, base + indicators + [bool(states), lag, sum(other), max(other, default=0.0)]


def replay(games, minutes, status, age):
    history = defaultdict(lambda: deque(maxlen=10))
    rows = []
    for season, day, game, home, away in games:
        for team in (home, away):
            h = history[season, team]
            if len(h) == 10:
                for p, x in features(h, day, status.get((game, team), {}), age.get(game, -1)):
                    # DNP, traded away and other non-appearances for this team are zero.
                    rows.append([season, day.toordinal(), *x, minutes[game, team].get(p, 0.0)])
            box = minutes[game, team]
            assert box and 239 < sum(box.values())
            h.append((day, box))
    return np.array(rows)


def train_model(rows, n):
    return HistGradientBoostingRegressor(
        max_iter=70,
        max_leaf_nodes=15,
        min_samples_leaf=80,
        l2_regularization=5,
        early_stopping=False,
        random_state=42,
    ).fit(rows[:, 2 : 2 + n], rows[:, -1])


def evaluate(data):
    seasons, days, x, y = data[:, 0], data[:, 1], data[:, 2:-1], data[:, -1]
    scores = []
    for end in (2025, 2026):
        train, test = seasons < end, seasons == end
        assert days[train].max() < days[test].min()
        predictions = [x[test, 0]]
        for n in (6, 13, 15):
            model = train_model(data[train], n)
            predictions.append(model.predict(x[test, :n]).clip(min=0))
        scores.append(
            np.column_stack(
                [
                    np.full(test.sum(), end),
                    days[test],
                    x[test, 6],
                    x[test, 11],
                    x[test, 12],
                    x[test, 14],
                    y[test],
                    *predictions,
                ]
            )
        )
    results = np.vstack(scores)
    s, d, out, team_seen, lag, absent, actual = results[:, :7].T
    errors = results[:, 7:] - actual[:, None]
    print(
        "MAE in minutes. Subset | player-team-games | prior 10 | history model | + status | + teammate absences"
    )
    groups = [
        ("2025", s == 2025),
        ("2026", s == 2026),
        ("Pooled", s > 0),
        ("No own Out tag", out == 0),
        ("Other player out (25+ mean min), no own Out tag", (absent >= 25) & (out == 0)),
        ("No team rows in selected report", team_seen == 0),
        ("No game report", lag < 0),
    ]
    for name, mask in groups:
        print(
            name,
            int(mask.sum()),
            *(f"{v:.4f}" for v in np.abs(errors[mask]).mean(axis=0)),
            sep=" | ",
        )
    print("Pooled RMSE", *(f"{v:.4f}" for v in np.sqrt((errors**2).mean(axis=0))))
    for label, delta in [
        ("status vs history", abs(errors[:, 2]) - abs(errors[:, 1])),
        ("teammates vs status", abs(errors[:, 3]) - abs(errors[:, 2])),
    ]:
        # Ordinal 1 is a Monday. Preserve all games in the same calendar week.
        _, idx = np.unique((d - 1) // 7, return_inverse=True)
        totals, counts = np.bincount(idx, weights=delta), np.bincount(idx)
        draw = np.random.default_rng(42).integers(len(counts), size=(5000, len(counts)))
        low, high = np.quantile(totals[draw].sum(1) / counts[draw].sum(1), [0.025, 0.975])
        print(
            f"{label} MAE delta {delta.mean():+.4f}, paired week bootstrap 95% [{low:+.4f},{high:+.4f}]"
        )


def scenario(games, minutes, status, age, game, player):
    """Compare the saved report to a hypothetical absence. Never use the target box."""
    event = next((row for row in games if row[2] == game), None)
    if event is None or event[0] < 2025:
        raise ValueError("Choose a 2024-25 or 2025-26 regular-season game.")
    end, day, _, home, away = event
    options = []
    for team in (home, away):
        recent = [
            (date, minutes[key, team])
            for season, date, key, h, a in games
            if season == end and date < day and team in (h, a)
        ][-10:]
        if len(recent) == 10 and sum(player in box for _, box in recent) >= 5:
            options.append((team, recent))
    if len(options) != 1:
        raise ValueError("Player must qualify for exactly one team by recent history.")
    team, history = options[0]
    original = status.get((game, team), {})
    if original.get(player) == "Out":
        raise ValueError("Already listed Out at this cutoff.")
    n = 15 if original else 6
    prior = [row for row in games if row[0] < end]
    model = train_model(replay(prior, minutes, status, age), n)

    def predict(states):
        players, rows = zip(*features(history, day, states, age.get(game, -1)), strict=False)
        raw = model.predict(np.array(rows)[:, :n]).clip(min=0)
        return {p: 0.0 if states.get(p) == "Out" else m for p, m in zip(players, raw, strict=False)}

    base = predict(original)
    changed = predict({**original, player: "Out"})
    print(day, game, team, "report minutes before tip:", age.get(game, "missing"))
    print(player, original.get(player, "unlisted"), "-> hypothetical Out")
    if n == 6:
        print("No team report rows. History only, no teammate adjustment.")
    print("Unconstrained minutes for recent rotation only. Includes possible overtime.")
    print("player id | original | scenario | change")
    for p in sorted(base, key=base.get, reverse=True):
        print(f"{p} | {base[p]:.2f} | {changed[p]:.2f} | {changed[p]-base[p]:+.2f}")
    print(f"Covered minutes | {sum(base.values()):.2f} | {sum(changed.values()):.2f}")
    return base, changed


def run(folder, what_if=None):
    with threadpool_limits(limits=1):
        games, minutes, status, age = load(folder)
        if what_if:
            return scenario(games, minutes, status, age, *what_if)
        for year in (2025, 2026):
            print(year, sum(g in age for s, _, g, *_ in games if s == year), "of 1230 by T-30")
        evaluate(replay(games, minutes, status, age))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", nargs=2, metavar=("GAME_ID", "PLAYER_ID"))
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        fetch(Path(tmp))
        run(Path(tmp), args.out)
