# W2 · Learning from roles, player form and prices

December 13, 2026 · [Initial plan](plan.md) · [Follow-up checks](followup.md) · [Player scores](players.json) · [Games](games.json) · [Exchange](market.json) · [Execution stresses](stress.json) · [Next two dates](later.json)

**The player model improved conditional distributions across every tested season and stat.** The trading simulation had enough concentration in a few games to erase its gains when those games were removed. All results use development archives. The experiments leave the original live forecasts unchanged.

## Player distributions

On the same 102,407 positive-minute appearances scored in [D1](../frontier/README.md), the combined model lowered average ranked probability score (RPS) by **0.339%**. RPS measures the squared probability error accumulated over integer thresholds. We averaged relative improvements equally across points, rebounds, assists, made threes and their points + rebounds + assists total. The simultaneous 95% interval was 0.272% to 0.407% lower. We resampled 105 whole weeks within seasons, 4,000 times, adjusting for the six comparisons in this table. Earlier experiments also examined these seasons.

| Predictor | Relative RPS vs D1 |
| --- | ---: |
| Expanding opportunity regression | −0.071% |
| Add Bayesian player states | −0.276% |
| Also react to role changes | −0.327% |
| Opportunity regression with multiple error histories | −0.121% |
| All features together | −0.339% |
| Choose on prior seasons | −0.339% |

Every version predicts before the game and incorporates outcomes at the next eligible decision, grouped at common cutoffs. The fixed player filter assumes a Gaussian random walk for minutes, with an observation variance of 36. A discounted Gamma-Poisson rate model gives 75 prior minutes to each count. Its estimates feed a regularized regression. The adaptive version increases minutes variance on a team change, at least a 14-day gap, a 25-minute change in projected teammate absences, or a five-minute shift in the three-game versus ten-game average. Team changes and long absences reduce the effective sample for scoring rates. These observable flags can miss rotation changes.

The final variant adds moving averages of earlier opportunity regression errors using weights 50%, 15% and 3.5%. Player forecasts are conditional on appearing. We fit the distribution mapping on prior seasons' out-of-sample means. The annual selection rule uses the average relative mean squared error of minutes and the five stats on earlier seasons only. It selected the combined model every time. Seasons ending in 2020, 2021, 2025, 2026 and partial 2027 improved 0.205%, 0.221%, 0.400%, 0.440% and 0.529%. The gain was 0.430% for 36,812 appearances with a role flag and 0.290% otherwise.

## Teams

The [W1](../walkforward/README.md) sample has 11,104 games. Values are mean absolute error for margin and total, and Brier for wins. Lower is better throughout. Prior price ratings update from older games. The current game's closing lines enter only after forecasting for comparison.

| Forecast | Margin | Total | Win |
| --- | ---: | ---: | ---: |
| W1 | 10.6235 | 14.8155 | 0.214487 |
| Multiple team histories and roster changes | 10.6210 | 14.7812 | 0.214407 |
| Prior price ratings added to base predictors | 10.4794 | 14.7744 | 0.210721 |
| Histories, roster changes and prior price ratings | 10.5068 | 14.6943 | 0.211408 |

On 11,102 matched games the closing spread and total achieved 10.267 and 14.350. On 1,328 matched winner prices the market scored 0.198285 and the prior-price model 0.203998. The close has a timing advantage over T−30.

## Nested marketplace tests

We matched 5,209 fresh one-cent props with positive minutes in 160 games over four weeks. The dynamic sports probabilities scored 0.242916 against D1's 0.243523 and midpoint's 0.239168. The regression combining W2, market, injury and player error history scored 0.238793 versus 0.238757 for W1. The strongest independent model need not yield the most informative market adjustment.

At each Monday we selected from earlier forecasts, starting seven days after the first observation. For selection we held outcomes until 36 hours after tip. Training the forecast itself retained the 12-hour embargo. The number of earlier eligible tight observations grew from 2,348 to 6,729. Minimizing historical Brier chose the midpoint three times and W1 once. This scored 0.239170. A separate selection maximized the lowest total simulated net across six settings. It could abstain, use the original 1¢ minimum estimated advantage or require 3¢. Inner returns use basketball outcomes for participants as a proxy. The chosen rule used 3¢ each week, choosing the role-interaction model three times and W1 once.

Outer execution included 44 nonparticipants and used actual exchange settlements. Each row uses a single-contract limit at the initial ask, the exact ticker and the specified delayed quote. No quote or worse price means no match. We apply [G1 cost scenarios](../edge/README.md). Each delay is a separate simulation. Candles give no assurance of actual fills.

| Debit precision | Delay | Matches | Net | One per game | Excluding five best games |
| --- | ---: | ---: | ---: | ---: | ---: |
| $0.01 | 1 min | 44 | +$2.66 | +$1.01 | −$2.04 |
| $0.01 | 3 min | 38 | +$3.32 | +$2.05 | −$0.41 |
| $0.01 | 5 min | 37 | +$2.49 | +$2.11 | −$1.25 |
| $0.0001 | 1 min | 72 | +$5.97 | +$2.62 | −$0.65 |
| $0.0001 | 3 min | 58 | +$3.99 | +$1.49 | −$0.77 |
| $0.0001 | 5 min | 57 | +$3.35 | +$1.85 | −$1.77 |

The cost selector lowered Brier in all four weeks to 0.238814 overall, but its game-resampled difference interval includes zero. All six game-resampled simultaneous net intervals include zero. The last week lost money in all six simulations. Excluding the five best games uses hindsight as a concentration check. Charging an extra cent per match left all six totals positive. The [next eight games](later.json) on December 12 lost money in every scenario, including −$2.03 at one minute with fine rounding. The four December 13 games graded by 8:45 p.m. Eastern had no eligible trades. Both are retrospective checks using the [W1 later-date inputs](../walkforward/README.md).

## Reproduce

Use the configured [W1 archives and offline environment](../walkforward/README.md). Replaying W1 creates the required forecast arrays. Reports are compared byte for byte. Full forecasts stay in the ignored local data folders.

```sh
source .data/arena-env/bin/activate
bash research/walkforward/replay.sh
bash research/dynamic/replay.sh
python -m pytest -q research
```

The [rotation experiment](../rotation/README.md) tests a nonlinear improvement. The [older price challenge](../prior/plan.md) uses a separate season.
