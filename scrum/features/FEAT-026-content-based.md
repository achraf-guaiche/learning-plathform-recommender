# FEAT-026: Content-based algorithms

**Status:** Review · **Sprint:** 4 · **Points:** 8 · **Branch:** `feature/FEAT-026-content-based`
**Specification section:** content-based family; course chapter 3

## User story

As a learner, I want suggestions that resemble what I liked, even when few people have opened them.

## Acceptance criteria

- [x] Six algorithms with the options of the specification: tags, TF-IDF, recency profile, Rocchio, block combination,
  video signals
- [x] The worked examples of chapter 3 give the same values, except one rounding on the page (see below)
- [x] Each suggestion has a reason, such as "Similar to “Linear algebra refresher”"
- [x] A learner without history gets suggestions from their topics, or the fallback
- [x] "Similar content" uses words, tags and category
- [x] All six are evaluated against Popularity, and the results are reported even if poor
- [x] Lists stay under 300 ms (p95) at the target size, one request at a time
- [x] All checks pass

## Result

- `recommenders/features.py`: contents as vectors. `algorithms/content_based.py`: the six algorithms
- `services/similar.py`: the index of "Similar content", in the memory of the API. It is made in the background (12 s for
  5,000 items) and again when the published catalog changes, at most every 30 s. Until then, shared tags are used
- `scikit-learn` added. The backend image uses one thread per calculation (`OPENBLAS_NUM_THREADS=1`)

### Quality: 24 items, 300 simulated learners, NDCG@10

| Algorithm | Validation (61 learners) | Gain over Popularity | Test (58 learners) | Gain over Popularity |
| --- | --- | --- | --- | --- |
| Popularity | 0.305 | | 0.291 | |
| Random | 0.214 | −0.091 [−0.167, −0.018] | 0.259 | −0.032 [−0.095, 0.031] |
| Rocchio | 0.390 | +0.085 [−0.021, 0.187] | 0.442 | **+0.151 [0.064, 0.241]** |
| Tags | 0.358 | +0.053 [−0.047, 0.156] | 0.413 | **+0.123 [0.046, 0.212]** |
| Block combination | 0.332 | +0.027 [−0.072, 0.131] | 0.388 | **+0.098 [0.011, 0.196]** |
| TF-IDF | 0.252 | −0.053 [−0.149, 0.047] | 0.365 | +0.075 [−0.011, 0.166] |
| Recency profile | 0.247 | −0.058 [−0.150, 0.041] | 0.362 | +0.071 [−0.014, 0.162] |
| Video signals | 0.234 | −0.071 [−0.163, 0.016] | 0.267 | −0.023 [−0.113, 0.068] |

**None beats Popularity on both parts**; `segment_blend` still does (FEAT-025). Rocchio has the best averages, but its
validation interval includes 0. Video signals are no better than Popularity.

Limits: the learners are simulated and follow their topics, which favors algorithms that use topics. Most lists were
completed by the fallback (49% to 98%), because few of the 24 items resemble each other.

### Speed: 10,000 learners, 5,000 items, 1 million events

| Measure (p95) | One at a time | 8 at once |
| --- | --- | --- |
| Five algorithms | 45 to 60 ms | 493 ms (Rocchio) |
| Block combination | 97 ms | 646 ms |
| Similar content | 48 ms | 349 ms |

The first version took 361 to 490 ms. Two causes: explanations used vectors of 318,000 numbers, and the calculation
threads waited for each other. **With 8 requests at once, lists are above 300 ms** on this computer, which also ran the
database, the test client and other projects.

A training takes 17 to 24 s and 300 MB. An evaluation of 18 algorithms takes 259 s and 449 MB.

## Decisions

Approved with the plan: the category replaces the author; `scikit-learn`; no multilingual embeddings (FEAT-027).

Made while building:

- **A tag is one word** in the text. Otherwise "Personal development" suggested web pages, because of "development".
- **Transcripts are not read:** many items have none, and a long one would hide the description.
- **Liked** means finished, liked, kept, or rated 4 or more (setting). A refusal, a dislike or a rating of 1 or 2 wins.
- **Topics** are used when nothing was liked yet. Rocchio always uses them: they are its request.
- **Reasons tell the truth:** "Matches your topics" only with the tag, otherwise "Close to your topics".
- **Similar content needs a score of 0.15.** In the demo catalog, pairs with nothing in common reach 0.06, and pairs with
  a common tag start at 0.17.

## The course page

TP 1 of chapter 3 gives cos(D1, D2) = 0.164030. Its own formula gives 0.163953. Section 7, which says 0.1640, is right.
The test uses the formula.
