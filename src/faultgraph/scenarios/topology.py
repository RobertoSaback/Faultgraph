"""The configured inventory of the Cloud Sandbox. Declared, not discovered."""

from faultgraph.domain.models import StrictModel


class Resource(StrictModel):
    resource_id: str
    service: str
    role: str
    metrics: tuple[str, ...] = ()


RESOURCES: tuple[Resource, ...] = (
    Resource(
        resource_id="order-api",
        service="lambda",
        role="Validates and enqueues orders",
        metrics=("Invocations",),
    ),
    Resource(
        resource_id="order-queue",
        service="sqs",
        role="Holds orders awaiting processing",
        metrics=(
            "ApproximateNumberOfMessagesVisible",
            "ApproximateNumberOfMessagesNotVisible",
            "ApproximateAgeOfOldestMessage",
            "NumberOfMessagesSent",
            "NumberOfMessagesDeleted",
        ),
    ),
    Resource(
        resource_id="order-dlq",
        service="sqs",
        role="Receives repeatedly failed messages",
        metrics=("ApproximateNumberOfMessagesVisible",),
    ),
    Resource(
        resource_id="order-worker",
        service="lambda",
        role="Processes one order per message",
        metrics=("Invocations", "Errors", "Duration", "ConcurrentExecutions"),
    ),
    Resource(resource_id="orders-table", service="dynamodb", role="Stores order state"),
    Resource(resource_id="reports-bucket", service="s3", role="Stores order reports"),
)
EDGES: tuple[tuple[str, str], ...] = (
    ("order-api", "order-queue"),
    ("order-queue", "order-worker"),
    ("order-queue", "order-dlq"),
    ("order-worker", "orders-table"),
    ("order-worker", "reports-bucket"),
)
RESOURCE_IDS = frozenset(resource.resource_id for resource in RESOURCES)
