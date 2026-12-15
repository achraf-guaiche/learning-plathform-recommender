# Load test

Made by `scripts/load-test.sh`. Do not edit: run it again.

10,000 simulated learners, 5,000 contents, 606,847 ratings and 1,000,000 events. The API runs the
production image; each list is asked over HTTP by another learner, logged in. 320 requests for each
number of requests at once. The client and the database run on the same computer, and
take some of its time too.

## Lists under 300 ms?

The slowest of these lists, by p95:

| API processes | 1 at once | 8 at once | 32 at once | Memory |
| --- | --- | --- | --- | --- |
| 1 | 137 ms: yes | 286 ms: yes | 1,699 ms: **no** | 608 MB |
| 2 | 182 ms: yes | 251 ms: yes | 933 ms: **no** | 966 MB |
| 4 | 158 ms: yes | 219 ms: yes | 751 ms: **no** | 1,536 MB |

## 1 API process

| List | At once | p50 | p95 | Max | Errors | From the algorithm | Lists per second |
| --- | --- | --- | --- | --- | --- | --- | --- |
| unique_learners | 1 | 20 ms | 26 ms | 127 ms | 0 | 100% | 47.4 |
| unique_learners | 8 | 152 ms | 190 ms | 271 ms | 0 | 100% | 51.8 |
| unique_learners | 32 | 563 ms | **1,126 ms** | 1,934 ms | 0 | 100% | 50.1 |
| tf_idf | 1 | 35 ms | 45 ms | 165 ms | 0 | 100% | 27.3 |
| tf_idf | 8 | 204 ms | 256 ms | 313 ms | 0 | 100% | 38.5 |
| tf_idf | 32 | 869 ms | **1,699 ms** | 2,999 ms | 0 | 100% | 33.6 |
| item_knn | 1 | 47 ms | 73 ms | 231 ms | 0 | 100% | 19.7 |
| item_knn | 8 | 209 ms | 286 ms | 335 ms | 0 | 100% | 37.1 |
| item_knn | 32 | 758 ms | **1,522 ms** | 3,224 ms | 0 | 100% | 36.0 |
| implicit_als | 1 | 24 ms | 29 ms | 36 ms | 0 | 100% | 41.3 |
| implicit_als | 8 | 161 ms | 210 ms | 325 ms | 0 | 100% | 48.1 |
| implicit_als | 32 | 579 ms | **1,212 ms** | 1,705 ms | 0 | 100% | 48.0 |
| pairwise | 1 | 25 ms | 32 ms | 44 ms | 0 | 100% | 39.6 |
| pairwise | 8 | 157 ms | 197 ms | 221 ms | 0 | 100% | 50.6 |
| pairwise | 32 | 590 ms | **1,116 ms** | 2,466 ms | 0 | 100% | 47.9 |
| similar content | 1 | 25 ms | 137 ms | 413 ms | 0 |  | 25.2 |
| similar content | 8 | 142 ms | 180 ms | 239 ms | 0 |  | 55.2 |
| similar content | 32 | 531 ms | **1,021 ms** | 1,724 ms | 0 |  | 53.4 |

## 2 API processes

