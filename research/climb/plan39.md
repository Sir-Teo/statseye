# W641: what else a game shows, held back more firmly

Written before the count. Seen before it: how many games each file has, and which numbers it holds.

**What W640 found.** Over ten groups the change was −.0048 [−.0058, −.0039], but the WNBA was worse by .0036 [.0016, .0055].
No group may be, so that version did not ship.

**Why it harmed.** With more windows the WNBA was still worse, by .0021. Its margins tell nearly all there is, so thirteen more numbers
are mostly noise. A gain on the same past games that set the weights is also partly flattery.

**What changes.** Two numbers, and nothing else. The weights are held to nothing ten times as firmly (300 a number, not 30), and past
games must have been told better by 3 in summed log loss, not 2. On the sixteen groups seen so far, with up to ten windows a size, that
gives −.0044 where the first gave −.0053, and the worst group +.0004 where the first had +.0021. Judging each game only by weights found
before it was tried too, and gained less for the same harm.

**Test.** Seven groups whose box scores were not used in finding this: the NBA, college football, MLB, men's and women's tennis,
Australian football with its quarters, and T20 cricket within India. Sizes, windows and resampling are as in W640.
Their margins were seen in earlier rounds. W595 found that box scores add little in the NBA once past closing prices are learned from.

**It ships if** the mean change has its 95% interval wholly below zero, no group is wholly above zero, and none is worse by .002 or
more over the sizes under 1,000 games. If it does not, `fit` leaves `measures` alone as before, and this search ends here.

**Sources.** SportsDataverse (CC BY 4.0, from ESPN), Retrosheet (its notice is kept beside the files), the tennis archives (research
only), akareen/AFL-Data-Analysis (MIT), Cricsheet (ODC-By).
