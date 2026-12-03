"""Chooses and renders the Evidence a model is shown."""

from collections.abc import Sequence

from faultgraph.agent.schemas import PackItem
from faultgraph.agent.signals import clock, number
from faultgraph.domain.enums import EvidenceKind
from faultgraph.domain.models import Evidence

MAX_LOG_ITEMS = 4
MAX_DOCUMENT_CHARS = 700


def _metric_text(item: Evidence) -> str:
    data = item.data or {}
    points = data.get("points")
    if not isinstance(points, list) or not points:
        return item.text
    values = [float(p[1]) for p in points if isinstance(p, list) and isinstance(p[1], int | float)]
    first, last = points[0], points[-1]
    assert isinstance(first, list) and isinstance(last, list)
    head = (
        f"{item.resource_id} {data.get('metric')} ({data.get('statistic')}, {data.get('unit')}, "
        f"{data.get('period_s')}s periods) from {clock(int(str(first[0])))} to "
        f"{clock(int(str(last[0])))}: {len(points)} periods"
    )
    if not values:
        return f"{head}, no data in any of them."
    parts = [f"first={number(values[0])}", f"last={number(values[-1])}"]
    parts += [f"min={number(min(values))}", f"max={number(max(values))}"]
    if data.get("statistic") == "Sum":
        parts.append(f"total={number(sum(values))}")
    if len(values) < len(points):
        parts.append(f"periods without data={len(points) - len(values)}")
    return f"{head}, {', '.join(parts)}."


def _pick_logs(logs: list[Evidence]) -> list[Evidence]:
    """Prefer errors, two per error code, then the newest records."""
    picked: list[Evidence] = []
    per_code: dict[str, int] = {}
    for item in reversed(logs):
        code = str((item.data or {}).get("error_code", ""))
        if code and per_code.get(code, 0) < 2:
            per_code[code] = per_code.get(code, 0) + 1
            picked.append(item)
    for item in reversed(logs):
        if len(picked) >= MAX_LOG_ITEMS:
            break
        if item not in picked:
            picked.append(item)
    return sorted(picked[:MAX_LOG_ITEMS], key=logs.index)


def build_pack(
    evidence: Sequence[Evidence], cited_by_signals: frozenset[str]
) -> tuple[PackItem, ...]:
    """Order: observations first, documents last. Aliases are stable within one pack."""
    chosen: list[Evidence] = []
    logs_by_resource: dict[str, list[Evidence]] = {}
    for item in evidence:
        if item.kind is EvidenceKind.LOG:
            logs_by_resource.setdefault(item.resource_id or "", []).append(item)
        elif item.kind is not EvidenceKind.DOCUMENT:
            chosen.append(item)
    for logs in logs_by_resource.values():
        keep = _pick_logs(logs)
        keep += [item for item in logs if item.evidence_id in cited_by_signals and item not in keep]
        chosen.extend(keep)
    chosen.extend(item for item in evidence if item.kind is EvidenceKind.DOCUMENT)

    pack = []
    for position, item in enumerate(chosen, 1):
        if item.kind is EvidenceKind.METRIC:
            text = _metric_text(item)
        elif item.kind is EvidenceKind.DOCUMENT:
            body = item.text[:MAX_DOCUMENT_CHARS]
            text = f"[{item.source} / {item.source_ref}] {body}"
        else:
            text = item.text
        pack.append(
            PackItem(alias=f"E{position}", evidence_id=item.evidence_id, kind=item.kind, text=text)
        )
    return tuple(pack)
