# Example corpora

Fictional Czech documents under CC0-1.0, with no customer data. `demo` is an accessories shop (shipping, payments, warranty, repairs, stock) and `atelier` a bike rental and workshop (rental, safety, trips, photo workshop). Their rules differ on purpose, so the two knowledge bases can be checked for isolation.

Each tenant lists its documents in `sources.json` (see [sources](../docs/sources.md)). `fixtures/article.html` is used by tests to exercise the URL import offline. The evaluation questions and evidence for these documents are in `python-rag/evals/`.
