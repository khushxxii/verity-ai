"""Query preprocessing: cleaning, and making follow-up questions searchable."""

import re
import unicodedata

from verity.llm.base import AnswerGenerator, Turn, Usage
from verity.text import key_terms

_REFERS_BACK = re.compile(
    r"\b(it|its|that|this|these|those|they|them|their|he|she|his|her|there|same|above)\b"
    r"|^(and|but|so|what about|how about|why|ok|okay)\b",
    re.IGNORECASE,
)


def normalise_question(question: str) -> str:
    question = unicodedata.normalize("NFC", question)
    question = "".join(c for c in question if c in "\n\t" or unicodedata.category(c)[0] != "C")
    return " ".join(question.split())


def refers_to_history(question: str) -> bool:
    return bool(_REFERS_BACK.search(question)) or len(key_terms(question)) <= 2


def search_query(
    question: str, history: list[Turn], generator: AnswerGenerator, usage: Usage
) -> str:
    """The text to search for. Only a follow-up that leans on earlier turns is changed."""
    if not history or not refers_to_history(question):
        return question
    rewritten = generator.standalone_question(question, history, usage)
    # Without a model, the previous question usually supplies the missing subject.
    return rewritten or f"{history[-1].question} {question}"
