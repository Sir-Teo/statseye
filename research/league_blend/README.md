# Combining two league forecasts

[Current results across 433 league-seasons](archive.md) · [0.2.0 results](release.md) · [How to use Blend](../../docs/gui.md#adaptive-league) · [Evaluation plan](plan.md) · [Implementation](../../src/statseye/league_blend.py)

**Blend is [frozen at v56](../freeze/README.md)** until it has been compared with v7 on games saved before play. [Changelog](changelog.md).

Blend is an experimental option in Adaptive league. The normal Quick replay and Adaptive forecasts are still available. These checks concern match outcomes using scores. They do not evaluate the separate fixture model with extra statistics or the simulation of final standings.

[Baseball v56](baseball_confidence.md) adjusts confidence using earlier runs allowed while preserving every favorite with automatic draws. Both losses fell in all six comparisons, even when omitting any one evaluation season from scoring. The season-based intervals include zero. In the wider archive both losses rose slightly with 20–99 earlier results.

The [basketball trial using results after one day off](basketball_day_off.md) raised both probability losses in all six comparisons. It lost five correct picks with restarts and gained four with continuous history across the recent NBA and transfer games. Giving the trial less weight by schedule group cannot fix both samples. We kept v55.

The [baseball trial using runs allowed at five-game intervals](baseball_prevention.md) improved both probability scores in all six comparisons. It gained 22 correct picks with restarts and 15 with continuous history. After swings in form it lost seven with restarts and gained six with continuous history. We kept v55.

[Australian football v55](afl_balance.md) adjusts confidence from each team's earlier home and away game counts with automatic draws. In 2018–24 both probability losses fell slightly under both histories and every favorite stayed the same. The gains disappear if 2024 is excluded from scoring. All four season-based intervals included zero.

The [handball trial adjusting for the first meeting when teams reverse venues](handball_rematches.md) lowered both probability losses under both histories. It gained three correct picks with restarts and lost two with continuous history. The two sets of changed favorites had no games in common. We kept v54.

The [Other trial using the interval between games](other_interval.md) lowered both probability losses across eight sports under both histories and in all 15 required simulation comparisons. It lost two correct picks with restarts and 25 in the first group of stable simulations. We kept v54.

The [basketball trial using the size of earlier margins at home and away](basketball_margin_size.md) lowered both probability losses in the 2023–26 NBA but raised half Brier on the earlier NBA and WNBA games combined. Across the evaluation games it lost 22 correct picks with restarts and one with continuous history. We kept v54.

The [Australian football trial estimating home advantage by team](afl_venue.md) improved both probability scores and gained five correct picks with continuous history. It worsened both scores and lost two picks with season restarts. On common games, the direction followed the history used for the venue estimate under either baseline. We kept v54.

The [tennis trial using other wins by recent opponents](tour_advancement.md) improved both probability scores with a restart but lost five correct picks. With 2025 history it lost ten picks and worsened both scores on each tour. We kept v54.

The [baseball trial using one-run games at home and away](baseball_one_run.md) gained 17 correct picks with restarts and 13 with continuous history. It lost 12 and nine respectively after swings in form and worsened both probability scores in all six required comparisons. We kept v54.

The [soccer trial using the number of matches on earlier dates](soccer_dates.md) lowered both probability losses across 22 divisions overall. It lost five correct picks with restarts and 13 with continuous history. With continuous history both losses rose in the two primary divisions combined and with 2–99 earlier results. We kept v54.

[College football v54](college_gaps.md) uses earlier margins against opponents with shorter records. With automatic draws in 2024–26, it gained six correct picks with restarts and four with continuous history. Both losses fell overall under each history. With continuous history, only 2024 improved on half Brier.

[Ice hockey v53](hockey_confidence.md) adjusts confidence using both teams’ goals per game with automatic draws. In the 1992–98 NHL and pooled transfer seasons both losses fell under each history and every favorite stayed the same. The gains were small and only the main restart intervals excluded zero.

Two NHL winner trials lowered half Brier and log loss in all four comparisons. The [goal share and game totals trial](hockey_share.md) broke even on picks with restarts and lost three with continuous history. The [goals conceded trial](hockey_conceded.md) lost five with restarts and gained five with continuous history. We kept v52.

[American football v52](football_weekday.md) adjusts confidence using recent Monday wins. Both probability losses fell in the 2015–25 NFL regular seasons with restarts, two-season blocks and continuous history. Every favorite stayed the same. All six season-based intervals included zero and the playoff scores worsened. We rejected the separate AFL rule using Friday wins because it lost two correct picks with continuous history.

[Tennis v51](tour_exits.md) adjusts confidence using the two players’ match counts since a break before each earlier loss. Half Brier and log loss fell across ATP and WTA together in 2026, with a restart and with 2025 history. Every favorite stayed the same. With history, WTA improved, ATP worsened slightly and the paired weekly intervals for the overall changes included zero.

The [tennis winner trial using run lengths before every match](tour_entries.md) lost 15 correct picks with a restart and 11 with 2025 history. We rejected that rule before testing the separate v51 confidence adjustment on the same seasons.

The [soccer trial using the favorite’s scoring record](soccer_scoring.md) improved 15 of 18 probability comparisons and kept every favorite. All three losses rose in the first 2–99 results with continuous history. Gradually increasing the weight with diminishing increments cannot fix the log loss increase in those games. We kept v50.

The [college football trial counting home games played by earlier opponents](college_hosts.md) improved both probability scores and gained five correct picks with season restarts. With continuous history, half Brier rose in all three evaluation seasons and the trial lost three correct picks. We kept v50.

The [tennis trial comparing losses against shared and unshared opponents](tour_shared.md) gained nine correct picks in 2025 but lost 15 with a restart in 2026 and nine with 2025 history. Both probability losses rose in each evaluation. We kept v50.

The [hockey trial using odd goal totals](hockey_parity.md) reduced half Brier and squared draw error in all four required comparisons. It also reduced log loss in three, but log loss rose with season restarts in the 1992–98 NHL. Every favorite stayed the same. We kept v50.

[Other v50](other_history.md) refines automatic draw estimates using the final winner odds, league scoring totals and the amount of history available. Half Brier, log loss and squared draw error fell on the eight-sport comparison under both histories and on the continuous 213-season archive. The eight-sport gain with continuous history came entirely from hockey and was very small. Soccer lost ground slightly. Every favorite stayed the same.

The [handball trial giving extra credit for wins over strong opponents](handball_quality.md) raised half Brier every evaluation season under both histories. It cost six correct picks with restarts and broke even with continuous history. In the continuous replay, any fixed average of the 15 forecasts tested that changes a favorite raises half Brier. We kept v49.

[Other v49](other_schedule.md) adjusts winner odds for earlier opponents and recent surprises with automatic draws. Across eight sports with labels withheld, both probability scores improved slightly under both histories. Correct picks increased by nine with restarts and stayed level with continuous history. The restart gain came from ten additional correct soccer picks and one fewer in handball. Both probability scores improved on all four evaluation sets of simulated leagues, including the first five games after changes in strength.

The [baseball trial using earlier opponents’ home margins](baseball_hosts.md) gained 13 correct picks with season restarts and 15 with continuous history. It lost 15 picks after swings in form with restarts, and five of six required probability comparisons worsened. Baseball keeps its v48 forecasts.

The [soccer trial using opponents’ subsequent results](soccer_follow.md) improved both probability scores in England and Germany, but raised both losses in the other 20 divisions combined. It cost 35 correct picks across the 22 divisions under each history. Soccer keeps its v48 forecasts.

[Tennis v48](tour_follow.md) adjusts confidence using how former opponents performed after their meetings with each player. In the 2026 ATP and WTA replay, half Brier fell from 0.221523 to 0.221429 with a restart and from 0.215691 to 0.215626 with 2025 history. Log loss also fell and every favorite stayed the same. With 2025 history, both losses rose slightly on ATP. The pooled gains are small and the weekly uncertainty intervals include zero.

The [tennis trial using gaps between matches](tour_spacing.md) lost 21 correct picks with a restart and 32 with continuous history. We rejected it before testing the separate v48 confidence rule.

The [basketball trial after four away dates](basketball_road.md) lowered both probability losses in the 2023–26 NBA and raised them in the 2005–15 NBA and 2012–26 WNBA. Across those samples the trial lost seven correct picks with restarts and five with continuous history. We kept v47.

The [handball trial using common opponents](handball_shared.md) gained four correct picks with season restarts and three with continuous history. Half Brier rose under both. In the 920 continuous games, any fixed average of the 14 forecasts tested that changes even one favorite raises half Brier. We kept v47.

The [hockey trial using goals per game](hockey_rates.md) lowered half Brier and log loss in the main and transfer samples under both histories. It lost six correct picks with season restarts and broke even with continuous history. We kept v47.

The [baseball trial after four straight away dates](baseball_road.md) improved both probability scores slightly in 2023–25 and worsened them in 2014–19 and after swings in form. No fixed average of the six tested alternatives and v47 can lower all three of the examined half Brier scores by even 0.0000026 each. We kept v47.

[Tennis v47](tour_runs.md) gives more credit for wins over players who had played more matches since their last break. Across ATP and WTA in 2026, it gained eight correct picks with a restart and 26 with 2025 history. Half Brier and log loss fell on both tours. With a restart, ATP lost two picks and WTA gained ten. These historical seasons have been used in earlier studies.

The [AFL trial using shared opponents](afl_shared.md) compared earlier margins when both teams hosted, both visited or both played at neutral venues. Both probability losses rose in 2018–24. The trial lost two correct picks with restarts and broke even with continuous history. We kept v46.

[Tennis v46](tour_frequency.md) adjusts confidence using how often each player returned after a break in the previous 90 days. In the 2026 ATP and WTA replay, half Brier fell from 0.222392 to 0.222031 with a restart and from 0.216113 to 0.215826 with continuous history. Log loss fell on both tours and every favorite stayed the same. These seasons informed earlier trials.

The [tennis trial using how often players return after a break](tour_starts.md) lowered half Brier and log loss on both tours under both histories. It gained 34 correct picks with continuous history but lost 15 with a season restart. Only 43 matches changed favorites under both histories. We kept v45.

The [trial using scoring steps to estimate draws for Other](other_steps.md) improved both probability scores in hockey and with 2–19 and 20–99 earlier results. It raised both losses on the continuous eight-sport and 213-season comparisons. Even a smaller fixed weight on the trial would hurt the continuous eight-sport scores. We kept v45.

[Other v45](other_pace.md) uses earlier scoring totals and margins to refine automatic draw probabilities where ties are common. Across eight sports, half Brier, log loss and squared draw error fell slightly with season restarts and continuous history. Every favorite stayed the same. Soccer accounted for the gains. Errors rose in hockey with restarts and on the 213-season archive with 2–19 earlier results.

The [soccer trial adjusting for recent home wins](soccer_hosts.md) lowered both probability losses in the 20 transfer divisions combined and with 2–99 earlier results under both histories. Both losses rose in the two primary divisions combined. The trial increased home win chances in two seasons where v44 already overestimated them. We kept v44.

The [basketball trial using variation in recent margins](basketball_variance.md) gained two correct picks in the 2023–26 NBA with restarts and eight with continuous history. It lost four and six respectively in the transfer sample, where both probability losses rose. No fixed average of v44 and the five [tested alternatives](basketball_mixtures.csv) can lower half Brier in both the recent NBA with continuous history and the transfer games with restarts. We kept v44.

The [ice hockey trial using one-goal decisions](hockey_close.md) improved all three probability scores in both transfer periods. With continuous history in 1992–98 it predicted the total draws more closely but raised all three losses. Every favorite stayed the same. We kept v44.

The [handball trial estimating draws from final win odds](handball_balance.md) improved half Brier, log loss and squared draw error in each of three seasons with restarts. All three scores worsened each season with continuous history. We kept v44.

The [tennis trial ranking active players](tour_rank.md) reduced the effect of longer histories on the size of the adjustment. With a restart it lost three correct picks. With continuous history it gained nine but raised both probability losses. We kept v44.

The [tennis trial using other matches on earlier dates](tour_dates.md) improved both probability scores with a restart but lost six correct picks. With continuous history it gained 11 picks but raised both losses. The difference persisted after the first 60 days. We kept v44.

The [five-game baseball trial](baseball_streak.md) adjusted confidence using both recent wins and the average size of recent margins. It lowered both losses after swings but raised them across 2023–25 with both histories. Every pick stayed the same. Adding this forecast to the four earlier trials still leaves no fixed average that improves both required continuous-history half Brier scores. We kept v44.

The [baseball trial using the frequency of high-scoring games](baseball_high.md) gained 11 correct picks with season restarts and lost five with continuous history. After swings in form it raised both probability losses under both histories and lost 15 and six correct picks respectively. No fixed average of v44 and the four tested baseball trials can improve both recent and post-swing half Brier under continuous history. We kept v44.

The [soccer winner trial using scoring totals and goal differences](soccer_attack.md) lost 46 correct picks with restarts and 44 with continuous history. Both probability scores also worsened in the English and German divisions combined with continuous history. We kept v44.

[Soccer v44](soccer_spread.md) adjusts the draw estimate using the size of past winning and losing margins. Across 22 divisions it lowered half Brier, log loss and squared draw error with restarts and continuous history. Every favorite stayed the same. Half Brier improved in 13 of 20 transfer divisions under each history.

The [soccer trial using a new draw curve](soccer_curve.md) improved all nine restart comparisons but raised all nine losses with continuous history. We kept the previous curve.

The [NFL trial using recent game totals by venue](nfl_venue.md) raised both probability losses with all three regular-season histories. The playoff gains depended on 2021. Every favorite stayed the same.

The [Australian football trial comparing the visitor’s home and away scores](afl_scoring.md) lowered both losses but cost three correct picks with restarts and two with continuous history. Omitting 2019 from scoring reversed both probability gains. We kept v43.

The [ice hockey trial using goals in the previous three weeks](hockey_totals.md) improved both probability scores in 1992–98 but raised log loss in the transfer seasons. Across the two samples it lost 30 correct picks with season restarts and seven with continuous history. We kept v43.

The [handball trial comparing results with pregame forecasts](handball_expectations.md) raised half Brier under both histories. No fixed probability average of v43, the eight handball trials that preserve draws and Quick and Adaptive with v43’s draw chance can lower half Brier under both histories on these games. We kept v43.

The [basketball rematch trial](basketball_rematches.md) lowered both losses in the transfer leagues and wider archive. Both rose in the 2023–26 NBA. Across recent NBA and transfer games combined it lost 39 correct picks with season restarts and 20 with continuous history. We kept v43.

[Tennis v43](tour_balance.md) adjusts confidence using both players’ win and loss records over the previous year. In the pooled 2026 ATP and WTA replay, half Brier fell from 0.222410 to 0.222392 with season restarts and from 0.216148 to 0.216113 with continuous history. Log loss also fell and every favorite stayed the same. Both losses rose on WTA with a restart. The weekly intervals include zero.

The [NFL trial using points scored and allowed](nfl_points.md) lowered both probability losses in two-season blocks and with continuous history. With season restarts the losses before 100 results outweighed later gains. Smaller positive weights also fail the restart half Brier requirement. We kept v42.

The [baseball trial using run totals at all venues and away](baseball_runs.md) gained 37 correct picks with season restarts and 32 with continuous history across two evaluation periods. Both probability losses rose in 2023–25 and after swings in form across the two periods. We kept v42.

[Ice hockey v42](hockey_pace.md) uses earlier goal totals to adjust automatic draw probabilities after the first tie. Half Brier, log loss and squared draw error fell in the 1992–98 NHL and pooled transfer seasons under both histories. Every favorite stayed the same. The main sample still overpredicted draws with season restarts.

The [handball trial using goal totals in earlier wins](handball_goals.md) gained five correct picks with continuous history and lost five with restarts. Both probability losses rose under both histories, so we kept v41.

[Soccer v41](soccer_roles.md) adjusts win odds while a team has played only at home or only away this season. Across 22 divisions it improved both probability scores and gained four correct picks with restarts and five with continuous history. The biggest gains came with 2–19 earlier results. The uncertainty intervals include zero.

The [soccer trial using each team’s previous venue](soccer_venue.md) improved both probability scores with 2–19 earlier results. Across all 22 divisions it gained 12 correct picks with restarts and seven with continuous history. Both losses rose in the 20 transfer divisions with continuous history, so that rule was rejected.

[Soccer v40](soccer_pace.md) compares goals in each team’s earlier matches with the league average. Across 22 divisions, it improved draw probabilities and both overall probability scores with season restarts and with continuous history. Every favorite stayed the same. Errors rose with 2–19 earlier results and fell with 20–99.

The [soccer trial using earlier goal totals](soccer_totals.md) lowered half Brier in all 20 transfer divisions with season restarts and 15 with continuous history. It failed the continuous comparison in England and Germany combined.

The [tennis trial using recent upsets](tour_upsets.md) lowered both probability losses in each 2025 development comparison but raised both on ATP and WTA in 2026. Most of the increase came from raising confidence in favorites.

The [tennis trial using weekend matches after a break](tour_weekends.md) improved both probability scores on each tour with a season restart. With continuous history, higher losses on ATP outweighed the gains on WTA. Every favorite stayed the same.

The [baseball trial shifting weight from Quick toward season ratings](baseball_quick.md) raised both probability losses in 2014–19 and 2023–25 under both histories. Losses rose most after swings in form. No picks changed.

The [trial for leagues with frequent draws](draw_frequency.md) improved both probability scores with season restarts and across the 213-season archive. Both scores worsened slightly with continuous history across eight sports. Every pick stayed the same.

The [NFL trial using days between games](nfl_breaks.md) raised half Brier in all three 2015–25 regular-season comparisons and left every pick unchanged. Both losses fell in a separate playoff check, where 39 of 42 changed forecasts came from the divisional round.

The [college football trial using both teams’ scoring margins](college_margins.md) raised half Brier and lost four correct picks in each 2024–26 replay. Log loss fell slightly with season restarts and rose with continuous history.

The [Australian football trial using recent favorites](afl_favorites.md) raised both probability losses in 2018–24. It lost four correct picks with restarts and three with continuous history. A smaller positive weight would still raise log loss with restarts.

[Tennis v39](tour_activity.md) uses both players’ results over the previous four days. In the pooled 2026 ATP and WTA replay, half Brier fell from 0.222504 to 0.222410 with restarts and from 0.216292 to 0.216148 with continuous history. Log loss also fell and every favorite stayed the same. Lower confidence when neither player had played recently outweighed higher error when both had played. The weekly intervals include zero.

[Tennis v38](tour_breaks.md) adjusts confidence using matches where a player returned from a break against a recently active opponent. Across the 2026 ATP and WTA tours, half Brier fell from 0.223135 to 0.222504 with restarts and from 0.216424 to 0.216292 with continuous history. Log loss also fell and every favorite stayed the same. With a three-day reporting delay, both scores worsened slightly under continuous history.

The [soccer trial refitting opponent ratings](soccer_ratings.md) lowered both probability losses across the 20 transfer divisions but raised them in England and Germany combined. Across all 22 divisions it lost ten correct picks with season restarts and gained five with continuous history. Keep v37.

The [handball trial using recent away fixtures](handball_away.md) raised half Brier and log loss under both histories in 2013–15. It lost three correct picks with restarts and gained two with continuous history. Quick and Blend disagreed on only nine games with continuous history in this period and each got three right. Keep v37.

[Ice hockey v37](hockey_losses.md) accounts for heavy defeats this season. Both probability losses fell in the 1992–98 NHL and the pooled transfer seasons with both histories. Across those games, Blend gained one correct pick with season restarts and nine with continuous history. In 2010–15 it lost three picks with each history, and both losses rose in the 1917–49 stress test.

The [baseball comparison of wins and run margins](baseball_weights.md) found that doubling the influence of wins in the v36 adjustment raised both losses in both MLB periods with either history. A smaller increase would still raise log loss after swings in form. Keep v36.

[Baseball v36](baseball_schedule.md) adjusts season records for opponent strength. Both half Brier and log loss fell slightly in 2014–19 and 2023–25 with either history. Every favorite stayed the same. In games after large swings in form, both losses rose in 2014–19 and fell in 2023–25.

The [basketball season opener trial](basketball_openers.md) adjusted predictions for teams that had played only at home or only away. Both probability losses rose in every recent NBA season under each history. Across the NBA and WNBA evaluation games it gained one correct pick with restarts and lost eight with continuous history. Keep v35.

[Basketball v35](basketball_agreement.md) adjusts home advantage using both teams’ recent margins. It skips the boost when Quick and Adaptive already favor the side it would help. Half Brier and log loss fell in all six required comparisons. Across the NBA and WNBA evaluation games, Blend gained 27 correct picks with season restarts and two with continuous history. In the 2023–26 NBA it lost three picks under each history.

[Basketball v34](basketball_standings.md) uses each team’s win rate after 30 games this season. Half Brier and log loss fell in the recent NBA, the older NBA and the WNBA with either history. Across the evaluation games, Blend gained one correct pick with season restarts and four with continuous history. The gains came from the older NBA games. In the 2023–26 NBA it lost six and nine correct picks respectively.

The [review of v34’s NBA picks](standings_picks.md) found that every new favorite had less than a 53.5% chance. The [trial using both teams’ recent margins to adjust home advantage](basketball_venue.md) lowered both probability losses in all six comparisons. It gained 38 correct picks across the evaluation games with restarts and lost seven with continuous history. The difference came from games where the trial changed the favorite under only one history. The later [v35 trial](basketball_agreement.md) checks for agreement between the component forecasts.

[American football v33](nfl_experience.md) adjusts confidence using this season’s scoring margins and Quick. In the 2015–25 NFL replay, both probability losses fell overall with restarts, two-season blocks and continuous history. Both losses rose in restarted games with fewer than 100 earlier league results. Every favorite stayed the same.

[College football v32](college_home.md) reduces home advantage when either team has played only at home so far this season. Half Brier and log loss fell across the 2024–26 replay with either history, although both rose in 2025. Blend gained four correct picks in 2,840 games with continuous history and lost three in 2,823 games with season restarts. The 2026 season is partial.

[Refitting handball opponent ratings](handball_schedule.md) lowered both probability losses with season restarts but lost five correct picks. With continuous history it gained two picks and raised both losses. Keep v33.

The [handball trial giving more weight to the starting draw rate](handball_draws.md) reduced half Brier in each of three evaluation seasons with restarts and raised it in all three with continuous history. Every favorite stayed the same. Keep the existing handball forecast.

The [tennis trial using pre-match odds from recent wins](tour_wins.md) preserved all favorites and improved both probability scores with season restarts. With continuous history it raised log loss. Keep v33.

[Tennis v31](tour_losses.md) adjusts the odds when a player returns within four days of a loss without a win or draw in the past week. Across the 2026 ATP and WTA matches, Blend gained three correct picks in 5,510 matches with season restarts and two in 5,515 with continuous history. Both probability losses fell in each pooled comparison. With continuous history both rose slightly on the ATP tour.

[Basketball v30](basketball_gaps.md) gives a small advantage to the team with the lower total gap between earlier win probabilities this season. Across the NBA and WNBA evaluation games, it gained 34 correct picks in 21,377 games with season restarts and 30 in 21,471 with continuous history. Both probability losses fell under each history in the recent NBA, the transfer sample and the wider basketball archive. With continuous history, both losses rose in the oldest NBA and ABA games.

The [basketball trial using the visitor’s previous venue](basketball_yesterday.md) raised both probability losses in recent NBA and transfer games under both histories. It gained 12 correct picks with restarts and lost 25 with continuous history. When both teams played the day before, the existing forecast already matched the host win rate within 0.13 percentage points under either history. Keep v32.

[Australian football v29](afl_month.md) accounts for the past month of fixtures with automatic draws. In the 2018–24 AFL replay, it gained seven correct picks over 1,345 games with season restarts and four over 1,359 games with continuous history. Half Brier and log loss fell in both comparisons. Most of the pick gain came from 2023.

The [tennis trial using opponents’ activity in the preceding week](tour_week.md) improved both probability scores with season restarts but worsened both with continuous history. In the same 3,649 matches, the players receiving a boost won 62.4% of the time. With continuous history v30 already gave them 62.9%. The trial raised that to 63.6% and kept every pick unchanged. Keep v30.

[Tennis v28](tour_field.md) adjusts confidence based on how often players faced opponents making a first recorded appearance. Across the 2026 ATP and WTA replay, half Brier fell from 0.223350 to 0.223271 with restarts and from 0.216628 to 0.216602 with continuous history. Log loss also fell in both comparisons. The gains were small and uncertain. Every favorite stayed the same.

The [hockey trial discounting recent surprises](hockey_form.md) lowered both probability losses in 1992–98. On transfer seasons with restarts it raised both losses and lost 17 correct picks. The hockey forecast stays unchanged.

[Ice hockey v27](hockey_odds.md) uses the final winner odds to refine automatic draw probabilities after the first tie. In 6,982 NHL games with season restarts, half Brier fell from 0.289760 to 0.289692. The continuous gain was smaller and uncertain. Every favorite stayed the same. In the 2010–15 seasons without ties, no forecasts changed.

[Australian football v26](afl_draw_odds.md) uses the final winner odds to refine automatic draw probabilities. In 1,345 AFL games with season restarts, log loss fell from 0.657018 to 0.654031. The continuous half Brier gain was very small and Adaptive still led in that sample. Every favorite stayed the same.

The [baseball trial using large margins five games earlier](baseball_cycle.md) improved both probability scores in 2014–19 and worsened both in 2023–25. It cost four correct picks after swings with season restarts and six with continuous history. Keep v33.

Adjusting [baseball confidence by season stage](baseball_stage.md) improved both probability scores in 2014–19 and with season restarts in 2023–25. In 2023–25 with continuous history both losses rose. Every favorite stayed the same. Keep the existing baseball forecast.

[Baseball v25](baseball_records.md) uses wins and losses alongside run margins, giving the previous season one-third weight. Half Brier and log loss fell in both MLB periods with either history. Every favorite stayed the same. After a large swing in form, both losses fell in 2023–25 but rose in 2014–19.

A [two-day baseball schedule adjustment](baseball_load.md) raised both probability losses after swings in form in both MLB evaluation periods under each history. Across 7,107 swing games, the trial gained three correct picks with restarts and lost seven with continuous history. It remains out of Blend.

[Ice hockey v24](hockey_split.md) reduces the estimated chance of a draw after more than 60 results without one under **Automatic**. In the 2010–15 NHL replay, log loss fell from 0.693659 to 0.686255 with restarts and from 0.677733 to 0.677355 with continuous history. Half Brier fell slightly and every favorite stayed the same. The adjustment left the 1992–98 benchmark unchanged.

The [soccer trial for teams absent the previous season](soccer_entry.md) raised win probabilities for their second through fifth games. Both losses rose in the main and transfer samples. The trial cost six correct picks across 22 divisions. Keep the existing forecast.

The [soccer draw trial using the final probability gap](soccer_gap.md) improved all three scores with 2–99 earlier results but raised log loss across the English and German evaluation matches under both histories. It preserved every favorite. Keep v33.

[Soccer v23](soccer_history.md) adjusts the chance of each team winning as team and league records grow. Across 22 divisions, both probability losses fell. Blend gained 12 correct picks in 40,963 games with season restarts and 21 in 41,529 games with continuous history. The English and German top divisions together lost two picks with restarts. These historical samples overlap.

The [AFL trial with a gradual penalty after a break](afl_breaks.md) gained one correct pick with each history but raised both log losses. The 74 games covered by the earlier break rule had lower probability error. The other 202 affected games had higher error. Keep the current AFL forecast.

[Soccer v22](draw_odds.md) uses the final win probabilities to refine the chance of a draw. Across 22 divisions, all three probability losses fell in both pooled histories and every top pick stayed the same. Error rose in Germany’s top division and for fixtures with 2–19 earlier league results after a restart.

The [tennis trial for first appearances](tour_debuts.md) reduced pooled Blend error in both histories. Debut also uses Blend and both its probability losses rose with continuous history. Blend still uses the v21 calculation for current debuts.

[Tennis v21](tour_records.md) uses the relative number of prior appearances when the shorter record is one to four matches. Both combined probability losses fell with either history. With continuous history, both losses rose slightly on the WTA and the pooled weekly intervals included zero. All favorites stayed the same.

[Tennis v20](opponent_gaps.md) accounts for how recently previous opponents had played. Both probability losses fell on both tours with either history, including when reports arrived three days later. Every top pick was unchanged. The [NFL trial using recent margins](nfl_form.md) raised both losses in all three evaluation histories. That trial left the NFL setting at v9.

The [AFL trial comparing margins and narrow wins](afl_margins.md) lowered both losses with restarts but raised both with continuous history. No favorites changed. In the original comparison with Adaptive, 88% of Blend’s continuous half Brier deficit came from matches with fewer than 20 earlier results that season.

[Revisiting past AFL opponents](afl.md) gained six correct picks with restarts and two with continuous history, but raised both continuous probability losses. The [soccer trial based on team appearances](soccer_mix.md) lowered both losses in all four full samples and gained 18 correct picks across 20 additional divisions with continuous history. Restart log loss rose slightly with 2–99 earlier results. Keep v19.

The [eight-sport breakdown of half Brier](error_parts.md) shows where Blend v19 trailed a control with continuous history. In American football, soccer and Australian football, the gap between home and away win probabilities outweighed small gains on draws. The [Australian football draw trial](rare_draws.md) and the [handball confidence trial](handball_confidence.md) both raised continuous half Brier. Keep v19.

The [basketball trial using the host’s previous week](home_week.md) lowered both probability losses in all six comparisons. Across the recent NBA and transfer games, it gained 18 correct picks with restarts and four with continuous history. It lost four with continuous history in the wider basketball archive, so the model stays unchanged.

Among [basketball games where v19 changed the favorite](switches.md), it made 31 fewer correct picks with season restarts and 14 more with continuous history. The probability gains came from games where the favorite stayed the same. Giving the [margin rating more influence on strong favorites](favorites.md) raised both losses in the recent NBA sample. Keep v19.

[Basketball v19](surprises.md) tracks how far teams beat or miss expectations during the season. Both probability losses fell in all four required comparisons. In the NBA seasons ending in 2023–26, Blend made six fewer correct picks with restarts and seven fewer with continuous history. Across the older NBA and WNBA games, it lost eight picks with restarts and gained 19 with continuous history.

[After a swing in form](swing.md), 27 of v18’s net 30 lost picks against Quick came from games where its top two outcomes were less than two percentage points apart. Giving Quick more weight in [close baseball games](close.md) gained 30 correct picks with continuous history but lost 28 with restarts. Baseball forecasts stay unchanged.

[College football v18](college_mix.md) adjusts confidence and the weight given to Quick as history accumulates. Both probability losses improved in each evaluation season under both histories. With restarts, picks were unchanged. With continuous history, v18 made four fewer correct picks than v17 and seven more than Quick.

[College football v17](coverage.md) revisits earlier home opponents as their season records grow. Both probability losses fell with either history. Restarts gained three correct picks. Continuous picks broke even and both losses rose in partial 2026.

Counting [ice hockey games in the previous nine days](density.md) improved both probability scores in 1992–98. On the pooled transfer sample log loss rose and correct picks fell with either history. Keep the existing hockey forecast.

The [baseball rematch trial](rematches.md) reduced both losses in 2023–25 without changing favorites. In 2014–19 with continuous history both losses rose slightly, so baseball forecasts stay unchanged.

A [tennis trial using opponents’ first appearances](field.md) lowered both probability losses across the two tours under both histories. It cost 12 correct picks with season restarts and four with continuous history. That version stayed in research. The [tennis trial using opponents’ activity in the preceding week](tour_week.md) improved both probability scores with season restarts but worsened both with continuous history. In the same 3,649 matches, the players receiving a boost won 62.4% of the time. With continuous history v30 already gave them 62.9%. The trial raised that to 63.6% and kept every pick unchanged. Keep v30.

[Tennis v28](tour_field.md) reduces the adjustment near even odds to keep every favorite.

[Basketball v16](workload.md) gives a small advantage to the team with fewer close games in the previous week. In the NBA seasons ending in 2023–26, half Brier and log loss fell every season under both histories. With continuous history it gained seven correct picks in 4,920 games. With restarts it broke even in 4,912 games. The pooled older NBA and WNBA sample also improved on both probability scores.

[Soccer v15](draw_edge.md) accounts for home advantage when estimating draws after the first tie. With season restarts and 2–99 earlier results, half Brier fell from 0.316011 to 0.315898 over 11,328 games. No top picks changed. The smallest continuous group, with 2–19 earlier results, had higher error.

[Soccer v14](balance.md) adjusts draw probabilities based on how closely matched the teams are. Both probability losses and draw error fell in all four pooled comparisons. Top picks were unchanged in the two main leagues. In the other 20 divisions the change gained three correct picks with continuous history and broke even with restarts.

For the earlier v13 settings, [compare Soccer and Other](settings.md). Across 22 divisions with season restarts, Soccer lowered all three probability losses in every division and gained 74 correct picks overall. With continuous history the gains were smaller.

The [trial using final winner odds to estimate draws for Other](other_odds.md) improved all three probability scores with restarts but worsened them with continuous history across eight sports. It passed every simulation check and raised half Brier on the continuous 213-season archive. Keep v13 for Other.

The [draw estimates across scoring systems](pooling.md) improved both eight-sport comparisons and every required simulation comparison. On the continuous 213-season archive they gained two correct picks but raised both probability losses. Keep v13 for Other.

The [handball comparison of home and away margins](handball_margins.md) lost three correct picks with restarts and one with continuous history. Both probability losses rose in both histories. No fixed weighted average of the four handball trials and v29 improved continuous log loss.

The [handball record trial](handball.md) improved all three development seasons. It raised both losses on the next three seasons combined and cost one correct pick with restarts and two with continuous history. Keep the existing forecast.

A [tennis trial after long gaps](returns.md) lowered win probabilities for players with no recorded match in the previous 60 days. Both losses rose in 2026 and the trial cost five correct picks with restarts and six with continuous history. The long-gap penalty stayed out of Blend.

Giving hosts more credit against [college football visitors with few recorded games](visitors.md) lowered both losses in every evaluation season with restarts. With continuous history, only 33 games qualified and half Brier rose slightly. Keep the college setting introduced in v6.

A [follow-up on short histories](short.md) tested the winner confidence adjustment before the first 100 results. Both losses fell on 384 new simulated leagues but rose on 220 additional historical seasons. Keep v13 for Other.

The [winner confidence trial](decisive.md) improved probability scores across the 213-season archive but raised half Brier in both eight-sport histories. Log loss rose immediately after simulated strength changes in two of seven samples. Top picks stayed the same. Keep v13.

The [margin gap trial](gap.md) kept v13 in place. Margin ratings and a stronger response to surprises improved both eight-sport comparisons but raised half Brier on the broader continuous archive and in new simulations. Most games with repeated surprises fell outside the five-game window after a known change.

The [v13 comparison](width.md) checks automatic draws for **Other** after the first tie. Using the smallest winning margin to estimate the chance of a draw and reducing it after repeated surprises lowered half Brier, log loss and draw error in both historical comparisons. Correct-pick totals stayed flat on this eight-sport benchmark. On the broader 213-season archive the continuous comparison gained five correct picks and both losses rose slightly. The change also helped immediately after simulated strength changes, though the model still predicted too many draws there.

The [v12 comparison](spacing.md) checks automatic draws for **Other**. Using the smallest winning margin relative to typical margins improved both probability scores and draw error with unchanged top picks. Most of the gain came before 100 earlier results. The change worsened scores immediately after strength changes on seeds 7200–7583.

Two trials left the forecasts unchanged. [Ten-game basketball records](form.md) improved older NBA and WNBA predictions but hurt the NBA in 2023–26. [College football venue history](venues.md) helped with season restarts and hurt continuous forecasts.

The [agreement test](stability.md) recovered 32 correct picks in new stable simulations when Quick and Adaptive had more influence on games where they agreed. Both probability losses increased in both historical comparisons, and continuous history lost ten correct picks. Keep the v11 weight.

The [v11 eight-sport comparison](shifts.md) tests a change in winner probabilities for **Other**. Giving Adaptive more influence where earlier forecasts had separated the teams well lowered both probability losses and added correct picks in both historical comparisons. Stable simulated leagues lost correct picks. Increasing the adjustment further after a run of surprises failed the comparison.

The [draw comparison](unknown.md) tests **Other** with automatic draws. Learning whether ties are rare or common reduced both probability losses and draw error, with unchanged overall pick accuracy. The gain came mainly in short histories. The first actual draw was harder to predict. Named sports and explicit draw modes stayed the same.

The [American football comparison](openings.md) checks how much to trust early scores. Giving opponent-adjusted scoring margins extra weight lowered both probability losses in the NFL with season restarts and two-season blocks. It cost three correct picks with restarts and one with two-season blocks. The 2015–25 continuous predictions stayed identical. Baseball and hockey changes failed the probability checks.

The [NFL season margin comparison](nfl_history.md) gave Quick more weight as league history grew. Both losses fell in two-season blocks and continuous history but rose with restarts. Even a smaller fixed share of the trial forecasts would have raised both restart losses. The later [v33 adjustment](nfl_experience.md) uses the teams’ own records to set the weight on Quick.

The [tennis confidence comparison](confidence.md) examined both tours. Accounting for the shorter of the two players’ records reduced both losses across the two tours combined, with unchanged picks. WTA scores slipped slightly in continuous history. This change leaves the seven sports in the 433-season archive unchanged.

The [basketball comparison](records.md) checks recent basketball wins and losses. The adjustment lowered both probability losses in the NBA and WNBA, with mixed changes in correct picks. The baseball rest trial failed on the recent seasons.

Two further tests kept v7 unchanged. A [soccer goal difference adjustment](carry.md) gained correct picks but raised log loss in the main sample. [Two hockey draw adjustments](hockey.md) missed the criteria with continuous history.

The [tennis comparison](opponents.md) checks a year of tennis opponents. It reduced both probability losses on the ATP and WTA tours. Continuous top picks fell by four games overall. The [handball and Australian football trials](strength.md) did not pass both histories.

The [football study](football.md) checks a separate college setting and records a rejected NFL change. The [soccer comparison](draws.md) checks draw probabilities across 22 divisions. The [eight-sport evaluation](schedule.md) covers the hockey, baseball and tennis changes following the [margin and appearance adjustments](sports.md). The original study below compares the earlier Blend with Quick and Adaptive.

## What the replay found

Blend helped most in short histories. The table shows half Brier error, where lower is better. The last column is the paired 95% interval for Blend minus Quick. These are overlapping views of the same 213 league-seasons.

| Earlier league results | Games scored | Quick | Adaptive | Blend | Change vs Quick |
|---|---:|---:|---:|---:|---:|
| 2–19, restart each season | 3,562 | 0.277550 | 0.273848 | 0.271120 | −0.010396 to −0.003386 |
| 20–99, restart each season | 16,822 | 0.267364 | 0.266478 | 0.265268 | −0.002606 to −0.001637 |
| 20+, two-season blocks | 150,712 | 0.248610 | 0.249829 | 0.248412 | −0.000411 to −0.000067 |
| 20+, continuous | 153,053 | 0.247202 | 0.248893 | 0.247073 | −0.000295 to +0.000041 |

The share of correct top picks rose from 51.99% for Quick to 52.89% for Blend in the first window and from 58.76% to 58.82% with continuous history. Blend gave a positive draw probability to all 45 first draws in the two opening windows. Without MLB, continuous half Brier was 0.248730 for Quick and 0.248740 for Blend. There is little evidence for switching the default on long histories.

For a debut against an established opponent, Blend narrowly trailed Quick in continuous history (144 games) and led both controls in two-season blocks (114 games). With one to four appearances it beat Quick in both comparisons. Disabling the extra entrant correction or the extra reaction to surprising margins slightly improved continuous half Brier. Neither addition has an established independent benefit in real leagues.

In 192 fresh simulations, Blend scored 0.270786 in the first five appearances after a known strength change (1,726 matches). Quick scored 0.273931 and Adaptive 0.268916. The extra reaction helped relative to disabling it (0.271009), but Adaptive remained the best of the three here. Save forecasts before play to check how the models perform on a new competition.

## How earlier results enter the forecast

1. **Two controls.** The original Adaptive model learns in complete dates. Quick uses its regular schedule from the first date with at least 20 prior results, including a win. Before then, a separate Quick fit supplies early estimates from at least two results including a win. The filter for a requested date is a copy. Asking about a later fixture cannot move an earlier forecast forward in time.
2. **Model weights.** For games with a winner, write the conditional home probabilities as `q` for Quick and `a` for Adaptive. Estimate the weight in `q + w(a − q)` by least squares against earlier outcomes, constrained to [0, 1]. The estimate shrinks toward a starting weight based on the sport and amount of history. It discounts evidence by half every 2,000 decisive games. There is a separate allowance for a team with one to four games against an established opponent.
3. **Sport and league calibration.** The sport supplies a starting home advantage, confidence slope and draw rate. The initial effect of the venue fades with experience. A regularized logistic update estimates the remaining home and confidence corrections in the competition. Neutral contests have no venue effect.
4. **Entrants and changing strength.** A cohort adjustment uses the first five appearances against opponents with at least five prior games. It estimates the residual difference after both models have made their forecasts. It starts at zero, uses separate groups for promotion and other late entry, and fades as the newcomer plays. A further adjustment uses repeated unexpected margins, scaled by past margins and capped. A single result from a standing start cannot trigger it. The signal fades over long breaks, resets between seasons and learns how predictive it has been.
5. **Draw correction.** The sport prior contributes the weight of 32 matches to the historical draw rate. For [Other with automatic draws](unknown.md), three possible starting rates each carry the weight of 80 matches. The model learns their relative weights from earlier draw counts and [winning margins](spacing.md). Draw probability is higher for even matchups. As actual draws accumulate, the forecast gives more weight to Quick and Adaptive's own draw estimates. The two sources have equal weight at 32 observed draws. For Other with automatic draws, [the draw estimate](width.md) uses the spread of margins and repeated surprises once the league has recorded a draw. When ties are frequent and scoring steps are large, [earlier team totals and margins](other_pace.md) adjust it further. In [soccer](draws.md), a second estimate gives the sport more weight early on, once draws appear. A [further adjustment](balance.md) gives uneven matchups a steeper fall in draw probability. At non-neutral venues the starting estimate [accounts for home advantage](draw_edge.md) after the first tie. When both teams have played before and the draw chance is below one third, the [final win probabilities](draw_odds.md) can move that estimate by up to 2.5 percentage points. After the final soccer win adjustments, [earlier squared margins](soccer_spread.md) refine the draw probability for returning teams at non-neutral venues. In [ice hockey with automatic draws](hockey_split.md), a long history without ties reduces the probability of a draw for returning teams. The two teams share the reduction equally. After a tie, the [winner odds after accounting for rest](hockey_odds.md) inform the draw estimate, with less influence as the league record grows. An explicit no-draw rule overrides this mechanism. Under every draw rule, [heavy defeats this season](hockey_losses.md) adjust win odds. In automatic mode after a tie, [goal totals](hockey_pace.md) and the final win odds refine the draw estimate for returning teams.
6. **Soccer winner adjustment.** After estimating the draw chance, [adjust the conditional win odds](soccer_history.md) for two returning teams. The shorter team record controls how much to use margins early in a league history. The relative weight on Quick and Adaptive together reaches half the target after 400 league results. Move 15% toward the target with a cap of ±0.25 in log odds. Then use [relative scoring](soccer_pace.md) and the final win odds to adjust draw probability by at most 2.5 percentage points, preserving conditional win odds. Finally, [adjust win odds for teams that have played only at home or only away](soccer_roles.md), giving less weight to teams with more experience in the margin ratings.
7. **Winner adjustment for Other.** When both sides have played before, move the decisive log odds [20% toward a combination of Quick and Adaptive](shifts.md). Earlier calibration results determine their relative weights. Limit the adjustment to ±0.25 in log odds. The draw estimate and subsequent learning stay unchanged. With automatic draws and a non-neutral fixture, [v49](other_schedule.md) also estimates strength from earlier opponents and repeated surprises. Its weight drops as the league history grows and on shorter breaks.

All fixtures on a date see the same historical evidence. The ratings update only after that date's forecasts have been made. No feature indicates a future strength change. Starting settings are engineering choices informed by prior studies. They are not calibrated independently for every competition.

## Basketball on consecutive days

Basketball Blend uses [recent wins and losses](records.md) and a [season record adjustment](basketball_standings.md). The latter gives more weight to a team’s current win rate as it goes from 30 to 70 games. Both stay in the forecast when comparing schedules. The [weekly adjustment](workload.md) favors the side with fewer close games in the previous seven days. The separate **Back-to-back** comparison keeps that weekly adjustment in both forecasts. If one side played yesterday and the other last played 2–9 days ago, add 0.25 to the rested side’s log odds. Both results must be in the current season. This moves an even two-way game to about 56.2% for the rested team. Draw probability, training updates and the two component forecasts stay fixed. The historical comparison here predates the additional margin rating and the weekly adjustment. The published 0.2.0 comparisons above use the earlier model.

I used the NBA seasons ending in 2022–24 for development. The estimated log-odds effects in those seasons ranged from 0.30 to 0.40. I reduced the coefficient to 0.25 before testing on the seasons ending in 2025 and 2026. A separate replay started from scratch in 2016–17 and used the same rule. Each forecast uses only earlier dates. Both versions update after every complete date.

| NBA regular seasons, ending year | Games | Half Brier before → after | Log loss before → after | Correct picks before → after |
|---|---:|---:|---:|---:|
| 2025 | 1,230 | 0.208961 → 0.207306 | 0.604293 → 0.600438 | 66.67% → 66.67% |
| 2026 | 1,230 | 0.202941 → 0.203131 | 0.592484 → 0.592494 | 68.86% → 68.46% |
| 2025–26 combined | 2,460 | 0.205951 → 0.205218 | 0.598388 → 0.596466 | 67.76% → 67.56% |
| 2017–21, separate replay | 5,826 | 0.218917 → 0.218280 | 0.627493 → 0.625923 | 64.35% → 64.61% |

In the two recent seasons, 609 games changed. Their mean half Brier fell from 0.210205 to 0.207245. Across all 2,460 games the paired 95% interval for the change was −0.001724 to +0.000262. The five older seasons had 1,544 affected games and an all-game interval of −0.001289 to −0.000011. These intervals resample whole dates 10,000 times. They describe variation within these archives. The recent interval includes zero, and the latest season got slightly worse. Earlier studies used some of the same results. Performance on future games and in other basketball leagues is unknown.

Run the [paired replay](rest.py) with the local NBA archive described below and the [earlier schedule and team log files](../arena/early.sha256). The earlier comparison is optional. The command reads only local files and prints aggregate scores.

```sh
python -m research.league_blend.rest --nba .data/nba --earlier .data/arena/earlier
```

## Comparison protocol

We used 153,418 results in 213 league-seasons from 13 competitions in seven sports. Some seasons and game types are incomplete. We preserved the date of both games in a baseball doubleheader and used completion dates for suspended games. We used promotion for soccer and handball, and automatic draws for all sports. Multiple views of the same games must not be added together.

- Continuous histories restart across season gaps and between the two NBA sources. Two-season blocks use consecutive, disjoint pairs with a final single season where necessary. Both start scoring at 20 prior results including a win.
- The two opening checks restart each season. They score dates with 2–19 and 20–99 prior league results including a win. Eligibility is decided before the whole date, so a group can finish partway through a round.
- Debut means the first appearance in that history. An opponent with five earlier appearances counts as established. The first five games of a returning team are a rough proxy for season changes. Only the synthetic experiment identifies a known change in strength.
- The primary score is half the sum of squared probability errors for home, draw and away. Lower is better. Log loss floors the realized probability at one in a billion for scoring. Top pick accuracy divides credit evenly among tied favorites. All three measures weight games equally. The 95% intervals resample complete leagues or simulation seeds together, 20,000 times. They describe variation across these histories.
- Every variant sees the same fixtures. In the results, `no_calibration` omits the sport slope, initial venue adjustment and league recalibration. `no_entrants` omits only the additional entrant adjustment. `no_changes` omits the extra response to recent surprises. `quick_only` uses only Quick's probabilities at the combination step. `equal_weight` fixes the mixture at half. `no_draw_prior` uses the two components' original draw estimates. Other corrections keep learning for each variant.
- The league histories informed development, including choices made after an initial comparison. The separate simulation seeds are new examples of the same generator. Prospective performance remains unverified. The protected NBA season and E1 material were excluded.

## Reproduce the comparison

Use a project checkout, locked development dependencies and the compiled filters. Follow the [source registry and license notices](../owned/plan.md) for the local league files. The five additional NBA seasons use the project-pinned [basketball data archive](https://basketball-data.billmill.org/) ending in 2022 through 2026. Put those files together in a local folder. The comparison accepts those original hashes and the project's reviewed reissues. Use the NFL schedule pinned as `nfl.csv` in [trials.sha256](../trials.sha256) for this run. Omitting `--nfl` requires the original schedule in the owned registry.

From the checkout root, set `NBA` and `NFL` to the local folder and file. This procedure reads only local data.

```sh
export PYTHONPATH=.
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
uv sync --locked
uv run --locked python -m statseye._fast
for mode in opening continuous pairs simulation fresh
do
    uv run --locked python -m research.league_blend.replay "$mode" \
        --out .data/blend --nba "$NBA" --nfl "$NFL" --workers 2
done
uv run --locked python -m research.league_blend.report .data/blend .data/blend/results
```

Keep the per-game arrays local. The final command checks matching normalized input hashes and counts, then writes CSV summaries, group and season breakdowns, confidence bands, input hashes and paired intervals. The simulations use [the earlier generator](../adaptive/simulation.py) with no labels supplied to the model.
