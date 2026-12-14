# W471–475 · Can flexible prices recover missed opportunities?

W466 attributes much of the difference between immediate and delayed
paper results to missed matches. Keep all W383 tight quarter signals,
choosing the same one per player and game. Use the existing prints
from both calendars. Exploratory, with no new requests or orders.

1. Take the first same-side aggressive trade strictly inside each
   W384 window after 1, 5, 15, 30, 60 or 180 seconds. Require a full
   contract at the first timestamp across ties and charge at least
   the worst observed tied price. A failed first trade ends the
   attempt. Keep the Q3 veto and the original one-unit fee.
2. Reproduce W384 charging the original ask. For the challenger
   freeze the maximum entry price at decision time. Permit a price
   above the original limit only if the same estimate still has at
   least one cent of surplus after the rounded debit. Debit rounding
   is in cents regardless of quote precision. Charge the worse of
   the initial limit and the first timestamp price. Show sensitivity
   charging the maximum allowed price even on favorable trades.
   Record extra matches and incremental profit separately. Do not
   change side or choose another threshold.
3. Report the partition of W466 immediate net by no same-side print,
   insufficient first quantity, price too high and matched. Show how
   much incremental spending reduced the last group's immediate net.
4. Pair by game and UTC week with 20,000 samples over signal games
   per calendar. Correct for the six delays and three questions
   (challenger, incremental over original, maximum-debit sensitivity).
   Require positive lower bounds and favorable halves and removing
   the best game for each. A print is evidence of another transaction
   and cannot establish fill probability.
