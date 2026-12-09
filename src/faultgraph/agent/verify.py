"""Deterministic checks on a model's draft, applied before anything reaches the answer.

What is checked: a Finding or Hypothesis must cite Evidence that was shown to the model,
and every number it states must appear in that Evidence or in a computed fact resting on
it. A Finding backed only by documents becomes a Hypothesis outside knowledge questions,
and causal wording becomes a Hypothesis when the Quality Gate prohibits naming a cause.

What is not checked: whether a sentence is a fair reading of the Evidence it cites. A
claim can cite real Evidence, repeat its numbers and still draw a conclusion the Evidence
does not support. These checks remove some classes of unsupported output; they do not
establish semantic entailment (see docs/EVALUATION.md).
"""

import re
from collections.abc import Mapping, Sequence

from faultgraph.agent.schemas import AnswerDraft, GateDecision, Intent, RemovedClaim, Signal
from faultgraph.domain.enums import ClaimKind, EvidenceKind
from faultgraph.domain.models import Claim, Evidence

MAX_CLAIMS = 8
MAX_CLAIM_CHARS = 500
_NUMBER = re.compile(r"(?<![\w\-.])\d+(?:\.\d+)?")
_ALIAS = re.compile(r"\[?\bE\d+\b\]?")
_CAUSAL = re.compile(
    r"\b(because|caused by|causes?|due to|root cause|as a result of|leads? to|led to"
    r"|results? in)\b",
    re.IGNORECASE,
)


def numbers_in(text: str) -> set[float]:
    return {float(match) for match in _NUMBER.findall(_ALIAS.sub(" ", text))}


def _unsupported_numbers(text: str, allowed: set[float]) -> list[float]:
    return sorted(n for n in numbers_in(text) if not any(abs(n - a) < 1e-9 for a in allowed))


def verify_draft(
    draft: AnswerDraft,
    intent: Intent,
    gate: GateDecision,
    evidence_of_alias: Mapping[str, Evidence],
    pack_text: Mapping[str, str],
    signals: Sequence[Signal],
) -> tuple[tuple[Claim, ...], tuple[RemovedClaim, ...], str | None]:
    """Return the claims that survive, the ones removed, and the summary if it is safe.

    `pack_text` is what the model saw for each evidence id. A number in a finding or a
    hypothesis must appear in the evidence it cites, in either rendering, or in a
    computed fact that rests on that evidence.
    """
    claims: list[Claim] = []
    removed: list[RemovedClaim] = []
    changed = False

    for raw in draft.claims[:MAX_CLAIMS]:
        text = re.sub(r"\s+", " ", _ALIAS.sub("", raw.text)).strip()[:MAX_CLAIM_CHARS]
        if not text:
            continue
        cited = [
            evidence_of_alias[a] for a in dict.fromkeys(raw.evidence_ids) if a in evidence_of_alias
        ]
        unknown = [a for a in raw.evidence_ids if a not in evidence_of_alias]
        kind = ClaimKind(raw.kind)
        if unknown:
            changed = True
        if kind is not ClaimKind.RECOMMENDATION:
            if not cited:
                removed.append(RemovedClaim(text=text, reason="cites no evidence that exists"))
                changed = True
                continue
            ids = {item.evidence_id for item in cited}
            allowed: set[float] = set()
            for item in cited:
                allowed |= numbers_in(item.text) | numbers_in(pack_text.get(item.evidence_id, ""))
            for signal in signals:
                if ids & set(signal.evidence_ids):
                    allowed |= numbers_in(signal.text)
            bad = _unsupported_numbers(text, allowed)
            if bad:
                shown = ", ".join(f"{n:g}" for n in bad[:3])
                removed.append(
                    RemovedClaim(
                        text=text, reason=f"states {shown}, absent from the cited evidence"
                    )
                )
                changed = True
                continue
        if kind is ClaimKind.FINDING:
            only_documents = all(item.kind is EvidenceKind.DOCUMENT for item in cited)
            if only_documents and intent != "knowledge":
                # A document says how things work in general, not what happened here.
                kind, changed = ClaimKind.HYPOTHESIS, True
            elif gate.prohibited_claims and gate.decision == "partial" and _CAUSAL.search(text):
                kind, changed = ClaimKind.HYPOTHESIS, True
        claims.append(
            Claim(
                claim_id=f"c{len(claims) + 1}",
                kind=kind,
                text=text,
                evidence_ids=tuple(item.evidence_id for item in cited),
            )
        )

    summary = re.sub(r"\s+", " ", _ALIAS.sub("", draft.summary)).strip()[:600]
    everything: set[float] = set()
    for item in evidence_of_alias.values():
        everything |= numbers_in(item.text) | numbers_in(pack_text.get(item.evidence_id, ""))
    for signal in signals:
        everything |= numbers_in(signal.text)
    summary_ok = bool(summary) and not changed and not _unsupported_numbers(summary, everything)
    return tuple(claims), tuple(removed), summary if summary_ok else None


def summary_from_claims(claims: Sequence[Claim]) -> str:
    """A summary that cannot say more than the verified claims do."""
    chosen = [c.text for c in claims if c.kind is not ClaimKind.RECOMMENDATION][:2]
    return " ".join(chosen)


def claims_from_signals(signals: Sequence[Signal]) -> tuple[Claim, ...]:
    """The answer of last resort: each computed fact as a Finding."""
    ordered = sorted(signals, key=lambda s: not s.is_failure)
    return tuple(
        Claim(
            claim_id=f"c{position}",
            kind=ClaimKind.FINDING,
            text=signal.text,
            evidence_ids=signal.evidence_ids,
        )
        for position, signal in enumerate(ordered[:MAX_CLAIMS], 1)
    )
