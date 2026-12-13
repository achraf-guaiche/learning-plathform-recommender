# Algorithms measured on MovieLens

Made by `scripts/movielens.sh`. Do not edit: run it again.

MovieLens has ratings of movies by real people. It shows whether an algorithm works on real tastes,
not how good it would be for learning: movies are not courses, and people rate them, sometimes long
after watching.

610 people, 9,742 movies, 100,836 ratings. Split 70/15/15, seed 42.
Algorithms learned from 70,585 ratings by 453 people, before 18 August 2013.

File: `ml-latest-small.zip`, SHA-256 `696d65a3dfceac7c45750ad32df2c259311949efec81f0f144fdfb91ebc9e436`  
Versions: numpy 2.5.5, python 3.12.16, scikit-learn 1.10.0, scipy 1.18.1

## Validation: 18 August 2013 to 19 November 2016

106 people rated something new 4 or more, of whom **15 known** and 91 new. The catalog had 8,546 movies.

| Algorithm | NDCG@10 | Gain | NDCG@10, known people | Gain, known people | Recall@10 | Coverage | Fallback |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Bayesian average | 0.294 [0.247, 0.341] | +0.034 [-0.001, 0.067] | 0.134 [0.066, 0.216] | **+0.032 [0.004, 0.064]** | 0.075 | 0.4% | 0% |
| Event count | 0.260 [0.216, 0.306] | +0.000 [0.000, 0.000] | 0.102 [0.038, 0.173] | +0.000 [0.000, 0.000] | 0.058 | 0.6% | 0% |
| Segment blend | 0.260 [0.216, 0.306] | +0.000 [0.000, 0.000] | 0.102 [0.038, 0.173] | +0.000 [0.000, 0.000] | 0.058 | 0.6% | 0% |
| Smoothed click rate \* | 0.260 [0.216, 0.306] | +0.000 [0.000, 0.000] | 0.102 [0.038, 0.173] | +0.000 [0.000, 0.000] | 0.058 | 0.6% | 100% |
| Popularity (unique learners) | 0.260 [0.216, 0.306] |  | 0.102 [0.038, 0.173] |  | 0.058 | 0.6% | 0% |
| Video signals \* | 0.260 [0.216, 0.306] | +0.000 [0.000, 0.000] | 0.102 [0.038, 0.173] | +0.000 [0.000, 0.000] | 0.058 | 0.6% | 100% |
| Weighted events | 0.260 [0.216, 0.306] | +0.000 [0.000, 0.000] | 0.102 [0.038, 0.173] | +0.000 [0.000, 0.000] | 0.058 | 0.6% | 0% |
| Likes and dislikes (Rocchio) | 0.252 [0.207, 0.299] | -0.008 [-0.019, 0.004] | 0.046 [0.000, 0.110] | -0.056 [-0.135, 0.030] | 0.047 | 1.3% | 86% |
| Words (TF-IDF) | 0.252 [0.207, 0.298] | -0.008 [-0.019, 0.003] | 0.045 [0.000, 0.109] | -0.057 [-0.136, 0.027] | 0.047 | 1.3% | 86% |
| Tags | 0.250 [0.204, 0.297] | **-0.010 [-0.020, -0.002]** | 0.031 [0.000, 0.067] | **-0.072 [-0.138, -0.012]** | 0.047 | 1.4% | 86% |
| Recent interests | 0.250 [0.205, 0.296] | -0.010 [-0.023, 0.003] | 0.028 [0.000, 0.081] | -0.074 [-0.155, 0.020] | 0.047 | 1.8% | 86% |
| Words, tags and category | 0.249 [0.204, 0.296] | **-0.011 [-0.021, -0.002]** | 0.025 [0.000, 0.068] | **-0.077 [-0.145, -0.015]** | 0.047 | 1.5% | 86% |
| Trending | 0.036 [0.024, 0.048] | **-0.225 [-0.266, -0.184]** | 0.029 [0.009, 0.053] | **-0.073 [-0.136, -0.019]** | 0.009 | 0.3% | 100% |
| Sliding window | 0.019 [0.012, 0.030] | **-0.241 [-0.286, -0.197]** | 0.019 [0.000, 0.055] | **-0.083 [-0.156, -0.002]** | 0.003 | 0.3% | 2% |
| Time decay | 0.015 [0.008, 0.025] | **-0.245 [-0.289, -0.203]** | 0.015 [0.000, 0.051] | **-0.088 [-0.163, -0.004]** | 0.001 | 0.3% | 0% |
| Random | 0.008 [0.002, 0.014] | **-0.253 [-0.295, -0.210]** | 0.000 [0.000, 0.000] | **-0.102 [-0.173, -0.038]** | 0.001 | 11.5% | 0% |

