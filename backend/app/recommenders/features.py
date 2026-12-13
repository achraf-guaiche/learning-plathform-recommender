"""Contents as vectors (chapter 3 of the course). Each row has length 1, or is empty.

The product of two rows is then their cosine. An empty row resembles nothing: its cosine has no
meaning, and is never shown as a score.
"""

from collections.abc import Sequence
from typing import Any

import numpy as np
from pydantic import Field
from scipy.sparse import csr_array, hstack

from app.recommenders.base import Params
from app.recommenders.dataset import Item


class TextParams(Params):
    ngram_max: int = Field(
        2, ge=1, le=3, description="Longest group of words: 2 also compares pairs of words."
    )
    min_df: int = Field(1, ge=1, le=100, description="Ignore words found in fewer contents.")
    strip_accents: bool = Field(True, description="Read é like e.")
    sublinear_tf: bool = Field(False, description="Repeating a word counts less and less.")


class BlockParams(TextParams):
    text: float = Field(0.5, ge=0, le=1, description="Weight of the title and description.")
    tags: float = Field(0.3, ge=0, le=1, description="Weight of the tags.")
    category: float = Field(0.2, ge=0, le=1, description="Weight of the category.")


def normalize(matrix: Any) -> csr_array:
    """Each row divided by its length."""
    rows = csr_array(matrix, dtype=np.float64)
    lengths = np.sqrt(np.asarray(rows.multiply(rows).sum(axis=1)).ravel())
    repeated = np.repeat(np.where(lengths > 0, lengths, 1), np.diff(rows.indptr))
    return csr_array((rows.data / repeated, rows.indices, rows.indptr), shape=rows.shape)


def multi_hot(values: Sequence[Sequence[str]], vocabulary: Sequence[str]) -> csr_array:
    """1 for each value of the row. No order between values is invented."""
    position = {value: i for i, value in enumerate(vocabulary)}
    pairs = [(i, position[v]) for i, row in enumerate(values) for v in row if v in position]
    rows, columns = [i for i, _ in pairs], [j for _, j in pairs]
    shape = (len(values), len(vocabulary))
    return normalize(csr_array((np.ones(len(pairs)), (rows, columns)), shape=shape))


def tag_term(tag: str) -> str:
    """One word: "web development" and "personal development" have nothing in common."""
    return tag.replace("-", "_")


def topic_text(tag: str) -> str:
    """A topic as a request: the tag itself, or its words in a title or description."""
    return f"{tag_term(tag)} . {tag.replace('-', ' ')}"


def item_text(item: Item) -> str:
    """With the tags, so that the topics chosen by a learner have words in common with it.

    Not the transcript: many contents have none, and a long one would hide the description.
    """
    return " . ".join([item.title, item.description, *(tag_term(tag) for tag in item.tags)])


def tf_idf(
    texts: Sequence[str], params: TextParams, others: Sequence[str] = ()
) -> tuple[csr_array, csr_array]:
    """The texts, then others read with the same words. idf = ln((N + 1) / (df + 1)) + 1."""
    # Here, and not above: loading this library takes time, and most processes never need it.
    from sklearn.feature_extraction.text import TfidfVectorizer

    vectorizer = TfidfVectorizer(
        ngram_range=(1, params.ngram_max),
        min_df=params.min_df,
        strip_accents="unicode" if params.strip_accents else None,
        sublinear_tf=params.sublinear_tf,
    )
    nothing = csr_array((len(texts), 0)), csr_array((len(others), 0))
    analyze = vectorizer.build_analyzer()
    if params.min_df > len(texts) or not any(analyze(text) for text in texts):
        return nothing
    try:
        rows = vectorizer.fit_transform(texts)
    except ValueError as exc:
        if "no terms remain" not in str(exc):
            raise
        return nothing  # every word is too rare
    if not others:
        return csr_array(rows), csr_array((0, rows.shape[1]))
    return csr_array(rows), csr_array(vectorizer.transform(others))


def join(blocks: Sequence[tuple[float, csr_array]]) -> csr_array:
    """The product of two rows becomes the weighted sum of the products of each block.

    Hence the square roots: with the weights themselves, they would count squared.
    """
    return csr_array(hstack([block * np.sqrt(weight) for weight, block in blocks], format="csr"))


def compact(items: csr_array, topics: csr_array) -> tuple[csr_array, csr_array]:
    """The same products between all rows, with far fewer columns.

    Most groups of words are in one content only: they give it its length, and nothing to compare.
    Those of a content become one column, as long as all of them together.
    """
    used = np.bincount(items.indices, minlength=items.shape[1])
    asked = np.bincount(topics.indices, minlength=items.shape[1])
    kept = (used > 1) | (asked > 0)
    alone = csr_array(items[:, ~kept])
    lengths = np.sqrt(np.asarray(alone.multiply(alone).sum(axis=1)).ravel())
    rows = np.flatnonzero(lengths)
    own = csr_array((lengths[rows], (rows, np.arange(len(rows)))), shape=(len(lengths), len(rows)))
    return (
        csr_array(hstack([items[:, kept], own], format="csr")),
        csr_array(hstack([topics[:, kept], csr_array((topics.shape[0], len(rows)))], format="csr")),
    )


def blocks(
    items: Sequence[Item], params: BlockParams, topics: Sequence[str] = ()
) -> tuple[csr_array, csr_array]:
    """Text, tags and category of each item, then the same space for topics."""
    total = params.text + params.tags + params.category
    tags = sorted({tag for item in items for tag in item.tags})
    categories = sorted({item.category for item in items})
    text, topic_texts = tf_idf(
        [item_text(i) for i in items], params, [topic_text(t) for t in topics]
    )
    item_tags = multi_hot([item.tags for item in items], tags)
    topic_tags = multi_hot([(topic,) for topic in topics], tags)
    item_category = multi_hot([(item.category,) for item in items], categories)
    no_category = csr_array((len(topics), len(categories)))

    def together(*parts: csr_array) -> csr_array:
        weights = (params.text / total, params.tags / total, params.category / total)
        return join(list(zip(weights, parts, strict=True)))

    return (
        together(text, item_tags, item_category),
        together(topic_texts, topic_tags, no_category),
    )
