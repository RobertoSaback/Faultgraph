"""The `faultgraph lab` commands. Each one checks the account and region before it acts."""

import argparse
import secrets
from datetime import datetime
from typing import Any

from faultgraph.domain.errors import ConfigurationError
from faultgraph.domain.settings import Settings
from faultgraph.lab.export import collect
from faultgraph.lab.leftovers import named_leftovers, tagged_resources
from faultgraph.lab.outputs import LabOutputs, guard, load_outputs
from faultgraph.lab.smoke import completed_orders, send_orders
from faultgraph.scenarios.replay import write_replay


def _session(profile: str | None, outputs: LabOutputs) -> Any:
    try:
        import boto3
    except ImportError as exc:
        raise ConfigurationError("boto3 is not installed; run `uv sync --extra aws`") from exc
    session = boto3.Session(profile_name=profile, region_name=outputs.region)
    guard(session.client("sts"), session.region_name, outputs)
    return session


def _telemetry_session(session: Any, outputs: LabOutputs) -> Any:
    """A session limited to the read-only telemetry role."""
    import boto3

    credentials = session.client("sts").assume_role(
        RoleArn=outputs.telemetry_role_arn, RoleSessionName="faultgraph-replay-export"
    )["Credentials"]
    return boto3.Session(
        aws_access_key_id=credentials["AccessKeyId"],
        aws_secret_access_key=credentials["SecretAccessKey"],
        aws_session_token=credentials["SessionToken"],
        region_name=outputs.region,
    )


def _time(text: str) -> datetime:
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        raise ConfigurationError(
            f"{text} has no UTC offset; write for example 2026-12-05T14:00:00-03:00"
        )
    return moment


def run(args: argparse.Namespace, settings: Settings) -> None:
    outputs = load_outputs(args.outputs)
    session = _session(args.profile, outputs)
    if args.lab_command == "whoami":
        print(f"credentials match the lab account, region {outputs.region}")
    elif args.lab_command == "smoke":
        batch = args.batch or secrets.token_hex(3)
        result = send_orders(
            session.client("lambda"),
            session.client("sqs"),
            outputs,
            batch,
            args.count,
            args.invalid,
            args.interval,
        )
        print(
            f"batch {result.batch}: {len(result.accepted)} accepted, {result.rejected} rejected, "
            f"{result.invalid_sent} malformed messages enqueued"
        )
        print(f"sent between {result.started_at} and {result.finished_at}")
        done = completed_orders(session.client("dynamodb"), outputs, result.accepted)
        print(
            f"{len(done)} of {len(result.accepted)} orders are completed in the table right now "
            "(processing may still be under way)"
        )
    elif args.lab_command == "export":
        reader = session if args.no_assume else _telemetry_session(session, outputs)
        replay = collect(
            reader.client("cloudwatch"),
            reader.client("logs"),
            reader.client("lambda"),
            outputs,
            _time(args.start),
            _time(args.end),
            args.replay_id,
            args.title,
            args.description,
            tuple(args.step),
        )
        directory = write_replay(replay, settings.replays_dir)
        print(
            f"{directory}: {len(replay.events)} events, {len(replay.metrics)} metric points. "
            "Read the files before committing them."
        )
    else:
        kinds = tagged_resources(session.client("resourcegroupstaggingapi"))
        kinds += named_leftovers(session.client("logs"), session.client("iam"), "faultgraph-lab")
        if not kinds:
            print("nothing tagged Project=FaultGraph or named after the lab is left in this region")
        for kind in sorted(set(kinds)):
            print(f"{kinds.count(kind)} x {kind}")
