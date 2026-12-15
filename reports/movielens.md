# Algorithms measured on MovieLens

Made by `scripts/movielens.sh`. Do not edit: run it again.

MovieLens has ratings of movies by real people. It shows whether an algorithm works on real tastes,
not how good it would be for learning: movies are not courses, and people rate them, sometimes long
after watching.

610 people, 9,742 movies, 100,836 ratings. Split 70/15/15, seed 42.

File: `ml-latest-small.zip`, SHA-256 `696d65a3dfceac7c45750ad32df2c259311949efec81f0f144fdfb91ebc9e436`  
Versions: numpy 2.5.5, onnxruntime 1.32.0, python 3.12.16, scikit-learn 1.10.0, scipy 1.18.1

## Split by date

As on the platform: nobody's later ratings are used, whoever they are. It shows what people would
really have received. Most of them rate everything in one sitting, so few were known before.

Algorithms learned from 70,585 ratings by 453 people, before 18 August 2013.

### Validation: 18 August 2013 to 19 November 2016

106 people rated something new 4 or more, of whom **15 known** and 91 new. The catalog had 8,546 movies.

| Algorithm | NDCG@10 | Gain | NDCG@10, known people | Gain, known people | Recall@10 | Coverage | Fallback |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Bayesian average | 0.294 [0.247, 0.341] | +0.034 [-0.001, 0.067] | 0.134 [0.066, 0.216] | **+0.032 [0.004, 0.064]** | 0.075 | 0.4% | 0% |
| Truncated SVD | 0.269 [0.224, 0.315] | +0.009 [-0.006, 0.028] | 0.168 [0.053, 0.298] | +0.065 [-0.052, 0.194] | 0.051 | 0.9% | 86% |
| Used together (co-occurrence) | 0.266 [0.220, 0.312] | +0.006 [-0.003, 0.017] | 0.145 [0.051, 0.257] | +0.043 [-0.027, 0.119] | 0.059 | 0.7% | 86% |
| Factorization (implicit ALS) | 0.265 [0.221, 0.309] | +0.005 [-0.001, 0.012] | 0.139 [0.061, 0.231] | +0.036 [-0.009, 0.086] | 0.058 | 0.8% | 86% |
| Same learners (cosine, Jaccard or lift) | 0.263 [0.219, 0.309] | +0.003 [-0.009, 0.015] | 0.124 [0.049, 0.213] | +0.021 [-0.074, 0.107] | 0.053 | 1.2% | 86% |
| Event count | 0.260 [0.216, 0.306] | +0.000 [0.000, 0.000] | 0.102 [0.038, 0.173] | +0.000 [0.000, 0.000] | 0.058 | 0.6% | 0% |
| Segment blend | 0.260 [0.216, 0.306] | +0.000 [0.000, 0.000] | 0.102 [0.038, 0.173] | +0.000 [0.000, 0.000] | 0.058 | 0.6% | 0% |
| Smoothed click rate \* | 0.260 [0.216, 0.306] | +0.000 [0.000, 0.000] | 0.102 [0.038, 0.173] | +0.000 [0.000, 0.000] | 0.058 | 0.6% | 100% |
| Popularity (unique learners) | 0.260 [0.216, 0.306] |  | 0.102 [0.038, 0.173] |  | 0.058 | 0.6% | 0% |
| Video signals \* | 0.260 [0.216, 0.306] | +0.000 [0.000, 0.000] | 0.102 [0.038, 0.173] | +0.000 [0.000, 0.000] | 0.058 | 0.6% | 100% |
| Weighted events | 0.260 [0.216, 0.306] | +0.000 [0.000, 0.000] | 0.102 [0.038, 0.173] | +0.000 [0.000, 0.000] | 0.058 | 0.6% | 0% |
| Used or not (pointwise) | 0.259 [0.214, 0.305] | -0.001 [-0.011, 0.009] | 0.097 [0.037, 0.168] | -0.006 [-0.081, 0.071] | 0.048 | 1.3% | 86% |
| Used before not used (pairwise) | 0.257 [0.212, 0.302] | -0.004 [-0.014, 0.004] | 0.077 [0.025, 0.142] | -0.025 [-0.090, 0.028] | 0.049 | 0.9% | 86% |
| Likes and dislikes (Rocchio) | 0.252 [0.207, 0.299] | -0.008 [-0.019, 0.004] | 0.046 [0.000, 0.110] | -0.056 [-0.135, 0.030] | 0.047 | 1.3% | 86% |
| Words (TF-IDF) | 0.252 [0.207, 0.298] | -0.008 [-0.019, 0.003] | 0.045 [0.000, 0.109] | -0.057 [-0.136, 0.027] | 0.047 | 1.3% | 86% |
| Tags | 0.250 [0.204, 0.297] | **-0.010 [-0.020, -0.002]** | 0.031 [0.000, 0.067] | **-0.072 [-0.138, -0.012]** | 0.047 | 1.4% | 86% |
| Recent interests | 0.250 [0.205, 0.296] | -0.010 [-0.023, 0.003] | 0.028 [0.000, 0.081] | -0.074 [-0.155, 0.020] | 0.047 | 1.8% | 86% |
| Words, tags and category | 0.249 [0.204, 0.296] | **-0.011 [-0.021, -0.002]** | 0.025 [0.000, 0.068] | **-0.077 [-0.145, -0.015]** | 0.047 | 1.5% | 86% |
| Factorization (SGD) | 0.248 [0.203, 0.294] | **-0.012 [-0.023, -0.002]** | 0.018 [0.004, 0.034] | **-0.084 [-0.155, -0.016]** | 0.048 | 0.8% | 86% |
| Meaning (embeddings) | 0.247 [0.203, 0.294] | **-0.013 [-0.024, -0.004]** | 0.010 [0.000, 0.025] | **-0.092 [-0.160, -0.032]** | 0.047 | 0.7% | 86% |
| Similar learners (User-KNN) | 0.246 [0.202, 0.293] | **-0.014 [-0.025, -0.004]** | 0.005 [0.000, 0.016] | **-0.098 [-0.169, -0.032]** | 0.046 | 0.8% | 86% |
| Contents rated alike (Item-KNN) | 0.246 [0.201, 0.293] | **-0.014 [-0.024, -0.004]** | 0.004 [0.000, 0.015] | **-0.098 [-0.164, -0.037]** | 0.046 | 1.8% | 86% |
| Biases only | 0.246 [0.201, 0.292] | **-0.014 [-0.026, -0.005]** | 0.000 [0.000, 0.000] | **-0.102 [-0.173, -0.038]** | 0.046 | 0.3% | 86% |
| Factorization (explicit ALS) | 0.246 [0.201, 0.292] | **-0.014 [-0.026, -0.005]** | 0.000 [0.000, 0.000] | **-0.102 [-0.173, -0.038]** | 0.046 | 0.4% | 86% |
| Trending | 0.036 [0.024, 0.048] | **-0.225 [-0.266, -0.184]** | 0.029 [0.009, 0.053] | **-0.073 [-0.136, -0.019]** | 0.009 | 0.3% | 100% |
| Sliding window | 0.019 [0.012, 0.030] | **-0.241 [-0.286, -0.197]** | 0.019 [0.000, 0.055] | **-0.083 [-0.156, -0.002]** | 0.003 | 0.3% | 2% |
| Time decay | 0.015 [0.008, 0.025] | **-0.245 [-0.289, -0.203]** | 0.015 [0.000, 0.051] | **-0.088 [-0.163, -0.004]** | 0.001 | 0.3% | 0% |
| Random | 0.008 [0.002, 0.014] | **-0.253 [-0.295, -0.210]** | 0.000 [0.000, 0.000] | **-0.102 [-0.173, -0.038]** | 0.001 | 11.5% | 0% |

