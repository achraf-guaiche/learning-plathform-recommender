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
| 1 | 222 ms: yes | 870 ms: **no** | 4,241 ms: **no** | 640 MB |
| 2 | 223 ms: yes | 579 ms: **no** | 1,802 ms: **no** | 949 MB |
| 4 | 229 ms: yes | 438 ms: **no** | 1,242 ms: **no** | 1,492 MB |

## 1 API process

| List | At once | p50 | p95 | Max | Errors | From the algorithm | Lists per second |
| --- | --- | --- | --- | --- | --- | --- | --- |
| unique_learners | 1 | 34 ms | 53 ms | 145 ms | 0 | 100% | 27.3 |
| unique_learners | 8 | 348 ms | **628 ms** | 820 ms | 0 | 100% | 21.0 |
| unique_learners | 32 | 1,239 ms | **2,939 ms** | 7,056 ms | 0 | 100% | 21.8 |
| tf_idf | 1 | 50 ms | 63 ms | 81 ms | 0 | 100% | 19.7 |
| tf_idf | 8 | 465 ms | **870 ms** | 1,286 ms | 0 | 100% | 15.6 |
| tf_idf | 32 | 1,839 ms | **4,241 ms** | 6,205 ms | 0 | 100% | 14.9 |
| item_knn | 1 | 59 ms | 93 ms | 250 ms | 0 | 100% | 15.7 |
| item_knn | 8 | 302 ms | **406 ms** | 698 ms | 0 | 100% | 25.8 |
| item_knn | 32 | 1,069 ms | **2,029 ms** | 3,540 ms | 0 | 100% | 26.3 |
| implicit_als | 1 | 36 ms | 46 ms | 149 ms | 0 | 100% | 26.8 |
| implicit_als | 8 | 234 ms | 286 ms | 390 ms | 0 | 100% | 33.8 |
| implicit_als | 32 | 902 ms | **1,788 ms** | 3,259 ms | 0 | 100% | 31.8 |
| pairwise | 1 | 40 ms | 73 ms | 110 ms | 0 | 100% | 22.5 |
| pairwise | 8 | 318 ms | **539 ms** | 670 ms | 0 | 100% | 23.4 |
| pairwise | 32 | 1,342 ms | **2,512 ms** | 4,498 ms | 0 | 100% | 21.9 |
| similar content | 1 | 59 ms | 222 ms | 618 ms | 0 |  | 11.5 |
| similar content | 8 | 358 ms | **626 ms** | 748 ms | 0 |  | 20.3 |
| similar content | 32 | 1,288 ms | **2,646 ms** | 4,521 ms | 0 |  | 21.7 |

## 2 API processes

| List | At once | p50 | p95 | Max | Errors | From the algorithm | Lists per second |
| --- | --- | --- | --- | --- | --- | --- | --- |
| unique_learners | 1 | 44 ms | 98 ms | 191 ms | 0 | 100% | 19.0 |
| unique_learners | 8 | 151 ms | 282 ms | 466 ms | 0 | 100% | 48.9 |
| unique_learners | 32 | 761 ms | **1,033 ms** | 1,738 ms | 0 | 100% | 40.2 |
| tf_idf | 1 | 69 ms | 134 ms | 157 ms | 0 | 100% | 13.1 |
| tf_idf | 8 | 297 ms | **579 ms** | 777 ms | 0 | 100% | 24.3 |
| tf_idf | 32 | 1,269 ms | **1,802 ms** | 2,406 ms | 0 | 100% | 23.8 |
| item_knn | 1 | 65 ms | 102 ms | 347 ms | 0 | 100% | 14.3 |
| item_knn | 8 | 213 ms | **338 ms** | 462 ms | 0 | 100% | 38.4 |
| item_knn | 32 | 976 ms | **1,686 ms** | 2,630 ms | 0 | 100% | 29.4 |
| implicit_als | 1 | 41 ms | 90 ms | 117 ms | 0 | 100% | 21.2 |
| implicit_als | 8 | 175 ms | 294 ms | 402 ms | 0 | 100% | 44.8 |
| implicit_als | 32 | 820 ms | **1,209 ms** | 1,542 ms | 0 | 100% | 37.3 |
| pairwise | 1 | 43 ms | 104 ms | 123 ms | 0 | 100% | 18.9 |
| pairwise | 8 | 191 ms | **329 ms** | 555 ms | 0 | 100% | 40.0 |
| pairwise | 32 | 851 ms | **1,208 ms** | 1,424 ms | 0 | 100% | 36.0 |
| similar content | 1 | 62 ms | 223 ms | 681 ms | 0 |  | 11.8 |
| similar content | 8 | 186 ms | 291 ms | 477 ms | 0 |  | 42.7 |
| similar content | 32 | 858 ms | **1,163 ms** | 1,570 ms | 0 |  | 35.7 |

