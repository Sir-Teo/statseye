# W248 · Third sport replication

After seeing the NBA and NFL tests, before fetching any NHL bars, keep
the W246 code and W247 execution rules. Use all scheduled NHL regular
season games dated October 20 to December 10 Eastern with matching
KXNHLTOTAL lines. Report coverage, verify full-game payout vs official
score and fail on any mismatch. External now trains on NBA plus NFL.
Primary test is local linked versus both local own and carry on all
eligible NHL totals at each input delay, requiring paired game and
week upper bounds below zero in all cases. Keep tight and exact
subsets, settlement and paper execution as secondary outcomes.

Frozen SHA-256 digests follow.

5a3cab56077852eb851abd9827d0d9177f55f7f47627650060908d11aa453c4a  research/crossclock/totals.py
6d283d850d4a7328a6dbe32eb0d49759d404add7580bd23ae7fd5a8debbd1bb4  src/statseye/transfer.py