#### Predicted ratings

106 people gave 15,125 ratings in it. Lower is better.

| Algorithm | MAE | Difference with Bayesian average | RMSE | Predicted |
| --- | --- | --- | --- | --- |
| Factorization (SGD) | 0.662 [0.554, 0.774] | **-0.107 [-0.225, -0.025]** | 0.919 [0.744, 1.082] | 9% |
| Factorization (explicit ALS) | 0.664 [0.526, 0.795] | -0.104 [-0.235, 0.006] | 0.943 [0.747, 1.109] | 9% |
| Biases only | 0.666 [0.544, 0.783] | -0.103 [-0.237, 0.010] | 0.933 [0.763, 1.092] | 9% |
| Similar learners (User-KNN) | 0.710 [0.561, 0.828] | -0.059 [-0.233, 0.088] | 1.000 [0.839, 1.135] | 9% |
| Contents rated alike (Item-KNN) | 0.717 [0.568, 0.846] | -0.052 [-0.218, 0.074] | 0.996 [0.810, 1.149] | 9% |
| Bayesian average | 0.756 [0.707, 0.809] |  | 0.978 [0.910, 1.048] | 84% |

### Test: 19 November 2016 to 24 September 2018

95 people rated something new 4 or more, of whom **9 known** and 86 new. The catalog had 9,388 movies.