## 4 API processes

| List | At once | p50 | p95 | Max | Errors | From the algorithm | Lists per second |
| --- | --- | --- | --- | --- | --- | --- | --- |
| unique_learners | 1 | 40 ms | 75 ms | 188 ms | 0 | 100% | 22.6 |
| unique_learners | 8 | 109 ms | 228 ms | 412 ms | 0 | 100% | 63.9 |
| unique_learners | 32 | 502 ms | **728 ms** | 921 ms | 0 | 100% | 60.4 |
| tf_idf | 1 | 70 ms | 144 ms | 176 ms | 0 | 100% | 12.7 |
| tf_idf | 8 | 208 ms | **438 ms** | 653 ms | 0 | 100% | 34.2 |
| tf_idf | 32 | 790 ms | **1,216 ms** | 1,781 ms | 0 | 100% | 38.6 |
| item_knn | 1 | 84 ms | 161 ms | 523 ms | 0 | 100% | 10.6 |
| item_knn | 8 | 199 ms | **362 ms** | 617 ms | 0 | 100% | 36.5 |
| item_knn | 32 | 750 ms | **1,242 ms** | 1,604 ms | 0 | 100% | 40.2 |
| implicit_als | 1 | 43 ms | 86 ms | 136 ms | 0 | 100% | 20.5 |
| implicit_als | 8 | 99 ms | 226 ms | 355 ms | 0 | 100% | 70.0 |
| implicit_als | 32 | 395 ms | **660 ms** | 955 ms | 0 | 100% | 74.1 |
| pairwise | 1 | 41 ms | 97 ms | 140 ms | 0 | 100% | 20.4 |
| pairwise | 8 | 99 ms | 198 ms | 287 ms | 0 | 100% | 74.4 |
| pairwise | 32 | 444 ms | **708 ms** | 832 ms | 0 | 100% | 68.1 |
| similar content | 1 | 50 ms | 229 ms | 552 ms | 0 |  | 13.8 |
| similar content | 8 | 134 ms | 254 ms | 446 ms | 0 |  | 53.6 |
| similar content | 32 | 437 ms | **861 ms** | 1,168 ms | 0 |  | 63.9 |

## Training

| Algorithm | Time | Memory | Model |
| --- | --- | --- | --- |
| unique_learners | 31 s | 531 MB | 0.1 MB |
| tf_idf | 37 s | 563 MB | 3.5 MB |
| item_knn | 51 s | 610 MB | 25.3 MB |
| implicit_als | 66 s | 610 MB | 2.5 MB |
| pairwise | 80 s | 625 MB | 3.2 MB |

## How to read it

- **p95**: 95% of the lists took less. In bold: above the 300 ms of the specification.
  A failed request counts with the time it took; **Errors** says how many failed.
- **From the algorithm**: the share of lists that the published algorithm made, at least
  in part. The others came from Popularity, the fallback.
- **similar content** does not depend on the published algorithm.
- Memory of the API: all its processes, after the measures, as `docker stats` gives it.
