import argparse
import contextlib
from pathlib import Path

import uvicorn

from faultgraph.domain.settings import Settings
from faultgraph.ingestion.bundle import build_bundle, load_current_bundle
from faultgraph.storage import db


def main() -> None:
    parser = argparse.ArgumentParser(prog="faultgraph")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="apply pending database migrations")
    commands.add_parser(
        "fetch-models", help="download the pinned embedding and reranking models into the cache"
    )
    index = commands.add_parser("index", help="build the index bundle from the enabled sources")
    index.add_argument("--dense", action="store_true", help="also embed chunks (needs models)")
    evaluate = commands.add_parser("eval-retrieval", help="run the retrieval ablation")
    evaluate.add_argument("--dataset", type=Path, default=Path("evals/datasets/retrieval-dev-v1"))
    evaluate.add_argument("--out", type=Path, default=None)
    evaluate.add_argument("--rewrite", action="store_true", help="also run E4 (needs an LLM)")
    pool = commands.add_parser("eval-pool", help="list retrieved sections with no judgment")
    pool.add_argument("--dataset", type=Path, required=True)
    pool.add_argument("--results", type=Path, required=True)
    pool.add_argument("--out", type=Path, required=True)
    agent_eval = commands.add_parser("eval-agent", help="run the investigator on fixed cases")
    agent_eval.add_argument(
        "--dataset", type=Path, default=Path("evals/datasets/investigations-dev-v1")
    )
    agent_eval.add_argument("--out", type=Path, default=None)
    ask = commands.add_parser("investigate", help="ask the investigator one question")
    ask.add_argument("question")
    ask.add_argument("--preset", default=None, help="observe a new Scenario Run of this preset")
    ask.add_argument("--at", type=int, default=180, help="virtual seconds into the run")
    ask.add_argument("--json", action="store_true", help="print the full answer as JSON")
    commands.add_parser("worker", help="run queued investigations")
    commands.add_parser("openapi", help="print the OpenAPI schema of the API")
    lab = commands.add_parser("lab", help="operator tools for the real AWS lab")
    lab.add_argument("--outputs", type=Path, default=Path("var/lab-outputs.json"))
    lab.add_argument("--profile", default=None, help="AWS profile of the lab account")
    lab_commands = lab.add_subparsers(dest="lab_command", required=True)
    lab_commands.add_parser("whoami", help="check that the credentials are the lab's")
    smoke = lab_commands.add_parser("smoke", help="send a few synthetic orders")
    smoke.add_argument("--count", type=int, default=20)
    smoke.add_argument("--invalid", type=int, default=0, help="malformed messages to enqueue")
    smoke.add_argument("--interval", type=float, default=1.0, help="seconds between orders")
    smoke.add_argument("--batch", default=None, help="label used in the order identifiers")
    export = lab_commands.add_parser("export", help="export a window as a sanitised Replay")
    export.add_argument("--start", required=True, help="ISO time, with offset")
    export.add_argument("--end", required=True, help="ISO time, with offset")
    export.add_argument("--replay-id", required=True)
    export.add_argument("--title", required=True)
    export.add_argument("--description", required=True)
    export.add_argument("--step", action="append", default=[], help="what was done; repeatable")
    export.add_argument("--no-assume", action="store_true", help="do not assume the telemetry role")
    lab_commands.add_parser("leftovers", help="list what still carries the project tag")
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
        from faultgraph.evaluation.dataset import fingerprint, load_dataset, pooled_count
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
        out = args.out or Path("evals/results") / dataset.name
        rewrites = None
        if args.rewrite:
            from faultgraph.evaluation.rewrites import write_rewrites

            rewrites = write_rewrites(settings, dataset, out / "rewrites.json")
        report = run_retrieval_evaluation(
            dataset,
            bundle,
            searcher,
            f"{reranker.model_id}@{reranker.revision[:12]}",
            rewrites,
            settings.llm_model,
            gate_threshold=settings.min_rerank_score,
            dataset_fingerprint=fingerprint(args.dataset),
            pooled_judgments=pooled_count(args.dataset),
        )
        write_report(report, out)
        print(render_markdown(report))
        print(f"written to {out}")
    elif args.command == "investigate":
        from faultgraph.application.investigations import LocalInvestigations, render_answer

        answer = LocalInvestigations(settings).ask(args.question, args.preset, args.at)
        print(answer.model_dump_json(indent=2) if args.json else render_answer(answer))
    elif args.command == "openapi":
        import json

        from faultgraph.api.main import create_app

        print(json.dumps(create_app(Settings(_env_file=None)).openapi(), indent=2, sort_keys=True))
    elif args.command == "worker":
        import asyncio
        import logging

        from faultgraph.application.investigation_jobs import Worker
        from faultgraph.wiring import build_investigator, load_knowledge

        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        conn = db.connect(settings.db_path)
        try:
            db.migrate(conn)
        finally:
            conn.close()
        knowledge, knowledge_searcher = load_knowledge(settings)
        worker = Worker(settings, build_investigator(settings, knowledge, knowledge_searcher))
        logging.info(
            "worker %s started (model: %s, documents: %s)",
            worker.worker_id,
            settings.llm_provider,
            "yes" if knowledge else "no",
        )
        with contextlib.suppress(KeyboardInterrupt):
            asyncio.run(worker.run_forever())
    elif args.command == "eval-pool":
        import json

        from faultgraph.evaluation.dataset import load_dataset
        from faultgraph.evaluation.pooling import unjudged_pairs

        pairs = unjudged_pairs(
            load_dataset(args.dataset),
            load_current_bundle(settings.index_root),
            args.results / "per_case.jsonl",
        )
        args.out.write_text("".join(json.dumps(pair) + "\n" for pair in pairs), "utf-8")
        print(f"{len(pairs)} unjudged pairs written to {args.out}")
    elif args.command == "eval-agent":
        import json

        from faultgraph.evaluation.agent_runner import (
            render_agent_report,
            run_agent_evaluation,
            write_agent_report,
        )
        from faultgraph.evaluation.dataset import fingerprint

        answers: list[dict[str, object]] = []
        agent_report = run_agent_evaluation(
            settings,
            args.dataset,
            fingerprint=fingerprint(args.dataset, ("cases.jsonl",)),
            answers=answers,
        )
        out = args.out or Path("evals/results") / args.dataset.name
        write_agent_report(agent_report, out)
        (out / "answers.jsonl").write_text(
            "".join(json.dumps(answer) + "\n" for answer in answers), "utf-8"
        )
        print(render_agent_report(agent_report))
        print(f"written to {out}")
    elif args.command == "fetch-models":
        from faultgraph.wiring import load_embedder, load_reranker

        embedder, reranker = load_embedder(settings), load_reranker(settings)
        print(f"{embedder.model_id}@{embedder.revision}")
        print(f"{reranker.model_id}@{reranker.revision}")
    elif args.command == "lab":
        from faultgraph.lab.commands import run

        run(args, settings)
    else:
        uvicorn.run(
            "faultgraph.api.main:create_app",
            factory=True,
            host=args.host,
            port=args.port,
            reload=args.reload,
        )