| Algorithm | NDCG@10 | Gain | NDCG@10, known people | Gain, known people | Recall@10 | Coverage | Fallback |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Bayesian average | 0.244 [0.197, 0.291] | +0.022 [-0.013, 0.056] | 0.084 [0.000, 0.204] | +0.026 [0.000, 0.076] | 0.057 | 0.6% | 0% |
| Truncated SVD | 0.227 [0.180, 0.276] | +0.005 [0.000, 0.013] | 0.114 [0.000, 0.285] | +0.056 [0.000, 0.120] | 0.053 | 1.0% | 91% |
| Used or not (pointwise) | 0.225 [0.177, 0.273] | +0.003 [0.000, 0.009] | 0.091 [0.000, 0.255] | +0.032 [0.000, 0.082] | 0.053 | 1.1% | 91% |
| Factorization (implicit ALS) | 0.223 [0.176, 0.271] | +0.001 [0.000, 0.003] | 0.068 [0.000, 0.189] | +0.009 [0.000, 0.028] | 0.052 | 1.0% | 91% |
| Used together (co-occurrence) | 0.222 [0.176, 0.270] | +0.000 [-0.004, 0.004] | 0.060 [0.000, 0.158] | +0.002 [-0.042, 0.047] | 0.053 | 0.9% | 91% |
| Event count | 0.222 [0.175, 0.271] | +0.000 [0.000, 0.000] | 0.059 [0.000, 0.176] | +0.000 [0.000, 0.000] | 0.051 | 0.7% | 0% |
| Segment blend | 0.222 [0.175, 0.271] | +0.000 [0.000, 0.000] | 0.059 [0.000, 0.176] | +0.000 [0.000, 0.000] | 0.051 | 0.7% | 0% |
| Smoothed click rate \* | 0.222 [0.175, 0.271] | +0.000 [0.000, 0.000] | 0.059 [0.000, 0.176] | +0.000 [0.000, 0.000] | 0.051 | 0.7% | 100% |
| Popularity (unique learners) | 0.222 [0.175, 0.271] |  | 0.059 [0.000, 0.176] |  | 0.051 | 0.7% | 0% |
| Video signals \* | 0.222 [0.175, 0.271] | +0.000 [0.000, 0.000] | 0.059 [0.000, 0.176] | +0.000 [0.000, 0.000] | 0.051 | 0.7% | 100% |
| Weighted events | 0.222 [0.175, 0.271] | +0.000 [0.000, 0.000] | 0.059 [0.000, 0.176] | +0.000 [0.000, 0.000] | 0.051 | 0.7% | 0% |
| Used before not used (pairwise) | 0.221 [0.175, 0.270] | -0.001 [-0.002, 0.000] | 0.052 [0.000, 0.157] | -0.006 [-0.019, 0.000] | 0.052 | 0.9% | 91% |
| Same learners (cosine, Jaccard or lift) | 0.219 [0.172, 0.269] | -0.003 [-0.015, 0.007] | 0.032 [0.000, 0.087] | -0.027 [-0.154, 0.073] | 0.051 | 1.2% | 91% |
| Factorization (SGD) | 0.219 [0.173, 0.268] | -0.003 [-0.008, 0.000] | 0.032 [0.000, 0.095] | -0.027 [-0.081, 0.000] | 0.051 | 0.8% | 91% |
| Biases only | 0.216 [0.169, 0.264] | -0.006 [-0.017, 0.000] | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.051 | 0.5% | 91% |
| Words, tags and category | 0.216 [0.169, 0.264] | -0.006 [-0.017, 0.000] | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.051 | 1.2% | 91% |
| Meaning (embeddings) | 0.216 [0.169, 0.264] | -0.006 [-0.017, 0.000] | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.051 | 0.9% | 91% |
| Factorization (explicit ALS) | 0.216 [0.169, 0.264] | -0.006 [-0.017, 0.000] | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.051 | 0.7% | 91% |
| Contents rated alike (Item-KNN) | 0.216 [0.169, 0.264] | -0.006 [-0.017, 0.000] | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.051 | 1.3% | 91% |
| Recent interests | 0.216 [0.169, 0.264] | -0.006 [-0.017, 0.000] | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.051 | 1.4% | 91% |
| Likes and dislikes (Rocchio) | 0.216 [0.169, 0.264] | -0.006 [-0.017, 0.000] | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.051 | 1.1% | 91% |
| Tags | 0.216 [0.169, 0.264] | -0.006 [-0.017, 0.000] | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.051 | 1.1% | 91% |
| Words (TF-IDF) | 0.216 [0.169, 0.264] | -0.006 [-0.017, 0.000] | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.051 | 1.1% | 91% |
| Similar learners (User-KNN) | 0.216 [0.169, 0.264] | -0.006 [-0.017, 0.000] | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.051 | 0.9% | 91% |
| Trending | 0.028 [0.020, 0.036] | **-0.194 [-0.239, -0.152]** | 0.007 [0.000, 0.021] | -0.051 [-0.154, 0.000] | 0.011 | 0.4% | 100% |
| Sliding window | 0.011 [0.005, 0.019] | **-0.210 [-0.258, -0.166]** | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.001 | 0.3% | 4% |
| Time decay | 0.009 [0.003, 0.016] | **-0.212 [-0.259, -0.169]** | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.001 | 0.3% | 0% |
| Random | 0.005 [0.001, 0.009] | **-0.217 [-0.266, -0.170]** | 0.000 [0.000, 0.000] | -0.059 [-0.176, 0.000] | 0.001 | 9.5% | 0% |

