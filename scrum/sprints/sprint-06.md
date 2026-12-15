# Sprint 6: Learning to rank, combining, and lists that stay fast

**Dates:** 2027-02-19 to 2027-03-04 (two weeks); it can start earlier, as sprint 5 is finished
**Goal:** algorithms learn the order of a list and can be combined, and the team knows whether lists stay under 300 ms
when many learners ask at once.

| Order | ID | Item | Points | Depends on |
| --- | --- | --- | --- | --- |
| 1 | FEAT-059 | MAE and RMSE: how close predicted ratings are | 2 | FEAT-025 |
| 2 | FEAT-050 | Load test: target size, p95 under 300 ms (from sprint 9) | 3 | FEAT-023 |
| 3 | FEAT-033 | BPR-MF with four negative samplers; WARP | 8 | FEAT-032 |
| 4 | FEAT-034 | ListNet (from sprint 7) | 3 | FEAT-032 |
| 5 | FEAT-035 | LambdaRank and LambdaMART (from sprint 7) | 5 | FEAT-034 |
| 6 | FEAT-036 | Weighted, adaptive, switching, fallback chain, RRF, cascade (from sprint 7) | 8 | FEAT-050 |
| 7 | FEAT-060 | Faster lists with many learners at once (found by FEAT-050, done right after it) | 5 | FEAT-050 |

**Change during the sprint:** FEAT-060 was added, and learned stacking (FEAT-037, 5 points) moved to sprint 7.

**Total:** 34 points, against velocities of 31, 36, 33, 38 and 33. Sprint 6 had only 10 points left, as FEAT-031 and
FEAT-032 were done in sprint 5, so the items of sprint 7 move up. If time is short, FEAT-035 goes back to
sprint 7. Sprint 7 then starts the lab (the items of sprint 8).

FEAT-050 comes before the hybrids: with 8 requests at once, nearly every algorithm is already above 300 ms (sprint 5
review), and a hybrid asks several of them for each list.

## Decisions to make in the plans

| Question | Item | Proposal |
| --- | --- | --- |
| Which algorithms get MAE and RMSE? | FEAT-059 | Only those that predict a rating. Report the share of ratings they could predict, never fill the others in |
| What sends the requests, and what if lists are too slow? | FEAT-050 | A script in the repository, against the real Compose stack. Measure first; a large fix gets its own item |
| "Shown but not clicked" needs suggestions that were shown. MovieLens has none | FEAT-033 | Draw uniformly when there are none, and report how often it happened |
| LightGBM is a new library in the image | FEAT-035 | Check its size, licence and memory before using it, as for embeddings |
| What does a hybrid combine? | FEAT-036 | Saved configurations, each trained as today. Each source can be switched off |
| ListNet compares a whole list: 5,000 contents per learner at the target size | FEAT-034 | Measure memory and time at the target size before choosing a sample |

## Risks

| Risk | Plan |
| --- | --- |
| A hybrid asks several algorithms for each list and becomes too slow | FEAT-050 first; time a full hybrid request at the target size |
| LightGBM adds weight or memory to every image | Train in the trainer only; measure the image before and after |
| A gradient is wrong but training still improves | Gradient checks by centered differences for each loss, as in FEAT-032 |
| A new algorithm only beats Popularity with settings found on the test part | Choose on validation, open the test part once |
| The computer has little free memory and sometimes runs on battery | Stop other projects; measure on mains power with a known algorithm the same day |

## Review

To be completed at the end of the sprint.

## Retrospective

To be completed at the end of the sprint.
