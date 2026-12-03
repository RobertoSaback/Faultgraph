import argparse

import uvicorn

from faultgraph.domain.settings import Settings
from faultgraph.ingestion.bundle import build_bundle
from faultgraph.storage import db


def main() -> None:
    parser = argparse.ArgumentParser(prog="faultgraph")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="apply pending database migrations")
    commands.add_parser("index", help="build the index bundle from the enabled sources")
    serve = commands.add_parser("serve", help="run the API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    if args.command == "migrate":
        conn = db.connect(Settings().db_path)
        try:
            print(f"schema version: {db.migrate(conn)}")
        finally:
            conn.close()
    elif args.command == "index":
        settings = Settings()
        manifest = build_bundle(settings.sources_file, settings.index_root)
        print(
            f"{manifest.index_version}: {manifest.source_count} sources, "
            f"{manifest.chunk_count} chunks"
        )
    else:
        uvicorn.run(
            "faultgraph.api.main:create_app",
            factory=True,
            host=args.host,
            port=args.port,
            reload=args.reload,
        )