## Test: 19 November 2016 to 24 September 2018

95 people rated something new 4 or more, of whom **9 known** and 86 new. The catalog had 9,388 movies.

| Algorithm | NDCG@10 | Gain | NDCG@10, known people | Gain, known people | Recall@10 | Coverage | Fallback |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Bayesian average | 0.244 [0.197, 0.291] | +0.022 [-0.013, 0.056] | 0.084 [0.000, 0.204] | +0.026 [0.000, 0.076] | 0.057 | 0.6% | 0% |
| Event count | 0.222 [0.175, 0.271] | +0.000 [0.000, 0.000] | 0.059 [0.000, 0.176] | +0.000 [0.000, 0.000] | 0.051 | 0.7% | 0% |
| Segment blend | 0.222 [0.175, 0.271] | +0.000 [0.000, 0.000] | 0.059 [0.000, 0.176] | +0.000 [0.000, 0.000] | 0.051 | 0.7% | 0% |
| Smoothed click rate \* | 0.222 [0.175, 0.271] | +0.000 [0.000, 0.000] | 0.059 [0.000, 0.176] | +0.000 [0.000, 0.000] | 0.051 | 0.7% | 100% |
| Popularity (unique learners) | 0.222 [0.175, 0.271] |  | 0.059 [0.000, 0.176] |  | 0.051 | 0.7% | 0% |
| Video signals \* | 0.222 [0.175, 0.271] | +0.000 [0.000, 0.000] | 0.059 [0.000, 0.176] | +0.000 [0.000, 0.000] | 0.051 | 0.7% | 100% |
| Weighted events | 0.222 [0.175, 0.271] | +0.000 [0.000, 0.000] | 0.059 [0.000, 0.176] | +0.000 [0.000, 0.000] | 0.051 | 0.7% | 0% |
| Words, tags and category | 0.216 [0.169, 0.264] | -0.006 [-0.017, 0.000] | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.051 | 1.2% | 91% |
| Recent interests | 0.216 [0.169, 0.264] | -0.006 [-0.017, 0.000] | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.051 | 1.4% | 91% |
| Likes and dislikes (Rocchio) | 0.216 [0.169, 0.264] | -0.006 [-0.017, 0.000] | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.051 | 1.1% | 91% |
| Tags | 0.216 [0.169, 0.264] | -0.006 [-0.017, 0.000] | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.051 | 1.1% | 91% |
| Words (TF-IDF) | 0.216 [0.169, 0.264] | -0.006 [-0.017, 0.000] | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.051 | 1.1% | 91% |
| Trending | 0.028 [0.020, 0.036] | **-0.194 [-0.239, -0.152]** | 0.007 [0.000, 0.021] | -0.051 [-0.154, 0.000] | 0.011 | 0.4% | 100% |
| Sliding window | 0.011 [0.005, 0.019] | **-0.210 [-0.258, -0.166]** | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.001 | 0.3% | 4% |
| Time decay | 0.009 [0.003, 0.016] | **-0.212 [-0.259, -0.169]** | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.001 | 0.3% | 0% |
| Random | 0.005 [0.001, 0.009] | **-0.217 [-0.266, -0.170]** | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.001 | 9.5% | 0% |

## How to read it

- The same split by date, lists, options and metrics as on the platform (`services/evaluation.py`),
  with the default settings of every algorithm. Nothing was tuned, so the test part could be opened.
- **Gain** is the difference with Popularity on the same people, with its 95% interval. In bold:
  the interval excludes 0. With this many comparisons, one or two can do so by luck.
- **Known people** rated something before the training ended. The others are new: an algorithm
  knows nothing about them, and Popularity completes or makes their list. Most people rate
  everything in one sitting, so a split by date leaves few known ones. **Below 30, they only give a
  hint: this report cannot rank the algorithms that follow the tastes of each person.**
- **Fallback** is the share of lists completed by Popularity. An algorithm marked \* gave no
  suggestion at all, as MovieLens lacks what it needs (clicks, plays). Its line is Popularity's, and
  says nothing about it.
- Relevant means rated 4 or more. A rating counts as opening the movie. Genres are the tags, and the
  first one is the category. There are no topics, dislikes, favorites nor watching time.
- A movie is in the catalog from the year after its release, or from its first rating.

## Source

F. Maxwell Harper and Joseph A. Konstan. 2015. The MovieLens Datasets: History and Context. ACM
Transactions on Interactive Intelligent Systems 5, 4: 19:1-19:19. https://doi.org/10.1145/2827872

GroupLens calls this version a development dataset: it can change, and is not meant for published
research. The fingerprint above tells which one was used. The University of Minnesota and GroupLens
do not endorse these results.
