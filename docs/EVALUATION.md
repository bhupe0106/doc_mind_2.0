# Retrieval evaluation

The benchmark asks one question: **does the retrieval stack put the right passage in
front of the model?** It scores three configurations against labelled evidence spans
using the real parser, chunker, embedder and vector store — not a mock search.

Reports are written to `evaluation/reports/`; the latest run is
`benchmark_20261209T154714Z.{json,md}`.

## Dataset

`evaluation/questions.jsonl` contains **56 labelled questions** over the three bundled
documents in `docs/sample_documents/`:

| Document | Questions |
| --- | --- |
| `Q3_Financial_Report.pdf` | 20 |
| `Vendor_Agreement.pdf` | 18 |
| `Product_Roadmap.pdf` | 18 |
| **Total** | **56** |

Each row carries:

```json
{
  "id": "fin-01",
  "question": "What was total revenue in the third quarter of fiscal year 2026?",
  "document": "Q3_Financial_Report.pdf",
  "page": 1,
  "evidence": "$4.82 million",
  "answer": "Total revenue was $4.82 million."
}
```

`evidence` is the span used to identify the gold chunk (whitespace-normalised,
case-insensitive containment). If no chunk contains the span, the resolver falls back to
a document + page match. The questions were written against the documents, not generated
from retrieval output.

The corpus is intentionally small (3 documents, 9 chunks in this run). That makes recall
easy to saturate; MRR and top-1 page accuracy are the discriminating metrics.

## Strategies

| Name | What runs |
| --- | --- |
| `dense` | Cosine similarity over dense embeddings only. |
| `hybrid` | Dense + BM25 sparse, fused with Reciprocal Rank Fusion (`k=60`), no rerank. |
| `hybrid_rerank` | Hybrid candidates re-scored by the configured reranker, truncated to `eval_k`. |

Default benchmark settings: `top_k=20`, `eval_k=5`, `EMBEDDING_BACKEND=auto`
(`BAAI/bge-small-en-v1.5`, 384-d) and `RERANKER_BACKEND=lexical`. The default run is
fully offline once the model is cached. `--embedding hash` and `--reranker cross-encoder`
switch the backends explicitly.

## Metrics

- **Recall@k** — share of questions whose gold chunk appears in the top `k` results.
- **MRR@k** — mean reciprocal rank of the first gold chunk (`1/rank`, `0` if absent).
- **Top-1 page accuracy** — share of questions whose first result matches the labelled
  document and page.
- **Avg latency** — mean wall-clock retrieval time per question for that strategy.

## Results

Run `20261209T154714Z` (56 questions, 3 documents, 9 chunks, bge-small 384-d, lexical
reranker, `top_k=20`, `eval_k=5`):

| Strategy | Recall@5 | MRR@5 | Top-1 page accuracy | Avg latency |
| --- | --- | --- | --- | --- |
| dense | 1.000 | 0.828 | 0.696 | 27.4 ms |
| hybrid (RRF) | 1.000 | 0.929 | 0.857 | 32.0 ms |
| hybrid + rerank | 1.000 | 0.973 | 0.946 | 36.2 ms |

These numbers are produced by the run above and are not estimates.

### Interpretation

- **Recall@5 saturates** because each document has only three chunks; almost any
  reasonable candidate set reaches `1.000`. It is reported for completeness, not as
  evidence of difficulty.
- **Fusion helps ranking.** Hybrid raises MRR from `0.828` to `0.929`: the sparse signal
  promotes chunks that dense similarity ranks lower, and RRF rewards agreement.
- **Reranking helps most at the top.** Going from hybrid to hybrid + rerank raises MRR to
  `0.973` and top-1 page accuracy from `0.857` to `0.946`, at a cost of roughly 4 ms per
  query in this corpus.
- **Latency is local and small-corpus.** The absolute milliseconds will differ on other
  hardware and larger collections; the useful signal is the relative cost of each stage.

## Reproduce

From the repository root, with the virtual environment installed:

```bash
# default: bge-small embeddings + lexical reranker (offline after first model load)
.venv/Scripts/python.exe evaluation/benchmark.py

# deterministic hash embeddings, no model download
.venv/Scripts/python.exe evaluation/benchmark.py --embedding hash --reranker lexical

# cross-encoder reranker when sentence-transformers models are available
.venv/Scripts/python.exe evaluation/benchmark.py --reranker cross-encoder

# custom cut-offs
.venv/Scripts/python.exe evaluation/benchmark.py --top-k 20 --eval-k 10
```

The script creates a throwaway database at `data/eval/benchmark.db`, indexes the sample
PDFs through the real ingestion path, runs every question through all three strategies,
and writes a timestamped Markdown and JSON report under `evaluation/reports/`. It exits
non-zero if the dataset is missing.

> On Windows PowerShell, the model stack may print progress/warning text to stderr;
> PowerShell can label that as `NativeCommandError`. Confirm the report files and the
> script's own output instead of treating stderr as a failed run.

## What this does not measure

- **Answer quality or faithfulness.** The benchmark scores retrieval, not generation.
  Human review or a RAGAS-style judging pass would be a separate evaluation; this
  checkout does not fabricate those scores.
- **Large-corpus behaviour.** With 9 chunks, recall cannot reveal recall@k saturation or
  index-scale latency. Re-run on a representative corpus before making capacity claims.
- **Cross-encoder gains.** The default report uses the lexical reranker because it is
  deterministic and available offline. Run `--reranker cross-encoder` to measure the
  cross-encoder on your hardware.
- **OCR and table fidelity.** The sample PDFs are text-native; scanned documents and
  complex tables need a separate parsing evaluation.

## Files

| Path | Purpose |
| --- | --- |
| `evaluation/questions.jsonl` | Labelled questions (document, page, evidence). |
| `evaluation/benchmark.py` | Harness: index, search, score, render reports. |
| `evaluation/reports/benchmark_*.md` | Human-readable report per run. |
| `evaluation/reports/benchmark_*.json` | Per-question results and aggregates. |
| `docs/sample_documents/*.pdf` | The three source documents. |
