import argparse
import asyncio
import json
import os
import socket
import sys
from pathlib import Path

from evals.harness import live_runner, run_evaluation, stub_runner
from evals.mapping import build_mapping, corpus_version, validate_mapping
from evals.models import Dataset, EvaluationError, FrozenCorpus, Mapping

DATA = Path(__file__).resolve().parent


def parser():
    result = argparse.ArgumentParser(description="Evaluate retrieval and answers on the Czech question set.")
    result.add_argument("command", choices=["validate", "freeze", "stub", "run"])
    result.add_argument("--data", type=Path, default=DATA)
    result.add_argument("--source-root", type=Path, default=DATA.parents[1] / "examples")
    result.add_argument("--output", type=Path)
    result.add_argument("--split", choices=["development", "holdout"], default="development")
    result.add_argument("--top-k", type=int, default=5)
    result.add_argument("--mode", choices=["dense", "dense_rerank", "hybrid_rerank"], default="dense")
    result.add_argument("--chunk-size", type=int, help="Freeze with this chunk size; requires --output")
    result.add_argument("--chunk-overlap", type=int, help="Freeze with this chunk size; requires --output")
    result.add_argument("--frozen", type=Path, help="Frozen corpus file; default <data>/frozen.json")
    result.add_argument("--mapping", type=Path, help="Mapping file; default <data>/mapping.json")
    result.add_argument("--namespace", action="append", default=[])
    result.add_argument("--provider-call-budget", type=int)
    result.add_argument("--holdout-final", action="store_true", help="Run the holdout split; use only for the final measurement")
    return result


def deny_network():
    def denied(*_args, **_kwargs):
        raise EvaluationError("Network forbidden in offline evaluation")
    socket.socket.connect = denied
    socket.create_connection = denied


async def freeze(args, dataset):
    os.environ.update({"OPENAI_API_KEY": "offline-evaluation", "PINECONE_API_KEY": "offline-evaluation",
                       "INDEX_NAME": "offline-evaluation", "RAG_SERVICE_TOKEN": "offline-evaluation"})
    from app.config import settings
    from app.services.source_chunking import SourceChunker
    from app.services.source_import import prepare_sources

    if corpus_version(args.source_root) != dataset.corpus_version:
        raise EvaluationError("Corpus changed; revise exact evidence and dataset corpus version first")
    chunk_size = args.chunk_size if args.chunk_size is not None else settings.chunk_size
    chunk_overlap = args.chunk_overlap if args.chunk_overlap is not None else settings.chunk_overlap
    if not 32 <= chunk_size <= 4096 or not 0 <= chunk_overlap <= min(1024, chunk_size - 1):
        raise EvaluationError("Invalid chunk-size/chunk-overlap token budget")
    chunker = SourceChunker(model=settings.embedding_model, max_tokens=chunk_size, overlap_tokens=chunk_overlap)
    snapshots = {}
    for tenant in ("demo", "atelier"):
        snapshots[tenant] = await prepare_sources(tenant, source_root=args.source_root.resolve(),
                                                   data_dir=Path(settings.tenant_data_dir).resolve(), chunker=chunker)
    corpus = FrozenCorpus(schema_version=1, corpus_version=dataset.corpus_version, embedding_model=settings.embedding_model,
                          embedding_dimensions=settings.embedding_dimensions, chunk_size=chunk_size,
                          chunk_overlap=chunk_overlap, snapshots=snapshots)
    mapping = build_mapping(dataset, corpus)
    frozen_path = args.output or args.data / "frozen.json"
    mapping_path = args.output.with_suffix(".mapping.json") if args.output else args.data / "mapping.json"
    if frozen_path == mapping_path:
        raise EvaluationError("Candidate output name must differ from its .mapping.json sibling")
    if args.chunk_size is not None or args.chunk_overlap is not None:
        defaults = {(args.data / "frozen.json").resolve(), (args.data / "mapping.json").resolve()}
        if frozen_path.resolve() in defaults or mapping_path.resolve() in defaults:
            raise EvaluationError("Chunking candidates must preserve the default frozen corpus and mapping")
    frozen_path.write_text(corpus.model_dump_json(indent=2) + "\n", encoding="utf-8")
    mapping_path.write_text(mapping.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return {"status": "FROZEN_OFFLINE", "cases": len(dataset.cases), "corpus_version": dataset.corpus_version,
            "frozen": str(frozen_path), "mapping": str(mapping_path),
            "chunk_size": chunk_size, "chunk_overlap": chunk_overlap}


async def run(args):
    if not 1 <= args.top_k <= 40:
        raise EvaluationError("top-k must be between 1 and 40")
    if args.chunk_size is not None or args.chunk_overlap is not None:
        if args.command != "freeze" or args.output is None:
            raise EvaluationError("Chunking candidates require freeze with an explicit --output")
    if args.command != "run":
        deny_network()
    elif not args.namespace or args.provider_call_budget is None or args.provider_call_budget < 1:
        raise EvaluationError("Live run requires --namespace and --provider-call-budget")
    if args.command == "run" and args.split == "holdout" and not args.holdout_final:
        raise EvaluationError("Holdout requires --holdout-final")
    dataset = Dataset.model_validate_json((args.data / "dataset.json").read_bytes())
    if args.command == "freeze":
        return await freeze(args, dataset)
    corpus = FrozenCorpus.model_validate_json((args.frozen or args.data / "frozen.json").read_bytes())
    mapping = Mapping.model_validate_json((args.mapping or args.data / "mapping.json").read_bytes())
    validate_mapping(dataset, corpus, mapping)
    if corpus_version(args.source_root) != dataset.corpus_version:
        raise EvaluationError("Current public sources differ from the frozen corpus")
    if args.command == "validate":
        return {"status": "VALID", "cases": len(dataset.cases), "corpus_version": dataset.corpus_version}
    if args.output is None:
        raise EvaluationError("Evaluation results require an explicit output file")
    if args.command == "stub":
        runner, versions = stub_runner(corpus, args.top_k), {"models": "NONE: offline stub", "prompt": "NONE: offline stub",
                                                          "retrieval_config": {"mode": args.mode}}
    else:
        runner, versions = await live_runner(corpus, k=args.top_k, namespaces=args.namespace,
                                              call_budget=args.provider_call_budget, mode=args.mode)
    report = await run_evaluation(dataset, corpus, mapping, runner, backend="stub" if args.command == "stub" else "live",
                                  split=args.split, k=args.top_k, versions=versions)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": "STUB" if args.command == "stub" else "MEASURED", "errors": report["errors"],
            "output": str(args.output)}


def main():
    args = parser().parse_args()
    try:
        result = asyncio.run(run(args))
    except Exception as error:
        print(f"Evaluation failed: {type(error).__name__}", file=sys.stderr)
        if isinstance(error, EvaluationError):
            print(str(error), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result.get("errors") else 0


if __name__ == "__main__":
    sys.exit(main())
