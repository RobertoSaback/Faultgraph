import argparse
from pathlib import Path

import uvicorn

from faultgraph.domain.settings import Settings
from faultgraph.ingestion.bundle import build_bundle, load_current_bundle
from faultgraph.storage import db


def main() -> None:
    parser = argparse.ArgumentParser(prog="faultgraph")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="apply pending database migrations")
    index = commands.add_parser("index", help="build the index bundle from the enabled sources")
    index.add_argument("--dense", action="store_true", help="also embed chunks (needs models)")
    evaluate = commands.add_parser("eval-retrieval", help="run the retrieval ablation")
    evaluate.add_argument("--dataset", type=Path, default=Path("evals/datasets/dev-v0"))
    evaluate.add_argument("--out", type=Path, default=None)
    serve = commands.add_parser("serve", help="run the API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    settings = Settings()

    if args.command == "migrate":
        conn = db.connect(settings.db_path)
        try:
            print(f"schema version: {db.migrate(conn)}")
        finally:
            conn.close()
    elif args.command == "index":
        embedder = None
        if args.dense:
            from faultgraph.wiring import load_embedder

            embedder = load_embedder(settings)
        manifest = build_bundle(settings.sources_file, settings.index_root, embedder=embedder)
        dense = "with dense vectors" if manifest.embedding else "lexical only"
        print(
            f"{manifest.index_version}: {manifest.source_count} sources, "
            f"{manifest.chunk_count} chunks, {dense}"
        )
        if manifest.embedding and manifest.embedding.truncated_chunk_ids:
            print(f"warning: {len(manifest.embedding.truncated_chunk_ids)} chunks are truncated")
    elif args.command == "eval-retrieval":
        from faultgraph.evaluation.dataset import load_dataset
        from faultgraph.evaluation.retrieval_runner import (
            render_markdown,
            run_retrieval_evaluation,
            write_report,
        )
        from faultgraph.wiring import build_searcher, load_embedder, load_reranker

        bundle = load_current_bundle(settings.index_root)
        reranker = load_reranker(settings)
        searcher = build_searcher(bundle, load_embedder(settings), reranker)
        dataset = load_dataset(args.dataset)
        report = run_retrieval_evaluation(
            dataset, bundle, searcher, f"{reranker.model_id}@{reranker.revision[:12]}"
        )
        out = args.out or Path("evals/results") / dataset.name
        write_report(report, out)
        print(render_markdown(report))
        print(f"written to {out}")
    else:
        uvicorn.run(
            "faultgraph.api.main:create_app",
            factory=True,
            host=args.host,
            port=args.port,
            reload=args.reload,
        )
