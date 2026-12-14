# W224–226 · Bring in the game markets

Follow-up after W218–223. Teammate point prices harmed overall
conditional RPS. Try measurements of the two teams' scores instead.
No target player prices are used for these adjustments.

* W224. Fit one coherent joint score law to a set of possibly
  inconsistent probability estimates, minimizing relative entropy
  from the original law plus weighted squared event errors. Preserve
  its structural zeros. Use the pinned D2 NBA winner, margin and total
  book, frozen at T−30. Admit two-sided books up to two minutes old
  and five cents wide. Use midpoint, retaining every qualifying strike.
  Set penalty variance to 0.01 times squared width in cents (minimum
  one), multiplied by one plus age in minutes, as in W185. Compare
  W70 unchanged, margin plus winner, total alone and all together.
  Also test an all-markets variant giving each quote family unit total
  weight before age and width adjustments to reduce dependence on
  the number of overlapping strikes. Primary comparison is all vs W70
  on exact score log loss, with winner and team scores separately.
* W225. At T−15 constrain W212 personalized point distributions using
  each W224 forecast. Keep the original W199 candidate and unlisted
  distributions. Score expected and conditional point distributions,
  compare with W219 combined and the original W202 forecast. Include
  W218's projected lineup with the all-markets update. Require an
  improvement by game and week on both unconditional and conditional
  RPS versus W219 before recommending any new score constraint.
* W226. Use the same one-cent points decision populations and W221
  delayed cost gate, replacing the teammate signal with the difference
  between all-game markets and the unmodified W219 team constraint.
  Preserve every original quote and training deadline. Require W221's
  tests at all three leads. This exploratory sample overlaps previous
  studies. Adjust intervals within each metric and sample over the
  comparisons declared for it, using 20,000 paired game and week draws.