#### Predicted ratings

96 people gave 15,126 ratings in it. Lower is better.

| Algorithm | MAE | Difference with Bayesian average | RMSE | Predicted |
| --- | --- | --- | --- | --- |
| Factorization (SGD) | 0.708 [0.529, 0.873] | +0.000 [-0.068, 0.063] | 0.936 [0.734, 1.122] | 3% |
| Biases only | 0.713 [0.543, 0.864] | +0.006 [-0.144, 0.124] | 0.956 [0.774, 1.109] | 3% |
| Similar learners (User-KNN) | 0.746 [0.560, 0.929] | +0.038 [-0.175, 0.199] | 0.981 [0.783, 1.141] | 3% |
| Factorization (explicit ALS) | 0.751 [0.568, 0.932] | +0.044 [-0.125, 0.214] | 0.992 [0.783, 1.179] | 3% |
| Bayesian average | 0.776 [0.719, 0.836] |  | 1.004 [0.920, 1.090] | 69% |
| Contents rated alike (Item-KNN) | 0.871 [0.640, 1.140] | **+0.163 [0.053, 0.277]** | 1.182 [0.859, 1.554] | 3% |

## Split by person

For each person, algorithms learn from the oldest 70% of their own ratings. Everyone is known, so
the algorithms that follow the tastes of each person can be compared.

**Not comparable with the split by date, and easier than reality:** what is learned includes ratings
that other people gave later, such as which movies would become popular. Use it to compare
algorithms with each other, never to say how good one would be for learners. Ratings given in the
same second have no known order: they are cut by movie number.

Algorithms learned from 70,856 ratings by 610 people.

### Validation: the next 15% of each person

581 people rated something 4 or more in it. The catalog had 9,742 movies.

| Algorithm | NDCG@10 | Gain | Recall@10 | Coverage | Fallback |
| --- | --- | --- | --- | --- | --- |
| Same learners (cosine, Jaccard or lift) | 0.086 [0.075, 0.098] | +0.011 [-0.001, 0.026] | 0.086 | 4.6% | 0% |
| Truncated SVD | 0.084 [0.072, 0.096] | +0.009 [-0.000, 0.019] | 0.076 | 2.1% | 0% |
| Event count | 0.075 [0.064, 0.087] | +0.000 [0.000, 0.000] | 0.067 | 0.9% | 0% |
| Smoothed click rate \* | 0.075 [0.064, 0.087] | +0.000 [0.000, 0.000] | 0.067 | 0.9% | 100% |
| Popularity (unique learners) | 0.075 [0.064, 0.087] |  | 0.067 | 0.9% | 0% |
| Video signals \* | 0.075 [0.064, 0.087] | +0.000 [0.000, 0.000] | 0.067 | 0.9% | 100% |
| Weighted events | 0.075 [0.064, 0.087] | +0.000 [0.000, 0.000] | 0.067 | 0.9% | 0% |
| Segment blend | 0.075 [0.064, 0.087] | -0.000 [-0.000, 0.000] | 0.067 | 0.9% | 0% |
| Used before not used (pairwise) | 0.074 [0.063, 0.086] | -0.000 [-0.004, 0.004] | 0.065 | 0.9% | 0% |
| Used or not (pointwise) | 0.073 [0.062, 0.085] | -0.001 [-0.006, 0.003] | 0.063 | 0.9% | 0% |
| Factorization (implicit ALS) | 0.073 [0.061, 0.084] | -0.002 [-0.012, 0.008] | 0.073 | 1.8% | 0% |
| Bayesian average | 0.063 [0.053, 0.074] | **-0.011 [-0.020, -0.002]** | 0.059 | 0.6% | 0% |
| Used together (co-occurrence) | 0.061 [0.052, 0.070] | **-0.014 [-0.024, -0.005]** | 0.057 | 1.2% | 1% |
| Sliding window | 0.027 [0.021, 0.033] | **-0.047 [-0.060, -0.035]** | 0.022 | 0.9% | 0% |
| Likes and dislikes (Rocchio) | 0.020 [0.015, 0.026] | **-0.054 [-0.067, -0.042]** | 0.020 | 13.0% | 0% |
| Trending | 0.020 [0.015, 0.025] | **-0.055 [-0.066, -0.044]** | 0.016 | 1.0% | 0% |
| Recent interests | 0.019 [0.013, 0.025] | **-0.056 [-0.068, -0.043]** | 0.019 | 13.9% | 0% |
| Words (TF-IDF) | 0.018 [0.012, 0.024] | **-0.057 [-0.069, -0.044]** | 0.018 | 11.7% | 0% |
| Time decay | 0.017 [0.012, 0.023] | **-0.058 [-0.071, -0.046]** | 0.011 | 0.6% | 0% |
| Tags | 0.012 [0.008, 0.017] | **-0.062 [-0.075, -0.050]** | 0.012 | 7.5% | 0% |
| Factorization (SGD) | 0.012 [0.008, 0.015] | **-0.063 [-0.075, -0.052]** | 0.007 | 1.5% | 0% |
| Words, tags and category | 0.011 [0.007, 0.015] | **-0.064 [-0.076, -0.052]** | 0.011 | 13.7% | 0% |
| Meaning (embeddings) | 0.008 [0.004, 0.012] | **-0.067 [-0.079, -0.055]** | 0.009 | 6.1% | 0% |
| Contents rated alike (Item-KNN) | 0.007 [0.004, 0.011] | **-0.068 [-0.079, -0.057]** | 0.005 | 18.8% | 0% |
| Random | 0.002 [0.001, 0.004] | **-0.073 [-0.085, -0.062]** | 0.002 | 44.7% | 0% |
| Similar learners (User-KNN) | 0.002 [0.000, 0.003] | **-0.073 [-0.085, -0.062]** | 0.001 | 2.7% | 0% |
| Factorization (explicit ALS) | 0.001 [0.000, 0.002] | **-0.074 [-0.086, -0.063]** | 0.000 | 1.1% | 0% |
| Biases only | 0.000 [0.000, 0.001] | **-0.074 [-0.086, -0.063]** | 0.000 | 0.2% | 0% |

