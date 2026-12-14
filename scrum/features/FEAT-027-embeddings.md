# FEAT-027: Multilingual embeddings

**Status:** Review · **Sprint:** 5 · **Points:** 5 · **Branch:** `feature/FEAT-027-embeddings`
**Specification section:** "Content-based"; course chapter 3

## User story

As a learner who reads English and French, I want contents about what interests me, whatever their words or language.

## Acceptance criteria

- [x] An English text is closer to its French translation than to another topic
- [x] The algorithm passes the tests shared by every algorithm; tests and CI download no model
- [x] It is compared with TF-IDF and Popularity on the demo data, with and without MMR
- [x] Image size, training time and memory are reported; lists stay under 300 ms (p95) at the target size, one request at a
  time
- [x] All checks pass

## Result

- `recommenders/algorithms/embeddings.py`: the algorithm. Profile, topics, reasons and lists are those of TF-IDF
- `recommenders/encoder.py`: the model, its download, and the vectors kept
- Migration `0019`, table `text_vectors`: a fingerprint of each text and its vector, never the text
- `scripts/movielens.sh`: starts the file storage, where the model is kept; `reports/movielens.md` regenerated. The
  results of the other algorithms did not change

### The model without PyTorch

Compared with the published PyTorch model on 16 texts:

| File | Size | Cosine with the original | Peak memory | Time per text |
| --- | --- | --- | --- | --- |
| Full | 470 MB | 1.000 | 1,700 MB | 33 ms |
| **Compressed (used)** | 118 MB | 0.994 on average, 0.983 at worst | 680 MB | 22 ms |

On the demo data, lists of both have 95% to 97% of their contents in common, often in another order. NDCG@10 is close:
0.231 (compressed) and 0.235 (full) on validation, 0.298 and 0.294 on test.

### On the demo data: it does not beat TF-IDF

| NDCG@10 | Validation (61 learners) | Gain over Popularity | Test (58 learners) | Gain over Popularity |
| --- | --- | --- | --- | --- |
| Popularity | 0.305 | | 0.291 | |
| TF-IDF | 0.252 | −0.053 [−0.149, 0.047] | 0.365 | +0.075 [−0.011, 0.166] |
| Embeddings | 0.231 | −0.074 [−0.152, 0.006] | 0.298 | +0.007 [−0.062, 0.080] |
| Embeddings without MMR | 0.228 | −0.077 [−0.161, 0.008] | 0.312 | +0.021 [−0.051, 0.095] |

- Nothing is conclusive. Embeddings against TF-IDF: −0.022 [−0.078, 0.033], then −0.067 [−0.137, 0.006].
- The learners are simulated and choose by tag. TF-IDF reads the tags, embeddings do not.
- Across languages it finds what one expects: "Introduction aux probabilités" → "Mean, median and spread", "Les bases du
  HTML" → "CSS layout with flexbox and grid". But with 24 contents, the next ones are often unrelated.
- **MMR:** contents of a list share fewer tags (0.086 instead of 0.103 on validation, 0.081 instead of 0.094 on test),
  without a clear change of quality.

### On MovieLens: far below Popularity

Split by person, gain −0.067 [−0.079, −0.055] on validation and −0.050 [−0.060, −0.040] on test. TF-IDF is also far below
(−0.057 and −0.043). Movies have no description there: embeddings only read titles.

### Cost: 10,000 learners, 5,000 contents of 40 words

| Measure | TF-IDF | Embeddings |
| --- | --- | --- |
| Complete request (p95), one at a time | 65 ms | 71 ms |
| Complete request (p95), 8 at once | 450 ms | 493 to 565 ms |
| First training | 31 s | 271 s |
| Next trainings | 31 s | 27 s |
| Memory of the first training | 506 MB | 755 MB |
| Saved model | 4 MB | 8 to 9 MB |

The production image grows from 604 to 727 MB. The vectors of 5,000 texts take 8 MB in the database.

## Decisions

- **The compressed file,** because memory is limited. The full one would need 1.7 GB for each first training.
- **The model is not in the image.** The trainer downloads it the first time it is needed (130 MB), checks its fingerprint,
  and keeps it in the file storage. A file with another fingerprint is never run.
- **Only title and description are read,** up to 128 tokens, the limit of the model.
- **One text at a time:** in the compressed model, texts read together change each other a little.
- **Vectors are forgotten after 30 days** without any training that reads the text.
- **Every content gets a score.** Unlike words, two meanings are never entirely different.
- **The test with the real model is skipped by default.** It passes, and runs with `TEXT_MODEL_DIR`
  (`tests/test_embeddings.py`).
- **MMR** exists since FEAT-023: only its effect was measured. "Similar content" still compares words, tags and category.

**Commit message:** `feat(recommenders): add multilingual embeddings (FEAT-027)`
