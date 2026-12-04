"""What Terraform reports about the deployed lab, and the check that guards every call."""

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from faultgraph.domain.errors import ConfigurationError
from faultgraph.domain.models import StrictModel


class LabOutputs(StrictModel):
    account_id: str
    region: str
    worker_version: str
    api_function: str
    worker_function: str
    api_log_group: str
    worker_log_group: str
    order_queue_name: str
    order_queue_url: str
    order_dlq_name: str
    orders_table: str
    reports_bucket: str
    telemetry_role_arn: str

    @property
    def physical_names(self) -> dict[str, str]:
        """Names of the deployed resources, mapped to the Resource IDs the corpus uses.

        Longer names come first, so replacing them in a text never leaves half a name.
        """
        names = {
            self.api_function: "order-api",
            self.worker_function: "order-worker",
            self.order_queue_name: "order-queue",
            self.order_dlq_name: "order-dlq",
            self.orders_table: "orders-table",
            self.reports_bucket: "reports-bucket",
        }
        return dict(sorted(names.items(), key=lambda pair: -len(pair[0])))


def load_outputs(path: Path) -> LabOutputs:
    """Read the file written by `terraform output -json`."""
    try:
        raw = json.loads(path.read_text("utf-8"))
        return LabOutputs.model_validate({key: item["value"] for key, item in raw.items()})
    except (OSError, ValueError, KeyError, TypeError, ValidationError) as exc:
        raise ConfigurationError(f"cannot read lab outputs from {path}: {exc}") from exc


def guard(sts: Any, region: str | None, outputs: LabOutputs) -> None:
    """Refuse to go on unless the credentials belong to the lab account and region.

    Called before anything is read or written, so a wrong profile fails here and not
    halfway through.
    """
    account = sts.get_caller_identity()["Account"]
    if account != outputs.account_id:
        raise ConfigurationError(
            "these credentials belong to another account than the lab's; nothing was done"
        )
    if region != outputs.region:
        raise ConfigurationError(
            f"the session uses region {region}, the lab is in {outputs.region}; nothing was done"
        )
