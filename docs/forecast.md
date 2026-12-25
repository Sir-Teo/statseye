# From event history to an NBA forecast

Use the [setup and five-season import](#five-seasons-to-learn-from) first. Activate the virtual environment, then run the examples at the repository root. For a single CPU thread, set `OPENBLAS_NUM_THREADS=1` and `VECLIB_MAXIMUM_THREADS=1` before starting Python. The data store is local. No GPU, server, API key or paid feed is required.

## Try the saved example

The initial workspace includes a trained model, a frozen feature frame and the full scenario under `.data/models`. These local artifacts are ignored by Git. In a fresh checkout, follow the build commands below.

```sh
source .venv/bin/activate
python - <<'PY'
from pathlib import Path
from json import loads
from statseye.predict import compare

folder = Path(".data/models")
model = loads((folder / "nba-2026.json").read_text())
frame = loads((folder / "feature.json").read_text())
scenario = compare(model, frame, "203999", chance=0.5, prop=("203999", "pts", 29.5))
for branch in ("baseline", "plays", "out"):
    result = scenario[branch]
    print(branch, "Denver win", round(1-result["games"]["prior_prices"]["home_win"], 4))
print("50/50 mixture", 1-scenario["mixture"]["home_win"]["prior_prices"])
PY
```

This historical matchup is Denver at New Orleans on November 19, 2025. Denver was away. The model estimates a Denver win probability of 84.1% if Nikola Jokić plays and 76.5% if he sits. A hypothetical 50% chance of playing yields 80.3%. The 50% assumption is an example. The unmodified model put him near 100% to appear. Historical counterfactuals illustrate sensitivity and cannot validate an unobserved alternative outcome.

## Build an experiment

The end year identifies the target season. The following fits through the July 2025 boundary, then updates histories as 2025–26 outcomes become available. Use a new output directory for each run.

```sh
db=.data/nba.sqlite
dir=$(mktemp -d .data/run.XXXXXX)
statseye --db "$db" nba-train 2026 --first 2022 --mode historical --lead 30 \
  --output "$dir/model.json"

statseye --db "$db" nba-features 2026 --first 2022 --mode historical --lead 30 \
  --event 0022500260 --until 2025-11-20T00:30:00Z --output "$dir/feature.json"

statseye --db "$db" nba-predict 2026 --mode historical --model "$dir/model.json" \
  --event 0022500260 --until 2025-11-20T00:30:00Z --compare 203999 \
  --prop 203999 pts 29.5 --output "$dir/scenario.json"

statseye --db "$db" nba-predict 2026 --mode historical --model "$dir/model.json" \
  --until 2026-07-01T00:00:00Z --output "$dir/season.jsonl"

statseye --db "$db" nba-audit 2026 --mode historical --model "$dir/model.json" \
  --predictions "$dir/season.jsonl" --until 2026-07-01T00:00:00Z \
  --as-of 2026-07-01T00:00:00Z --output "$dir/audit.json"
```

`--until` bounds the decision window. A 30-minute model emits the snapshot exactly 30 minutes before the scheduled start. Ending the window later cannot move that cutoff closer to tip. The CLI can also take `--since`. A forecast emitted at an arbitrary time would need its own lead convention and evaluation.

Keep the feature frame for repeated questions. The Python `forecast(model, frame, overrides={"203999":"Out"})` path recomputes the decision without rereading the ledger. Use `--out ID1 ID2` or `--plays ID1 ID2` for a combined CLI scenario. `--compare PLAYER` returns the baseline, forced plays, forced out and a mixture using the fitted appearance probability or `--chance`. Scenario outputs carry overrides and leave the original observations intact. Confirmed updates belong in the ledger with a later revision.

## Interpret a row

- `games` contains three estimates of home win probability. `results` uses results, recent form and rest. `sports` adds injury context. `prior_prices` adds the prior spread rating. All three expose additive contributions in log odds. Correlated features can split or reverse contributions, so do not treat coefficients as individual causal effects.
- `players` uses a candidate set inferred from the previous ten team games, excluding a player last seen playing for another team. Exact rosters, new signings and opening-night lineups are unavailable. A missing player has no projection. The archive may contain an injury listing for someone without a recent role. These gaps generate warnings.
- `play` estimates a positive-minute appearance for this team. `if_playing` reports means conditional on an appearance. `expected` multiplies those means by the appearance probability. Historical Out reports have a small exception rate learned from earlier seasons, with 0.1 prior appearances in 100 exposures. An override to Out sets the probability and expected stats to zero. An override to play sets the probability to one. Available as a reported status does not force an appearance.
- `rotation` gives a separate regulation-only planning allocation. It rescales raw expected minutes proportionally with a cap of 48 times play probability per player. If the candidates cannot supply 240 minutes, the remainder is explicit. This allocation is a heuristic. Score the raw expected minutes against minutes including overtime. The box-score regressions do not use the rescaled allocation.
- `--prop PLAYER STAT LINE` supports `pts`, `reb`, `ast`, `fg3m` and `pra`. The line can be an integer with a push. Non-appearance is a separate state. The model does not assume settlement rules for a provider. In a comparison the mixture reports joint probabilities of appearance and each outcome. The line is supplied by the caller.
- `report_at` gives the latest eligible report availability time. `reported` preserves listed statuses. No names for a team means unknown coverage. `observed_markets` appears only for timestamped offers. See [market semantics](engine.md#timestamped-quotes).

## Reusable state

`EventFold` accepts a scope, source, fresh-state factory, update callback, version and an optional set of context kinds. It groups metadata with a visible result and processes complete events by effective time, breaking ties by ID. Results without effective time default to availability for the general reducer. The NBA reducer requires explicit event time.

For each issuance, only earlier accepted changes are available. Replacing an already used result, retracting it, modifying its context or receiving an earlier game late triggers a deterministic rebuild of that scope. In-order updates take the incremental path. An invalid reducer update resets the partial state and retains inputs for recovery. State is mutable while reducing. Capture independent feature values before advancing the iterator.

```python
from datetime import UTC, datetime, timedelta
from statseye import Ledger, Scope, timeline
from statseye.state import EventFold

def record_winner(history, event):
    history.append(event.result.data["winner"])

with Ledger("demo.sqlite") as db:  # first ingest examples/tennis.jsonl
    view = db.view(Scope("tennis", "demo", "2026"))
    fold = EventFold(view.scope, "organizer", list, record_winner, version="winners-v1")
    end = datetime(2026, 6, 1, 16, tzinfo=UTC)
    stream = timeline(view, source="organizer", until=end, leads=[timedelta(minutes=30)])
    for decision, state, key in fold.decisions(stream):
        print(decision.snapshot.event_id, list(state), key)
    assert fold.read(end)[0] == ["p2"]
```

The fold retains one version per relevant event key to support corrections. NBA team games reset at July 1 UTC. Ratings carry over at half strength and the last 30 player appearances can cross summers. Corrections arriving after the offseason boundary are outside that frozen season. Aggregate production histories and ratings are recomputed from the pinned ledger on a new CLI invocation. Stored feature frames are the fast path for repeated scenarios.

## Estimation and controls

Team ratings absorb 6% of margin surprise per side, including a two-point home bonus outside neutral venues. The prior-price rating absorbs 20% of spread surprise using archived consensus, falling back to provider 100. Missing prices skip that update. Ratings are shared across matchups. The result and previous-price signals update only when visible. Recent role losses use Out, Doubtful, Questionable and Probable weights of 1, 0.85, 0.5 and 0.1. For a teammate feature the player is excluded from their own lost minutes and points.

Training standardizes inputs within earlier seasons. Logistic regressions estimate appearances and home wins. Ridge regression jointly fits minutes and five outcomes among players who appeared. Role windows include team DNPs and exclude them from per-appearance averages. There is no future roster join. The count distributions interpolate between 40 empirical groups sorted by fitted mean, using only the training rows and capping at the outer groups. The empirical distribution mean can differ from the regression output. Rare tails, correlations between players and joint stat consistency are unresolved. There is no joint parlay probability model.

`nba-backtest` refits annually, with the next season excluded from coefficient fitting. Training requires a usable label for every decision, a unique decision per game at the requested lead and all 1,230 games for the built-in archive. Numerical fits use NumPy in batches. Season matrices are retained in memory during fitting. Inference uses JSON weights with content checks and Python math. Preserve the same interpreter, dependencies, ledger and watermark for exact reproduction.

`nba-audit` requires the full baseline JSONL for the selected decision interval and one model. It rebuilds the features at the original watermark and compares every output. Edited, missing, extra and reordered rows fail. A separate result view, optionally pinned with `--watermark`, grades labels available by `--as-of`. Later corrections can change the grade without rewriting the forecast. Scenarios are excluded from baseline evaluation. The audit can verify reproducibility. Proof of live issuance would also require a trusted external receipt log.

The first deployment is single-host research software. A production feed must supply stable entity IDs, exact receipt and processing times, roster transactions, and consistent box-score definitions. To use the recorded path, pass a distinct `--source` matching a custom adapter's schedule, result, availability and prior price facts and omit `--mode historical`. Fit a model on matching recorded history. A historical model fails the mode check on a recorded frame.

## Five seasons to learn from

After activating the development environment, use the five pinned seasons for a two-season walk-forward comparison.

```sh
set -e
mkdir -p .data
for year in 2022 2023 2024 2025 2026; do
  statseye --db .data/nba.sqlite nba-import "$year" --download
done
statseye --db .data/nba.sqlite nba-backtest 2026 --mode historical \
  --first 2022 --test-from 2025 --lead 30
```

The [results](../research/engine.md) include failures against market prices. These are historical development tests.