#### Predicted ratings

610 people gave 15,125 ratings in it. Lower is better.

| Algorithm | MAE | Difference with Bayesian average | RMSE | Predicted |
| --- | --- | --- | --- | --- |
| Factorization (SGD) | 0.719 [0.694, 0.745] | **-0.077 [-0.095, -0.059]** | 0.946 [0.911, 0.982] | 97% |
| Biases only | 0.724 [0.698, 0.750] | **-0.072 [-0.091, -0.053]** | 0.948 [0.914, 0.985] | 97% |
| Factorization (explicit ALS) | 0.744 [0.718, 0.775] | **-0.051 [-0.072, -0.031]** | 0.986 [0.948, 1.028] | 97% |
| Contents rated alike (Item-KNN) | 0.777 [0.751, 0.807] | -0.016 [-0.040, 0.007] | 1.039 [1.002, 1.077] | 93% |
| Similar learners (User-KNN) | 0.786 [0.760, 0.814] | -0.008 [-0.030, 0.015] | 1.032 [0.998, 1.068] | 95% |
| Bayesian average | 0.796 [0.769, 0.824] |  | 1.017 [0.980, 1.052] | 97% |

### Test: the last 15% of each person

580 people rated something 4 or more in it. The catalog had 9,742 movies.

| Algorithm | NDCG@10 | Gain | Recall@10 | Coverage | Fallback |
| --- | --- | --- | --- | --- | --- |
| Truncated SVD | 0.066 [0.056, 0.078] | **+0.012 [0.003, 0.022]** | 0.057 | 2.3% | 0% |
| Same learners (cosine, Jaccard or lift) | 0.056 [0.047, 0.066] | +0.002 [-0.010, 0.014] | 0.055 | 4.8% | 0% |
| Bayesian average | 0.055 [0.047, 0.064] | +0.000 [-0.008, 0.008] | 0.049 | 0.7% | 0% |
| Event count | 0.055 [0.045, 0.065] | +0.000 [0.000, 0.000] | 0.045 | 1.0% | 0% |
| Segment blend | 0.055 [0.045, 0.065] | +0.000 [0.000, 0.000] | 0.045 | 1.0% | 0% |
| Smoothed click rate \* | 0.055 [0.045, 0.065] | +0.000 [0.000, 0.000] | 0.045 | 1.0% | 100% |
| Popularity (unique learners) | 0.055 [0.045, 0.065] |  | 0.045 | 1.0% | 0% |
| Video signals \* | 0.055 [0.045, 0.065] | +0.000 [0.000, 0.000] | 0.045 | 1.0% | 100% |
| Weighted events | 0.055 [0.045, 0.065] | +0.000 [0.000, 0.000] | 0.045 | 1.0% | 0% |
| Used before not used (pairwise) | 0.054 [0.044, 0.064] | -0.001 [-0.005, 0.004] | 0.041 | 1.1% | 0% |
| Factorization (implicit ALS) | 0.054 [0.044, 0.064] | -0.001 [-0.010, 0.008] | 0.049 | 2.0% | 0% |
| Used or not (pointwise) | 0.053 [0.043, 0.063] | -0.002 [-0.006, 0.002] | 0.038 | 1.1% | 0% |
| Used together (co-occurrence) | 0.051 [0.042, 0.061] | -0.004 [-0.012, 0.005] | 0.041 | 1.2% | 1% |
| Sliding window | 0.030 [0.023, 0.037] | **-0.025 [-0.037, -0.013]** | 0.023 | 0.9% | 0% |
| Time decay | 0.026 [0.019, 0.034] | **-0.029 [-0.040, -0.017]** | 0.019 | 0.7% | 0% |
| Trending | 0.015 [0.011, 0.018] | **-0.040 [-0.050, -0.031]** | 0.013 | 1.0% | 0% |
| Likes and dislikes (Rocchio) | 0.013 [0.009, 0.017] | **-0.042 [-0.052, -0.031]** | 0.014 | 13.0% | 0% |
| Words (TF-IDF) | 0.012 [0.009, 0.016] | **-0.043 [-0.053, -0.032]** | 0.014 | 11.6% | 0% |
| Recent interests | 0.011 [0.008, 0.016] | **-0.043 [-0.054, -0.033]** | 0.013 | 14.0% | 0% |
| Factorization (SGD) | 0.008 [0.005, 0.012] | **-0.046 [-0.056, -0.037]** | 0.005 | 1.6% | 0% |
| Words, tags and category | 0.008 [0.004, 0.011] | **-0.047 [-0.058, -0.037]** | 0.007 | 13.7% | 0% |
| Tags | 0.006 [0.003, 0.010] | **-0.049 [-0.059, -0.038]** | 0.006 | 7.7% | 0% |
| Meaning (embeddings) | 0.005 [0.003, 0.007] | **-0.050 [-0.060, -0.040]** | 0.007 | 6.1% | 0% |
| Contents rated alike (Item-KNN) | 0.004 [0.002, 0.007] | **-0.050 [-0.061, -0.040]** | 0.004 | 19.0% | 0% |
| Similar learners (User-KNN) | 0.001 [0.000, 0.002] | **-0.054 [-0.064, -0.044]** | 0.001 | 2.6% | 0% |
| Random | 0.001 [0.000, 0.002] | **-0.054 [-0.064, -0.044]** | 0.002 | 44.8% | 0% |
| Biases only | 0.000 [0.000, 0.001] | **-0.054 [-0.064, -0.045]** | 0.000 | 0.2% | 0% |
| Factorization (explicit ALS) | 0.000 [0.000, 0.000] | **-0.055 [-0.065, -0.045]** | 0.000 | 1.1% | 0% |

