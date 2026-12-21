# Evaluation

`python-rag/evals/dataset.json` has 80 Czech questions over the two demo corpora: 50 development (40 answerable, 10 unanswerable) and 30 holdout (20 answerable, 10 unanswerable). Holdout questions use sources that no development question uses. `adversarial.json` lists offline isolation cases, such as foreign chunk ids from the provider, checked by the tests.

Each answerable case has a reference answer and the exact evidence: source id, source version, section and PDF page. `frozen.json` is the chunked corpus, `mapping.json` maps each evidence quote to the chunk ids that cover it, and both are bound to the dataset and corpus hashes.

## Commands

From `python-rag`:

```sh
uv run rag-eval validate                      # dataset, evidence and mapping integrity
uv run rag-eval freeze                        # rebuild frozen.json and mapping.json after changing sources or chunking
uv run rag-eval stub --output ../var/stub.json   # run the harness with a stub, no providers
```

To try other chunk sizes without touching the frozen files: `rag-eval freeze --chunk-size 300 --chunk-overlap 30 --output ../var/chunks-300.json`.

A live run uses the real service against indexed generations, with the call count capped:

```sh
uv run rag-eval run --split development --top-k 5 --mode dense \
  --namespace '<deployment>:demo:<generation>' --namespace '<deployment>:atelier:<generation>' \
  --provider-call-budget 150 --output ../var/dense-development.json
```

`--mode` accepts all three retrieval modes. The budget counts embedding, query, rewrite, generation and rerank calls. The holdout split needs `--holdout-final`; use it only after settings are chosen on development.