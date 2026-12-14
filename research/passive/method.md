# W16 · Public trade replay method

## Data and clocks

Use the [W15 forecast](../impact/README.md) at T−30, after its original warm-up of 100 released examples. The forecast comes from a regression trained on earlier game price movements. Predictions at the same time share the same fitted parameters. Previously observed five-minute-to-tip prices are withheld until twelve hours after scheduled tip. No trade in this new archive influences the choice of side. Reconstruct the W15 forecasts and require agreement with its published movement errors on all tight games and the late-news group.

Fetch the home contract alone. Use the exchange's [historic endpoint](https://docs.kalshi.com/api-reference/historical/get-historical-trades) and [recent endpoint](https://docs.kalshi.com/api-reference/market/get-trades), pinning the historical cutoff and each response. Preserve the precise ticker and query timestamps, follow all cursors and fail on loops, duplicate trade IDs within a contract, unqualified timestamps, invalid sides or inconsistent price complements. Exclude block trades. Keep microsecond timestamps and represent dollars in ten-thousandths and quantities in hundredths. Compare the independent [W7 bars](../flow/README.md) and print quantities in each minute from T−30 up to T−5. Missing bars remain flagged. A trade in an unobserved minute counts as a discrepancy. Any discrepancy is recorded and triggers a separate comparison restricted to games with all 25 minutes verified.

## Orders and inventory

At the delayed decision, require an exact two-sided quote with positive width up to 1¢. Use the bid for the outcome selected at T−30. The opposite outcome's ask determines that bid by complement. One simulated order per game, held for five minutes. Exclude trades exactly on either boundary. A buyer of YES consumes offers on YES and can reach a resting bid on NO. A buyer of NO can reach a resting bid on YES. Filter on both aggressor side and price. For each resting order, use the following quantity in contracts.

```
available = max(0, traded_at_limit − queue_ahead) + traded_through_limit
```

Require at least one contract of available volume and charge the bid. The strict scenario counts only transactions through the limit. Fixed priority is a sensitivity assumption. The tape cannot establish queue depth, cancellation order, how the exchange would respond to an extra order, or whether the quoted bid could still be posted. Crossing a stale quote could also change fee status. [Lehalle and Mounjid](https://arxiv.org/abs/1610.00261) discuss the interaction between latency and adverse selection in limit orders. Their work motivates the sensitivity tests. The queue sizes here are hypothetical.

For a matched entry, compare the T−5 midpoint with the initial bid and subtract the modeled entry fee. That value cannot be realized at will. Also compute the game's final binary payout less entry costs. For active exits use the ask for the opposite outcome at T−5, so the completed pair has value one dollar. A missing exit quote leaves the original outcome exposed to settlement. A successful second passive order also completes the pair. Never count a second leg without a first. Sum paired and residual results to avoid selecting only successful exits. No capital, collateral, taxes or rebates are modeled.

Use the [exchange fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf) as a reference for scenario design. Apply 0.0175 × price × (1 − price) to resting orders and 0.07 × price × (1 − price) to aggressive orders. Round each total debit up to $0.0001. Repeat specified comparisons with zero maker fees or with whole-cent debit rounding. Actual schedules, series multipliers and rounding policies can differ over time. These are stress scenarios and do not reconstruct historical account charges.

## Comparison and uncertainty

Keep the original game count as denominator and value missed entries at zero. Compare with taking the opposite side at the same time. The random-direction control is the exact average of the two potential results in each game. It represents an equal-probability choice before observing later transactions. Both hypothetical orders share one tape and cannot be assumed to execute simultaneously.

Use 4,000 paired week draws within season, preserving each game's entry, opposite direction, exit and settlement together. Adjust percentile intervals for three delays per main comparison and nine delay-policy pairs per longer-exit comparison. The resampling treats the existing forecasts as fixed and does not account for all project-wide exploration or uncertain queue positions. The later exit analyses were designed after seeing the earlier comparisons. They need independent validation.