#### Predicted ratings

610 people gave 14,855 ratings in it. Lower is better.

| Algorithm | MAE | Difference with Bayesian average | RMSE | Predicted |
| --- | --- | --- | --- | --- |
| Factorization (SGD) | 0.737 [0.710, 0.764] | **-0.074 [-0.094, -0.052]** | 0.968 [0.931, 1.004] | 96% |
| Biases only | 0.741 [0.714, 0.769] | **-0.070 [-0.092, -0.047]** | 0.973 [0.939, 1.011] | 96% |
| Factorization (explicit ALS) | 0.769 [0.742, 0.800] | **-0.042 [-0.063, -0.018]** | 1.014 [0.976, 1.055] | 96% |
| Contents rated alike (Item-KNN) | 0.793 [0.763, 0.825] | -0.018 [-0.044, 0.009] | 1.059 [1.017, 1.107] | 91% |
| Similar learners (User-KNN) | 0.800 [0.772, 0.829] | -0.010 [-0.034, 0.015] | 1.064 [1.025, 1.105] | 94% |
| Bayesian average | 0.811 [0.784, 0.839] |  | 1.025 [0.987, 1.064] | 96% |

## Settings compared

Split by person. The algorithms above use their default settings, which come from the examples of
the course. Here, other values are compared on the validation part. Only the best one of each
algorithm is then measured on the test part: choosing there would make it look better than it is.

### Similar learners (User-KNN)

| Validation | NDCG@10 | Gain |
| --- | --- | --- |
| similarity pearson, k 3 | 0.002 [0.000, 0.003] | **-0.073 [-0.085, -0.062]** |
| similarity pearson, k 5 | 0.001 [0.000, 0.002] | **-0.074 [-0.086, -0.062]** |
| similarity pearson, k 10 | 0.001 [0.000, 0.002] | **-0.074 [-0.086, -0.062]** |
| similarity pearson, k 20 | 0.001 [0.000, 0.002] | **-0.074 [-0.086, -0.062]** |
| similarity cosine, k 3 | 0.002 [0.001, 0.003] | **-0.073 [-0.085, -0.062]** |
| similarity cosine, k 5 | 0.001 [0.000, 0.002] | **-0.074 [-0.086, -0.063]** |
| similarity cosine, k 10 | 0.001 [0.000, 0.001] | **-0.074 [-0.086, -0.063]** |
| similarity cosine, k 20 | 0.001 [0.000, 0.001] | **-0.074 [-0.086, -0.063]** |

