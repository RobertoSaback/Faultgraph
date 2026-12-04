"""Lists what is left of the lab in an account, to check after a destroy."""

from typing import Any


def tagged_resources(tagging: Any) -> list[str]:
    """Kinds of resource that still carry the project tag, one entry per resource.

    Only the service and resource type are returned (`sqs`, `lambda:function`), so the
    listing can be pasted anywhere without naming the account.
    """
    kinds: list[str] = []
    token = ""
    while True:
        page = tagging.get_resources(
            TagFilters=[{"Key": "Project", "Values": ["FaultGraph"]}], PaginationToken=token
        )
        for item in page.get("ResourceTagMappingList", []):
            parts = item["ResourceARN"].split(":", 5)
            resource = parts[5] if len(parts) > 5 else ""
            kind = (
                resource.split("/")[0].split(":")[0] if "/" in resource or ":" in resource else ""
            )
            kinds.append(parts[2] + (f":{kind}" if kind else ""))
        token = page.get("PaginationToken", "")
        if not token:
            return sorted(kinds)


def named_leftovers(logs: Any, iam: Any, prefix: str) -> list[str]:
    """Log groups and roles named after the lab. The tagging API does not list every kind."""
    found = []
    groups = logs.describe_log_groups(logGroupNamePrefix=f"/aws/lambda/{prefix}")
    found += ["logs:log-group" for _ in groups.get("logGroups", [])]
    for page in iam.get_paginator("list_roles").paginate():
        found += ["iam:role" for role in page["Roles"] if role["RoleName"].startswith(prefix)]
    return found
