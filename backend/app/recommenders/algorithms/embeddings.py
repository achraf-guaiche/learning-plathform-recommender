"""Sentence embeddings (chapter 3 of the course): contents that mean the same, without the same
words or the same language.

https://recsys-theta.vercel.app/Chapitre_3_Recommandation_Contenu.html
"""

from scipy.sparse import csr_array

from app.recommenders import encoder
from app.recommenders.algorithms.content_based import ContentBased, Threshold, liked
from app.recommenders.dataset import Dataset, Item
from app.recommenders.registry import register


def sentence(item: Item) -> str:
    """Without the tags: they are codes, and the model reads sentences."""
    return f"{item.title}. {item.description}".strip()


@register
class Embeddings(ContentBased):
    name = "embeddings"
    label = "Meaning (embeddings)"
    description = "Contents that mean the same as those the learner liked, in any language."
    params_model = Threshold

    def space(
        self, data: Dataset, topics: list[str], params: Threshold
    ) -> tuple[csr_array, csr_array]:
        texts = [sentence(item) for item in data.items]
        found = encoder.vectors([*texts, *(topic.replace("-", " ") for topic in topics)])
        return csr_array(found[: len(texts)]), csr_array(found[len(texts) :])

    def weigh(self, data: Dataset, params: Threshold) -> csr_array:
        return liked(data, params.min_rating)