| List | At once | p50 | p95 | Max | Errors | From the algorithm | Lists per second |
| --- | --- | --- | --- | --- | --- | --- | --- |
| unique_learners | 1 | 22 ms | 27 ms | 125 ms | 0 | 100% | 43.4 |
| unique_learners | 8 | 95 ms | 144 ms | 206 ms | 0 | 100% | 83.6 |
| unique_learners | 32 | 383 ms | **616 ms** | 826 ms | 0 | 100% | 77.6 |
| tf_idf | 1 | 34 ms | 50 ms | 170 ms | 0 | 100% | 26.9 |
| tf_idf | 8 | 130 ms | 240 ms | 282 ms | 0 | 100% | 57.0 |
| tf_idf | 32 | 522 ms | **754 ms** | 1,046 ms | 0 | 100% | 56.8 |
| item_knn | 1 | 46 ms | 70 ms | 109 ms | 0 | 100% | 20.7 |
| item_knn | 8 | 160 ms | 251 ms | 361 ms | 0 | 100% | 49.6 |
| item_knn | 32 | 590 ms | **933 ms** | 1,550 ms | 0 | 100% | 50.4 |
| implicit_als | 1 | 23 ms | 28 ms | 34 ms | 0 | 100% | 42.7 |
| implicit_als | 8 | 93 ms | 156 ms | 292 ms | 0 | 100% | 82.7 |
| implicit_als | 32 | 397 ms | **636 ms** | 1,115 ms | 0 | 100% | 74.4 |
| pairwise | 1 | 22 ms | 29 ms | 34 ms | 0 | 100% | 43.7 |
| pairwise | 8 | 94 ms | 140 ms | 201 ms | 0 | 100% | 84.7 |
| pairwise | 32 | 386 ms | **520 ms** | 782 ms | 0 | 100% | 80.0 |
| similar content | 1 | 25 ms | 182 ms | 514 ms | 0 |  | 25.2 |
| similar content | 8 | 85 ms | 149 ms | 214 ms | 0 |  | 87.8 |
| similar content | 32 | 357 ms | **483 ms** | 550 ms | 0 |  | 86.6 |

## 4 API processes

| List | At once | p50 | p95 | Max | Errors | From the algorithm | Lists per second |
| --- | --- | --- | --- | --- | --- | --- | --- |
| unique_learners | 1 | 21 ms | 26 ms | 42 ms | 0 | 100% | 45.6 |
| unique_learners | 8 | 70 ms | 122 ms | 202 ms | 0 | 100% | 111.8 |
| unique_learners | 32 | 224 ms | **423 ms** | 548 ms | 0 | 100% | 126.3 |
| tf_idf | 1 | 35 ms | 45 ms | 168 ms | 0 | 100% | 26.9 |
| tf_idf | 8 | 96 ms | 219 ms | 280 ms | 0 | 100% | 69.1 |
| tf_idf | 32 | 388 ms | **603 ms** | 762 ms | 0 | 100% | 76.4 |
| item_knn | 1 | 48 ms | 78 ms | 107 ms | 0 | 100% | 19.6 |
| item_knn | 8 | 138 ms | 201 ms | 324 ms | 0 | 100% | 56.8 |
| item_knn | 32 | 447 ms | **751 ms** | 963 ms | 0 | 100% | 66.0 |
| implicit_als | 1 | 23 ms | 28 ms | 36 ms | 0 | 100% | 42.8 |
| implicit_als | 8 | 63 ms | 129 ms | 172 ms | 0 | 100% | 113.6 |
| implicit_als | 32 | 275 ms | **459 ms** | 579 ms | 0 | 100% | 105.7 |
| pairwise | 1 | 23 ms | 27 ms | 33 ms | 0 | 100% | 43.3 |
| pairwise | 8 | 66 ms | 133 ms | 211 ms | 0 | 100% | 109.4 |
| pairwise | 32 | 249 ms | **387 ms** | 516 ms | 0 | 100% | 120.2 |
| similar content | 1 | 26 ms | 158 ms | 467 ms | 0 |  | 23.3 |
| similar content | 8 | 69 ms | 115 ms | 193 ms | 0 |  | 111.2 |
| similar content | 32 | 236 ms | **389 ms** | 458 ms | 0 |  | 124.3 |

## Training

| Algorithm | Time | Memory | Model |
| --- | --- | --- | --- |
| unique_learners | 22 s | 531 MB | 0.1 MB |
| tf_idf | 26 s | 562 MB | 3.5 MB |
| item_knn | 39 s | 610 MB | 25.3 MB |
| implicit_als | 39 s | 610 MB | 2.5 MB |
| pairwise | 58 s | 611 MB | 3.2 MB |

## How to read it

- **p95**: 95% of the lists took less. In bold: above the 300 ms of the specification.
  A failed request counts with the time it took; **Errors** says how many failed.
- **From the algorithm**: the share of lists that the published algorithm made, at least
  in part. The others came from Popularity, the fallback.
- **similar content** does not depend on the published algorithm.
- Memory of the API: all its processes, after the measures, as `docker stats` gives it.
