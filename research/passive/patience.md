# W16 · Longer passive exits

Follow-up after the short exit test showed that residual inventory consumed the paired gain. Freeze the entry windows and the original signal. Keep each one-contract bid open for five minutes. After that fixed window ends, try to buy the complement through T−5. Use two policies.

1. Rest at the first available exact tight bid through T−5. Do not chase a moving price.
2. Cancel and rejoin the current bid at each minute boundary when an exact tight quote exists. Lose all priority on each new posting, including unchanged quotes.

Also hold the original T−15 exit bid for ten minutes as a duration-only control. Ignore boundary prints. Apply the same fee scenarios and queue assumptions on both legs as before. Every residual position still incurs the T−5 ask and taker fee or settlement if the ask is missing. Simulating an immediate cancellation or a standing bid based on a bar close is optimistic. Include five seconds of additional latency per order, and test strict trade-through on both legs. Report news games, both seasons, the other tight games and the opposite side. Adjust the pooled week resamples across three delays and three policies. Consider a result fragile if it needs short queues, perfect cancellation, free entry or unobserved depth. Do not use realized exits to filter eligible entries.
