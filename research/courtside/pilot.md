# W236–238 · Forward measurement on unseen NBA games

December 14, 2026 through January 10, 2027 Eastern, regular season.
End January 11 at 19:00 UTC. Local forecast and paper measurement only.
No orders or changes to upstream workers. Use a dedicated versioned
append-only journal. Never fill missed windows retrospectively.

W236. At 90, 30, 15 and 5 minutes before tip, start one public event
book request per winner, spread and total family in the previous
75 seconds. Retain the complete responses, HTTP dates and local
receipts. Discard late, stale, inactive, malformed or incomplete books.
Use only the home winner and active half-point strikes, spread at most
five cents and response age at most 120 seconds at the input deadline.
Age is HTTP snapshot age, not time since the last quote change. Apply
W233 to the last E1 snapshot finished in the preceding three minutes
and available by the input deadline. Store each exact law's digest and
summary. Give forecasts one minute after that cutoff to finish. Keep
the first immutable record. Log missing inputs and quote counts. An
absent book contributes no evidence. Compare on matched games only,
show coverage. Primary T−30 exact score log loss of all versus base
and simple. Include raw winner midpoint separately.

W237. At T−30 retain D1 points. Reconstruct W24 from the same E1 and
paired W10 snapshot through frozen W11/W17/W19 components. W24's
stint and matchup archives stay fixed. Use the W10 full appearance
probabilities at T−15 with these T−30 players and the T−30 score
models. Require identical candidate identities and teams. Grade both
priors, with and without each constraint in W234. Primary W24 all
versus base and simple, player-weighted unconditional point RPS.
Report conditional RPS, exact scores and appearance Brier as well.
No player price enters these distributions.

W238. At T−14 use the latest recorded player point book available
15 seconds beforehand, at most two minutes old and valid through
the deadline. Grade one-cent lines against their midpoints for
positive minutes. Record the W235 capped revision and the W24 version.
For each, choose only the highest qualifying surplus per game above
the W170 one-cent minimum, ties broken by ticker. Keep that original
side and limit. Observe first published refresh received in the
90 seconds after each 1, 3 and 5 minute delay. Score only displayed
price movement and accessibility. The local record lacks actual fills,
trade volume and authoritative settlement rules. Do not infer realized
profits or exchange payouts.

Issue each forecast within the last 15 seconds of its one-minute
computation window. Freeze source watermarks, verify parent hashes,
and void changes to participants, tip or cancellations. Grade once
after both result availability and tip plus 12 hours. Require a final
score and consistent participants. Keep missingness separate, and
check replay against immutable records. Publish descriptive losses
only during the trial. No promotion or threshold changes from this
sample. Results depend on the local machine and collectors staying up.
