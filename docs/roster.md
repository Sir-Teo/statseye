# Pregame roster probabilities

[Source](../src/statseye/roster.py) · [NBA evaluation and live protocol](../research/starters/README.md)

Use `statseye.roster.roster` for sports with a fixed number of starters. Give one team at a time. The input for each player is the probability of appearing and the probability of starting **given an appearance**. Choose the definition of an appearance before building the inputs. An active reserve may record no playing time.

## Recompute after an injury

```python
from statseye.roster import roster

# Toy estimates for seven players, with a small allowance for missing players.
priors = {player: (0.9, 0.7) for player in "ABCDEFG"}
settings = dict(slots=5, unlisted=0.02, preserve_play=True)
before, outside = roster(priors, **settings)
after, revised = roster(priors, news={"A": "out", "B": "starter"}, **settings)
print(round(before["C"].start, 3), round(after["C"].start, 3))
# 0.694 0.756
assert after["A"].absent == 1 and after["B"].start == 1
assert abs(sum(v.start for v in after.values()) + revised - 5) < 1e-9
```

`start`, `bench` and `absent` are mutually exclusive. `bench` means the player enters as a substitute. `absent` includes every nonappearance. `play` sums both kinds of appearance. `start_if_playing` is zero by convention when the player cannot appear.

* `news` explicitly overrides a prior. Use `out` for a nonappearance, `starter` for a known starter, and `reserve` to rule out a start. A reserve retains their previous chance of appearing. The input mapping is unchanged. Never equate roster eligibility with confirmation.
* By default, independent three-state forecasts are conditioned on exactly the required number of starters. Prefix and suffix probabilities in log space avoid enumerating possible teams. This can change each player's participation probability.
* `preserve_play=True` keeps the supplied participation forecasts after overrides and shifts conditional starter log odds until the expected number of starts matches the team size. This estimates marginal probabilities. Independently sampling each marginal would violate the size constraint.
* `unlisted` is the prior start probability of each of `slots` anonymous candidates. The second returned value is their expected total after reconciliation. The W50 experiment found that 0.02 gave too much weight to missing starters in the NBA. Fit this allowance to the competition and candidate-generation rules.
* Impossible combinations fail explicitly. For example, with fixed participation and no unlisted candidates, a total appearance probability below the number of slots cannot supply a full team. The helper does not infer eligibility, positions or player identities.

The call needs only standard Python. Store the as-of time, source revisions and scenario overrides alongside the result. Recompute downstream minutes or count distributions separately. The example changes a role forecast only.
