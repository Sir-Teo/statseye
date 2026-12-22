# W637: does what ships carry to sports it has never met?

Written before anything was scored. Counts of games and sides, and how each file writes a score, were seen.

**Asked.** `fit(past)` as it ships, with no hint about the sport and nothing changed, on sports that no number, step or
rule of it was chosen on: handball, college ice hockey, field hockey and women's football, German ice hockey, rugby
between nations, and rugby sevens. The handball Champions League is asked with `about=`, beside the German league.

**Beside.** An Elo whose step, home edge, carry between seasons and use of the margin are all found on the same past
games. For the Champions League it may learn from the league too, and is taken whichever way did better on the past.
A level game asks an Elo nothing, so those are left out of both.

**Windows.** 100 to 6,000 games to learn from, then the next 400 to 1,500, up to four a size, all frozen in
`frozen35.json`. The loss is the log loss of who won. Whole weeks are resampled.

**Expected.** Better than the Elo on average, with the 95% interval wholly below zero, and no sport wholly worse. If a
sport is wholly worse, that is reported as it is, and is where to work next. Beside it: of the sides given 50, 60, 70, 80
and 90% or more, how many won.

**Nothing ships from this.** It is a test of what already does. No odds exist here, so it says nothing of the closing price.

**Sources.** OpenLigaDB (Open Database License 1.0) and github.com/octonion (MIT; the college results come from
stats.ncaa.org and the rugby from World Rugby, whose own terms apply). Private research; no data is passed on.
