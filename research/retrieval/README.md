# Spanish retrieval baseline

[Twenty paraphrased passages](plata.json) link to six public Banco Plata pages captured on 2026-12-14. They are a small development snapshot. Verify current terms before any customer use. We wrote [24 questions and relevance labels](queries.json) against this snapshot before scoring. The last four questions require two passages each. No τ-bench material was used.

## Results

| Search | Hit@1 | Recall@3 | MRR@5 |
| --- | ---: | ---: | ---: |
| BM25 | 75.00% | 85.42% | 0.8056 |
| Dense | 66.67% | 89.58% | 0.7792 |
| Hybrid | 87.50% | 87.50% | 0.9042 |

[Ranked passage IDs by query](results.json) show the first five hits or fewer. We average each metric across questions. Hit@1 counts a relevant first result. Recall@3 measures the fraction of required passages in the first three. MRR@5 uses the reciprocal of the first relevant rank, with zero for a miss.

Hybrid placed a relevant passage first 21 times. It missed the stolen-card passage entirely in the top five for question 15. The international installments question ranked the right passage fifth. Both multi-part questions 23 and 24 missed one required passage in the top three. Dense had the highest recall at three. One query can shift Hit@1 by 4.17 percentage points. This sample is too small to establish a general winner.

## Reproduce

Use a POSIX environment with Go 1.25+, Python 3.12 and network access for dependencies and the initial model download. Start at the repository root.

```sh
python3.12 -m venv /tmp/banking-retrieval
. /tmp/banking-retrieval/bin/activate
cd research/retrieval
python -m pip install -r requirements.txt
python -m unittest
python encode.py /tmp/vectors.json
python evaluate.py /tmp/vectors.json /tmp/results.json
diff -u results.json /tmp/results.json
```

The encoder checks the pinned multilingual MiniLM-L12-v2 tokenizer and quantized ONNX weights against SHA-256 digests. It mean-pools and normalizes one input at a time on CPU. Regenerate vectors after changing passages or queries. CPU differences can affect close scores.

The evaluator builds the Go service, generates a temporary gRPC client and starts one server per mode on loopback. A local embeddings fixture serves vectors by exact input text. A scripted Responses fixture requests one search per fresh conversation with the original question. Only the evaluator uses labels. Hybrid adds reciprocal ranks with constant 60 over the first ten candidates from each method.

This isolates retrieval quality. Tool selection, reformulation, answer quality, live model cost and Pass⁴ remain unmeasured.
