# Forecast a later consensus price offline

The [soccer model](../research/trust/soccer.json) forecasts where the normalized market average may move by closing time. It accepts decimal odds for away win, draw and home win. Use it for price research. It has no order interface. Its output has not been established as a calibrated match-result forecast.

Run this example from the project root with StatsEye installed. It uses fictional prices and standard Python.

```python
from pathlib import Path
from statseye import Scope
from statseye.consensus import Consensus
from statseye.core import instant
from statseye.online import Key, Question

model = Consensus.from_json(Path("research/trust/soccer.json").read_text())
at = "2026-12-10T17:30:00Z"

def quote(away, draw, home):
    return {"at": at, "decimal": {"away": away, "draw": draw, "home": home}}

prices = {
    "Avg": quote(3.75, 3.40, 2.02),
    "B365": quote(3.80, 3.50, 2.00),
    "BW": quote(3.65, 3.35, 2.05),
}
key = Key(Scope("soccer", "demo", "2027"), "match1", "closing")
question = Question(key, instant(at), model.classes, {"prices": prices})
result = model.explain(question)
for name in ("anchor", "closing"):
    print(name, dict(zip(model.classes, result[name], strict=True)))
print("Missing providers", result["missing"])
print("Contributions before clipping", result["effects"])
print("Model ID", model.version)
```

Use the actual availability timestamp for each quote. The example assumes simultaneous observation. The model rejects prices after the cutoff, invalid or incomplete decimal odds, unrecognized providers, mismatched sport or classes and decisions before its training window ended. The caller must match fixture identity and settlement rules, check quote freshness and provide a consistent reference panel. The model cannot verify the provenance of supplied prices.

The anchor `Avg` is required. It represents average decimal odds for each outcome. Normalize reciprocals to remove a proportional margin. For each available secondary quote, multiply its normalized difference from the anchor by the stored coefficient. Sum contributions by class, cap the change at five percentage points, floor each probability at one part per million, then normalize again. Negative coefficients are possible. These are regression coefficients conditional on the other sources. They do not rank the quality of providers.

Optional sources are `B365` for Bet365, `BW` for Bwin, `PS` for Pinnacle and `Max` for the best observed odds per class. Omit the whole provider if its quote is unavailable. With none available, typical inputs return the anchor unchanged. Check `missing` before interpreting changes. The [data source and transfer evaluation](../research/trust/README.md) explain why a change in provider mix matters.

The supplied file uses only the five training leagues and information released through May 25, 2026 at 07:00 UTC under the historical clock. Its source ID hashes the training inputs and closing prices. The model ID also covers its configuration. The [parity report](../research/trust/export.json) validates a separately trained version per season on all 20,297 test matches. Use the earlier season's fit for an earlier replay. Never backdate the current file.

The [implementation](../src/statseye/consensus.py) can represent other class counts and sports with separately fitted parameters. The supplied coefficients apply only to this soccer panel. For game outcomes and ordered player distributions, see the [online evaluation guide](online.md).

The [competitor history study and recorded trial](../research/fixtures/README.md) extend this benchmark with past price changes. The [Movement feature](../src/statseye_lab/movement.py) keeps two decayed sums and one timestamp per participant. Supply one settled observation per event in availability order, with a separate instance per competition and market. Rebuild from revised history after a correction. The first participant corresponds to the last probability in the vector. The second corresponds to the first probability. A middle probability represents a draw. Calling `difference` reads state without training. The optional `project_to` ages the existing history to the event time while preserving the decision cutoff.