| Best of them, on the test part | NDCG@10 | Gain |
| --- | --- | --- |
| similarity cosine, k 3 | 0.000 [0.000, 0.001] | **-0.055 [-0.065, -0.045]** |

### Contents rated alike (Item-KNN)

| Validation | NDCG@10 | Gain |
| --- | --- | --- |
| k 3 | 0.007 [0.004, 0.011] | **-0.068 [-0.079, -0.057]** |
| k 5 | 0.004 [0.002, 0.006] | **-0.071 [-0.083, -0.060]** |
| k 10 | 0.001 [0.000, 0.002] | **-0.074 [-0.086, -0.063]** |
| k 20 | 0.001 [0.000, 0.002] | **-0.074 [-0.086, -0.063]** |

| Best of them, on the test part | NDCG@10 | Gain |
| --- | --- | --- |
| k 3 | 0.004 [0.002, 0.007] | **-0.050 [-0.061, -0.040]** |

### Used together (co-occurrence)

| Validation | NDCG@10 | Gain |
| --- | --- | --- |
| days 30 | 0.038 [0.031, 0.045] | **-0.037 [-0.050, -0.025]** |
| days 90 | 0.050 [0.042, 0.058] | **-0.024 [-0.035, -0.013]** |
| days 365 | 0.061 [0.052, 0.070] | **-0.014 [-0.024, -0.005]** |
| days 3650 | 0.068 [0.058, 0.078] | -0.007 [-0.015, 0.001] |
| days 10000 | 0.094 [0.082, 0.106] | **+0.020 [0.013, 0.026]** |

| Best of them, on the test part | NDCG@10 | Gain |
| --- | --- | --- |
| days 10000 | 0.070 [0.059, 0.081] | **+0.016 [0.009, 0.021]** |

### Same learners (cosine, Jaccard or lift)

| Validation | NDCG@10 | Gain |
| --- | --- | --- |
| similarity cosine | 0.086 [0.075, 0.098] | +0.011 [-0.001, 0.026] |
| similarity jaccard | 0.079 [0.068, 0.090] | +0.004 [-0.010, 0.019] |
| similarity lift | 0.004 [0.002, 0.006] | **-0.071 [-0.083, -0.059]** |

| Best of them, on the test part | NDCG@10 | Gain |
| --- | --- | --- |
| similarity cosine | 0.056 [0.047, 0.066] | +0.002 [-0.010, 0.014] |

### Truncated SVD

| Validation | NDCG@10 | Gain |
| --- | --- | --- |
| k 3 | 0.084 [0.072, 0.096] | +0.009 [-0.000, 0.019] |
| k 10 | 0.112 [0.098, 0.126] | **+0.037 [0.026, 0.049]** |
| k 32 | 0.105 [0.092, 0.118] | **+0.030 [0.018, 0.043]** |
| k 64 | 0.096 [0.085, 0.108] | **+0.022 [0.009, 0.035]** |
| k 128 | 0.082 [0.072, 0.093] | +0.008 [-0.007, 0.022] |

| Best of them, on the test part | NDCG@10 | Gain |
| --- | --- | --- |
| k 10 | 0.078 [0.067, 0.089] | **+0.024 [0.014, 0.034]** |

### Factorization (SGD)

| Validation | NDCG@10 | Gain |
| --- | --- | --- |
| factors 3 | 0.012 [0.008, 0.015] | **-0.063 [-0.075, -0.052]** |
| factors 32 | 0.021 [0.016, 0.026] | **-0.054 [-0.065, -0.044]** |
| factors 64 | 0.020 [0.015, 0.026] | **-0.054 [-0.066, -0.044]** |
| factors 128 | 0.019 [0.014, 0.023] | **-0.056 [-0.067, -0.045]** |

| Best of them, on the test part | NDCG@10 | Gain |
| --- | --- | --- |
| factors 32 | 0.015 [0.010, 0.020] | **-0.040 [-0.049, -0.030]** |

### Factorization (explicit ALS)

| Validation | NDCG@10 | Gain |
| --- | --- | --- |
| factors 3 | 0.001 [0.000, 0.002] | **-0.074 [-0.086, -0.063]** |
| factors 32 | 0.013 [0.010, 0.017] | **-0.061 [-0.073, -0.051]** |
| factors 64 | 0.019 [0.014, 0.023] | **-0.056 [-0.067, -0.045]** |
| factors 128 | 0.017 [0.013, 0.022] | **-0.057 [-0.069, -0.046]** |

