# Evaluation

Every number here comes from `uv run verity-eval`, and the complete output is in
[`backend/evaluation/results/report.md`](backend/evaluation/results/report.md). The script indexes the
corpus with the real pipeline as a temporary organisation, asks every question, writes the report
and removes its data.

## Dataset

`backend/evaluation/` holds 14 invented company documents and 80 questions.

| Kind | Tests |
| --- | --- |
| direct | Words close to the document |
| paraphrase | Hardly any shared words |
| keyword | Exact codes, such as `HX-3307` |
| distractor | Similar documents that answer wrongly: another country, an archived version |
| multi | Evidence in more than one place |
| unanswerable | Plausible, but the answer is in no document |

Relevance is marked by *quoting the evidence*, not by passage id. A passage counts when it holds more
than half of the quote. That is what makes different chunk sizes comparable.

Settings were tuned on the *development* questions. The *holdout* questions were written afterwards
and used only to report.

## Search

| Configuration | MRR | Development | Holdout | Recall@5 | Median ms |
| --- | --- | --- | --- | --- | --- |
| Full-text only | 0.588 | 0.609 | 0.545 | 0.712 | 26 |
| Semantic only | 0.892 | 0.933 | 0.811 | 0.985 | 21 |
| Hybrid, equal weights | 0.792 | 0.819 | 0.740 | 0.909 | 34 |
| Hybrid, default weights | 0.867 | 0.913 | 0.777 | 0.924 | 36 |
| **Hybrid + sentence reranker** (default) | **0.949** | **0.973** | **0.902** | **0.985** | 311 |
| Hybrid + cross-encoder | 0.912 | 0.945 | 0.845 | 0.985 | 370 |

What this shows:

1. **Hybrid search is not better by itself.** With equal weights it loses 0.10 MRR against plain
   vectors. Most questions paraphrase their document, and there full-text search mostly adds noise.
2. **It is needed all the same.** For exact codes, MRR is 0.750 with vectors and 1.000 with any
   hybrid. An assistant that misses `HX-3307` is not usable by a service team.
3. **Reranking brings the gain.** It corrects the noise and keeps the codes. It also takes nine tenths
   of the search time.
4. **The simple reranker beat the cross-encoder here.** It scores a passage by its best single
   sentence, which suits short facts in policy documents. On longer, argued text the cross-encoder may
   well win. `RAG__RERANKER=cross_encoder` switches.

## Chunk size

| Strategy, tokens | Passages | MRR |
| --- | --- | --- |
| Recursive, 60 | 123 | 0.886 |
| Recursive, 100 | 100 | 0.919 |
| **Recursive, 200** (default) | 92 | **0.949** |
| Fixed, 60 | 123 | 0.912 |
| Fixed, 200 | 92 | 0.944 |

Sections in these documents are short, so 200 tokens usually means one whole section. Larger sizes are
not offered with the local model, because it reads no more than 256 word pieces and would silently
ignore the rest.

## When to refuse

| Threshold | Answerable kept | Unanswerable stopped before the model |
| --- | --- | --- |
| 0.25 (default) | 98.5% | 7.1% |
| 0.30 | 95.5% | 28.6% |
| 0.40 | 84.8% | 57.1% |

No threshold separates the two. The unanswerable questions were written to be close to the documents,
and "how many days of paternity leave" is similar to the leave policy whether or not it is covered.
The threshold therefore only stops questions that are off topic, and the model is told to refuse the
rest. How well it does that is the most important number still missing, see below.

## Answers

| Metric | How it is computed without a model | Result |
| --- | --- | --- |
| Faithfulness | Share of statements whose key terms are in the passages | 1.000 |
| Answer relevance | Similarity of answer and question | 0.549 |
| Context relevance | Share of passages that hold evidence | 0.233 |
| Citation correctness | Share of citations that point at evidence | 0.669 |
| Key facts found | Expected facts present in the answer | 84.1% |

**These describe quote mode, not a language model.** No API key was available when this was written, so
the answers are sentences copied from the passages. Faithfulness is perfect by construction and means
nothing. The remaining numbers are a floor that a model should beat. To measure one:

```bash
LLM_PROVIDER=openai OPENAI_API_KEY=... uv run verity-eval --judge model
```

`--judge model` grades with a model and structured output instead of word overlap. Watch "Unanswerable
questions refused": with a threshold alone it is 7%.

### Free models in Ollama: Qwen 3.5

Measured on 2026-12-31 (4-bit, reasoning off, 8,192 tokens of context, one run each) on four processor
cores without a graphics processor. Judge: word overlap, because a model of this size is a poor grader.

| Metric | `qwen3.5:4b` | `qwen3.5:9b` |
| --- | --- | --- |
| Answerable questions answered with a valid citation | 93.9% (62 of 66) | 97.0% (64 of 66) |
| Unanswerable questions refused | 85.7% (12 of 14) | 85.7% (12 of 14) |
| Citation correctness | 0.835 | 0.871 |
| Key facts found | 92.4% | 94.7% |
| Faithfulness by word overlap | 0.703 | 0.808 |

- The two unanswerable questions that `9b` did not refuse are a limit of the metric. It does say that the
  passages lack the answer, and cites related facts next to that. The answers of `4b` were not kept, so
  the same cannot be said of it.
- `9b` misses two facts: who talks to customers, and one decision of the directors.
- Of the five `4b` answers marked as missing a fact, three say the right thing in other words (`£2,500` for
  "2,500 pounds"). One leads with the wrong hotel limit, and one leaves out who talks to customers.
- Word overlap counts paraphrase as unsupported, so 0.703 is not comparable with a model's grade.

### The models of the public demo: gpt-oss on Groq

Measured on 2026-12-31 on Groq's free plan, one run each, same judge.

| Metric | gpt-oss-120b (first) | gpt-oss-20b (reserve) |
| --- | --- | --- |
| Answerable questions answered with a valid citation | 98.5% (65 of 66) | 84.8% (56 of 66) |
| Unanswerable questions refused | 100% (14 of 14) | 100% (14 of 14) |
| Citation correctness | 0.962 | 0.811 |
| Key facts found, by exact wording | 75.0% | 78.8% |
| Faithfulness by word overlap | 0.664 | 0.765 |

- **The first run failed, and that changed the code.** Both models often cite as `【1】` instead of `[1]`.
  Verity did not recognise it, so only 18 of 66 answers of the larger model counted. It now rewrites these
  marks. The numbers above are the same saved answers, scored again after the change.
- The key facts look worse than they are. All 17 answers of the larger model marked as missing one were
  read: 16 have the fact in other words, such as `£500` for "500 pounds". One leaves out who posts to
  the status page.
- The smaller model often leaves out the citation, and Verity then labels the answer as unsupported.
- A question used about 1,860 tokens to read and 140 to write on average.

Context relevance looks low because six passages are retrieved and most questions need one. That is a
deliberate trade: a spare passage costs some tokens, a missing one costs the answer.

## Limits

- 80 questions on 14 short documents. One question is worth 0.015 MRR, so differences below about 0.03
  are noise.
- One author wrote the documents, the questions and the system. Real questions are messier.
- Everything is in English.
- Timings come from a small shared machine. Compare them with each other only.

Before a real rollout, collect questions from actual users, mark the evidence and run this again. The
format is one JSON object per line in `questions.jsonl`, and `--dataset` accepts another directory.
