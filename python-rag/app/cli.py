import argparse
import asyncio
import json
import sys


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Build and inspect the RAG index.")
    commands = result.add_subparsers(dest="command", required=True)
    for name in ("index", "status", "restore"):
        command = commands.add_parser(name)
        command.add_argument("--tenant", required=True, help="Enabled tenant configuration ID")
        if name == "index":
            command.add_argument("--rebuild", action="store_true", help="Rebuild after vectors were lost in Pinecone")
        if name == "restore":
            command.add_argument("--generation", required=True, help="Retained generation ID to verify and activate")
    return result


async def run(args) -> dict:
    from app.config import settings
    from app.services.generation_store import GenerationStore, current_generation_config
    from app.validators import load_enabled_tenant

    load_enabled_tenant(args.tenant, settings.tenant_data_dir)
    store = GenerationStore(settings.state_root, current_generation_config(settings.chunk_size, settings.chunk_overlap))
    if args.command == "status":
        host = settings.pinecone_host
        if host:
            host = (host if "://" in host else f"https://{host}").rstrip("/")
        return store.status(args.tenant, index_host=host).model_dump()
    from app.dependencies import init_embedding_model, init_pinecone
    from app.services.ingestion import IngestionService

    index = await init_pinecone()
    service = IngestionService(index, init_embedding_model(), settings.tenant_data_dir,
                               settings.chunk_size, settings.chunk_overlap, store=store)
    print(f"{args.command}: tenant {args.tenant}", file=sys.stderr)
    if args.command == "restore":
        return (await service.restore(args.tenant, args.generation)).model_dump()
    return await service.index(args.tenant, rebuild=args.rebuild)


def main() -> int:
    args = parser().parse_args()
    try:
        result = asyncio.run(run(args))
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130
    except Exception as error:
        from fastapi import HTTPException
        from pydantic import ValidationError

        from app.models.generations import GenerationError
        from app.models.sources import SourceImportError

        if isinstance(error, GenerationError):
            print(f"{error.code}: {error}", file=sys.stderr)
            return 3 if error.code == "INDEX_LOCKED" else 4
        if isinstance(error, SourceImportError):
            print(f"{error.code}: {error}", file=sys.stderr)
            return 2 if error.code == "CHUNK_CONFIG" else 5
        if isinstance(error, (ValidationError, HTTPException)):
            print("Invalid settings or unknown or disabled tenant", file=sys.stderr)
            return 2
        print("Operation failed; run rag-index status before retrying", file=sys.stderr)
        return 5
    print(json.dumps(result, ensure_ascii=False))
    return 4 if result.get("status") == "ERROR" else 0


if __name__ == "__main__":
    sys.exit(main())
