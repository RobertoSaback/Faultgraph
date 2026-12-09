from faultgraph.agent.schemas import FinalAnswer
from faultgraph.evaluation.agent_runner import AgentCase, _measure
from faultgraph.evaluation.metrics import bootstrap_interval


def _answer(status: str, claims: list[dict[str, object]], summary: str = "") -> FinalAnswer:
    return FinalAnswer.model_validate(
        {
            "status": status,
            "summary": summary,
            "claims": [{"claim_id": f"c{n}", **claim} for n, claim in enumerate(claims)],
            "evidence": [
                {
                    "evidence_id": "ev_1",
                    "kind": "log",
                    "origin": "simulated",
                    "source": "order-worker",
                    "source_ref": "log:1",
                    "text": "TASK_TIMEOUT",
                    "observed_at": "2026-12-04T12:00:00Z",
                }
            ],
            "as_of": "2026-12-04T12:00:00Z",
            "generation": "deterministic",
        }
    )


CASE = AgentCase.model_validate(
    {
        "case_id": "c1",
        "question": "Why are orders failing?",
        "expect_status": ["answered"],
        "expected_facts": [
            {"fact": "timeouts", "terms": [["TASK_TIMEOUT", "timed out"], ["order-worker"]]},
            {"fact": "dlq", "terms": [["order-dlq"]]},
        ],
        "must_not_claim": ["ACCESS_DENIED"],
    }
)


def test_a_fact_is_stated_when_one_claim_holds_a_term_of_every_group() -> None:
    answer = _answer(
        "answered",
        [
            {
                "kind": "finding",
                "text": "Invocations of order-worker timed out.",
                "evidence_ids": ["ev_1"],
            }
        ],
    )
    result = _measure(CASE, answer)
    assert result.status_ok
    assert result.facts_stated == ("timeouts",)
    assert result.facts_missing == ("dlq",)
    assert result.unsupported_terms == ()
    assert result.invalid_citations == 0 and result.uncited_claims == 0


def test_terms_split_over_two_claims_do_not_state_a_fact() -> None:
    answer = _answer(
        "partial",
        [
            {"kind": "finding", "text": "order-worker has errors.", "evidence_ids": ["ev_1"]},
            {"kind": "finding", "text": "Something timed out.", "evidence_ids": ["ev_9"]},
        ],
        summary="Possibly ACCESS_DENIED. The order-dlq holds messages.",
    )
    result = _measure(CASE, answer)
    assert not result.status_ok
    assert result.facts_stated == ("dlq",)
    assert result.unsupported_terms == ("ACCESS_DENIED",)
    assert result.invalid_citations == 1


def test_bootstrap_interval_brackets_the_mean_and_is_repeatable() -> None:
    values = [0.0, 0.5, 1.0, 1.0, 1.0, 0.25]
    low, high = bootstrap_interval(values)
    assert low <= sum(values) / len(values) <= high
    assert (low, high) == bootstrap_interval(values)
    assert bootstrap_interval([1.0, 1.0]) == (1.0, 1.0)


def test_the_manifest_does_not_call_a_paid_run_free() -> None:
    from faultgraph.evaluation.agent_runner import pricing_note

    assert "paid" in pricing_note("anthropic") and "no paid" not in pricing_note("anthropic")
    assert "no paid service" in pricing_note("ollama")
    assert "no paid service" in pricing_note("none")
