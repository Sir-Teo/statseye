# A shared forecast clock for games and player stats

StatsEye can compare models across competitions using the same two operations. At a decision time it asks for probabilities. When a result becomes available it sends the original forecast and the released outcome to the learner. Between those times, a game can have started or even finished without influencing a later prediction.

The [four-sport replay](../research/universal/README.md) uses this loop for NBA, NFL, soccer and tennis. The same scoring code also checks five NBA player count distributions. Everything in the core runs on CPU with standard Python 3.11 or later.

For a separate example of forecasting a later market price from multiple providers, see the [portable consensus model](consensus.md).

## Try one match

From the repository root with the package installed, run the following commands.

```sh
mkdir -p .data
statseye --db .data/duel-demo.sqlite ingest examples/tennis.jsonl
statseye --db .data/duel-demo.sqlite duel-backtest --scope tennis demo 2026 \
  --source organizer --scale 1 --until 2026-06-01T16:00:00Z --predictions
```

The first decision is at 12:30 UTC. All four models start at 50% per player. The 15:00 result contributes to the summary. Move the end time to 14:00 and the same prediction will be pending. This baseline sees the participants and venue only. To incorporate fitness, roster or other facts, build a model using the full deadline snapshot as described below.

For a larger run, use the [NBA archive import](../README.md#start-with-the-nba) and then run the following command.

```sh
statseye --db .data/nba.sqlite duel-backtest --scope basketball nba 2026 \
  --mode historical --source nba-archive-v1 --scale 13 --home 2 \
  --until 2026-07-01T00:00:00Z
```

The CLI reads one season at a time. The [research adapters](../research/universal/data.py) pass multiple seasons directly to the Python API to carry ratings forward. Default recorded mode uses receipt clocks. Historical mode admits reconstructed availability times. Pin a ledger view with `--watermark`. Set `--lead` in positive minutes (default 30). The inclusive `--since` limit filters displayed and scored decisions, keeping earlier warm-up. Use `--output` with a new path to save JSON Lines.

## Bring another two-sided competition

1. Write [ledger facts](engine.md) under a scope of sport, competition and season. Use a trusted source for schedules and results. Keep participant IDs stable across games. Schedules need a scheduled start and `participants` in first, second order. The first competitor is labeled home. For neutral venues set `neutral` true. Assign sides independently of results even for winner-first source files.
2. Results can carry `points` keyed by participant, `teams` with a numeric `pts` per participant, or just `winner` for a unit win margin. A result may carry an `expected_margin` in score units for the first participant. It enters training only at result release. If you lack this field, the history model uses the scores update. The command does not join separate odds facts. Give subsequent corrections higher revisions.
3. Set a positive margin noise scale and first-player advantage in score units. For draws set a positive `--draw-band` measured in units of that scale. Ordered output is away, draw, home or away, home. A tie with no draw support raises an error. Choose constants on prior seasons.
4. Review forecast IDs, counts, and the summary. Superseded decisions remain in the audit trail. The adapter leaves obsolete ungraded forecasts pending and associates a moved game with its new eligible deadline. Explicit result withdrawals are reported separately.

[Strength](../src/statseye/strength.py) compares venue only, a rating that updates by 6% of unexpected margin per competitor, a rating that uses 20% of unexpected historical market margin when available, and a filter that tracks uncertainty about each competitor. Ratings are scoped by sport and competition and shrink halfway toward zero between consecutive seasons. Supply non-overlapping seasons in chronological order. These are simple reference models. The adaptive mixture remains an experiment.

## Define a different prediction

The [online API](../src/statseye/online.py) accepts a chronological iterable of questions and resolutions. This complete example forecasts ordered counts on a fixed support with an overflow bucket.

```python
from datetime import UTC, datetime, timedelta

from statseye import Scope
from statseye.online import Key, Question, Resolution, evaluate

class Frequencies:
    def __init__(self):
        self.counts = [1, 1, 1]

    def predict(self, q):
        total = sum(self.counts)
        return {"counts": [v / total for v in self.counts]}

    def learn(self, forecast, result):
        i = forecast.question.classes.index(result.outcome)
        self.counts[i] += 1

scope = Scope("soccer", "demo", "2026")
t = datetime(2026, 1, 1, tzinfo=UTC)
a, b = [Question(Key(scope, event, "goals-30m", "player7"), t + timedelta(days=i),
                 ("0", "1", "2+"), {}, ordered=True)
        for i, event in enumerate(("match1", "match2"))]
rows = [a, Resolution(a.key, t + timedelta(hours=4), "1", 1), b]
run = evaluate(rows, Frequencies, models=["counts"], version="goals-v1")
assert run.forecasts[b.key].probabilities["counts"] == (0.25, 0.5, 0.25)
assert run.report()["pending"] == 1
```

* Give each question a unique scope, event, target and subject. Encode lead time and reissues in the target. Choose outcome classes and order before seeing the result. Use unordered classes for nominal outcomes. Define separate questions for separate marginals. The runner does not infer their joint distribution.
* Use `Question.from_deadline` for a full ledger snapshot, including available status updates. It rejects result facts, late facts and mixed events. Use `Resolution.from_result` for the authoritative label. For custom adapters, ensure every field was available at cutoff. Test by changing unreleased results. The runner cannot detect a label hidden in an input field or an external file read by a model.
* Make `predict` read-only with respect to learned state. Return probabilities in class order summing to one, or an explicit `None` for each abstaining model. Return a fresh, reproducible learner from the factory. Include code, configuration and input vintage identifiers in your version. The forecast hash covers the declared version, model names, released training history, question and predictions. It excludes unrelated ledger watermark changes.
* Releases at the same timestamp precede decisions. A question's own result must arrive strictly later. The newest authoritative revision wins. Corrections rebuild training in first-release order against the original forecasts. A withdrawn label drops out of training. A corrected release timestamp can therefore be later than the next record during rebuilding. Use the stored decision time when modeling elapsed time. Prior predictions stay frozen. Specify `until` to reproduce an earlier grading state.
* The report shows pending, withdrawn and missing counts. Scores use only resolved questions where every declared model forecast. Natural log loss is unavailable when an observed outcome has zero probability. The report counts such events. Half the multiclass Brier sum equals binary Brier for two classes. Ranked probability score (RPS) sums squared cumulative errors over all nonterminal thresholds for ordered questions. Lower is better. Filter with `report(select=...)` to compare like supports and horizons.

The runner retains issued vectors and results in memory. Rebuilding after a correction costs a pass over current labels. Isolate independent competitions or model states to bound memory. The [NBA parity check](../research/universal/props.py) can batch frozen forecasts because it never updates a model. Splitting a learning run that way would silently discard history.
