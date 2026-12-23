import json
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, model_validator

DEFAULT_DATASET = Path(__file__).parents[3] / "evaluation"


class Evidence(BaseModel):
    document: str
    # An exact sentence from the document. Relevance is judged by whether a chunk holds it, so
    # the labels stay valid when chunking changes.
    quote: str


class Question(BaseModel):
    id: str
    kind: Literal["direct", "paraphrase", "keyword", "distractor", "multi", "unanswerable"]
    # Settings were chosen on the development questions. The holdout questions were written
    # afterwards and are only for reporting.
    split: Literal["development", "holdout"]
    question: str
    expected_answer: str
    # Strings a correct answer has to contain.
    key_facts: list[str]
    evidence: list[Evidence]

    @property
    def answerable(self) -> bool:
        return self.kind != "unanswerable"

    @model_validator(mode="after")
    def labels_match_kind(self) -> Self:
        if self.answerable != bool(self.evidence):
            raise ValueError(f"{self.id}: evidence is required exactly for answerable questions")
        return self


class Dataset(BaseModel):
    documents: dict[str, bytes]
    questions: list[Question]


def load_dataset(directory: Path = DEFAULT_DATASET) -> Dataset:
    documents = {path.name: path.read_bytes() for path in sorted((directory / "corpus").iterdir())}
    lines = (directory / "questions.jsonl").read_text(encoding="utf-8").splitlines()
    questions = [Question.model_validate(json.loads(line)) for line in lines if line.strip()]
    for question in questions:
        for evidence in question.evidence:
            if evidence.quote not in documents[evidence.document].decode():
                raise ValueError(f"{question.id}: quote not found in {evidence.document}")
    return Dataset(documents=documents, questions=questions)