| Best of them, on the test part | NDCG@10 | Gain |
| --- | --- | --- |
| factors 64 | 0.015 [0.011, 0.019] | **-0.040 [-0.049, -0.030]** |

### Factorization (implicit ALS)

| Validation | NDCG@10 | Gain |
| --- | --- | --- |
| factors 2 | 0.073 [0.061, 0.084] | -0.002 [-0.012, 0.008] |
| factors 10 | 0.088 [0.076, 0.099] | **+0.013 [0.001, 0.025]** |
| factors 32 | 0.083 [0.072, 0.093] | +0.008 [-0.005, 0.021] |
| factors 32, alpha 1 | 0.094 [0.082, 0.107] | **+0.020 [0.009, 0.032]** |
| factors 64 | 0.086 [0.076, 0.097] | +0.012 [-0.002, 0.025] |
| factors 128 | 0.072 [0.062, 0.083] | -0.003 [-0.017, 0.011] |

| Best of them, on the test part | NDCG@10 | Gain |
| --- | --- | --- |
| factors 32, alpha 1 | 0.070 [0.059, 0.079] | **+0.015 [0.003, 0.026]** |

### Used or not (pointwise)

| Validation | NDCG@10 | Gain |
| --- | --- | --- |
| factors 8 | 0.073 [0.062, 0.085] | -0.001 [-0.006, 0.003] |
| factors 32 | 0.079 [0.069, 0.089] | +0.005 [-0.007, 0.016] |
| factors 32, contrasts 4 | 0.080 [0.069, 0.091] | +0.006 [-0.005, 0.016] |
| factors 64 | 0.081 [0.070, 0.091] | +0.006 [-0.005, 0.018] |

| Best of them, on the test part | NDCG@10 | Gain |
| --- | --- | --- |
| factors 64 | 0.069 [0.058, 0.080] | **+0.014 [0.004, 0.023]** |

### Used before not used (pairwise)

| Validation | NDCG@10 | Gain |
| --- | --- | --- |
| loss logistic, factors 8 | 0.074 [0.063, 0.086] | -0.000 [-0.004, 0.004] |
| loss logistic, factors 32 | 0.082 [0.071, 0.093] | +0.007 [-0.004, 0.020] |
| loss logistic, factors 64 | 0.078 [0.067, 0.087] | +0.003 [-0.010, 0.015] |
| loss hinge, factors 8 | 0.068 [0.058, 0.078] | **-0.007 [-0.013, -0.001]** |
| loss hinge, factors 32 | 0.072 [0.062, 0.082] | -0.003 [-0.014, 0.007] |
| loss hinge, factors 64 | 0.066 [0.057, 0.076] | -0.008 [-0.021, 0.004] |
| factors 32, regularization 0.05 | 0.072 [0.062, 0.083] | -0.002 [-0.011, 0.006] |

| Best of them, on the test part | NDCG@10 | Gain |
| --- | --- | --- |
| loss logistic, factors 32 | 0.065 [0.053, 0.076] | +0.010 [-0.001, 0.020] |

## How to read it

- The same lists, options and metrics as on the platform (`services/evaluation.py`), with the
  default settings of every algorithm, except in "Settings compared".
- **Gain** is the difference with Popularity on the same people, with its 95% interval. In bold:
  the interval excludes 0. With this many comparisons, one or two can do so by luck.
- **Known people** rated something before the training ended. The others are new: an algorithm
  knows nothing about them, and Popularity completes or makes their list.
  **Below 30 known people, these columns only give a hint.**
- **Fallback** is the share of lists completed by Popularity. An algorithm marked \* gave no
  suggestion at all: MovieLens lacks what it needs (clicks, plays), or too little happened in its
  time window. Its line is Popularity's, and says nothing about it.
- **Predicted ratings:** only the algorithms that predict a rating, compared with the ratings
  given in the part. MAE is the average distance between the two, RMSE counts large mistakes
  more. Both are calculated for each person, then averaged: each person counts the same. A rating
  that cannot be predicted is left out; **Predicted** says how many were, on average for each
  person. The difference is calculated on the people for whom both algorithms predicted
  something. In bold: the interval excludes 0; below 0 is better.
- Relevant means rated 4 or more. A rating counts as opening the movie. Genres are the tags, and the
  first one is the category. There are no topics, dislikes, favorites nor watching time.
- A movie is in the catalog from the year after its release, or from its first rating.

## Source

F. Maxwell Harper and Joseph A. Konstan. 2015. The MovieLens Datasets: History and Context. ACM
Transactions on Interactive Intelligent Systems 5, 4: 19:1-19:19. https://doi.org/10.1145/2827872

GroupLens calls this version a development dataset: it can change, and is not meant for published
research. The fingerprint above tells which one was used. The University of Minnesota and GroupLens
do not endorse these results.
