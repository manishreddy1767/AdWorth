
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1]),
)

from schemas.interpretation import (
    FinancialTerm,
    RequestInterpretation,
)

from tools.request_interpreter import (
    RequestInterpreter,
)


def make_interpretation():

    return RequestInterpretation(
        case_id="case_01",
        objective_description="Maximize net value",
        qualifying_outcome="fulfilled_order",
        financial_terms=[
            FinancialTerm(
                ad_id="ad_01",
                outcome_value_usd=25,
                incentive_cost_usd=5,
                source_ids=["case_01"],
            )
        ],
    )


def make_evidence():

    return SimpleNamespace(
        request=SimpleNamespace(
            case_id="case_01"
        ),
        ads=[
            {"ad_id": "ad_01"}
        ],
        scopes=[
            {"scope_id": "scope_01"}
        ],
    )


def test_financial_mapping():

    interpretation = make_interpretation()

    mapping = interpretation.financial_mapping()

    assert mapping["ad_01"][
        "outcome_value_usd"
    ] == 25

    assert mapping["ad_01"][
        "incentive_cost_usd"
    ] == 5


def test_scope_specific_financial_terms():

    interpretation = make_interpretation()

    interpretation.financial_terms[0].scope_id = (
        "scope_01"
    )

    mapping = interpretation.financial_mapping()

    assert (
        "ad_01",
        "scope_01",
    ) in mapping


def test_missing_financial_value():

    term = FinancialTerm(
        ad_id="ad_01"
    )

    assert term.outcome_value_usd is None
    assert term.incentive_cost_usd is None


def test_negative_financial_value_rejected():

    with pytest.raises(ValueError):

        FinancialTerm(
            ad_id="ad_01",
            outcome_value_usd=-10,
        )


def test_valid_interpretation():

    interpreter = RequestInterpreter(
        llm_client=None,
        model="mock",
    )

    interpretation = make_interpretation()

    result = interpreter.validate_interpretation(
        interpretation,
        make_evidence(),
    )

    assert result.case_id == "case_01"


def test_invalid_ad_rejected():

    interpreter = RequestInterpreter(
        llm_client=None,
        model="mock",
    )

    interpretation = make_interpretation()

    interpretation.financial_terms[0].ad_id = (
        "invented_ad"
    )

    with pytest.raises(ValueError):

        interpreter.validate_interpretation(
            interpretation,
            make_evidence(),
        )


def test_invalid_scope_rejected():

    interpreter = RequestInterpreter(
        llm_client=None,
        model="mock",
    )

    interpretation = make_interpretation()

    interpretation.financial_terms[0].scope_id = (
        "invented_scope"
    )

    with pytest.raises(ValueError):

        interpreter.validate_interpretation(
            interpretation,
            make_evidence(),
        )


def test_wrong_case_rejected():

    interpreter = RequestInterpreter(
        llm_client=None,
        model="mock",
    )

    interpretation = make_interpretation()

    interpretation.case_id = "wrong_case"

    with pytest.raises(ValueError):

        interpreter.validate_interpretation(
            interpretation,
            make_evidence(),
        )


def test_duplicate_financial_terms_rejected():

    interpreter = RequestInterpreter(
        llm_client=None,
        model="mock",
    )

    interpretation = make_interpretation()

    interpretation.financial_terms.append(
        interpretation.financial_terms[0]
    )

    with pytest.raises(ValueError):

        interpreter.validate_interpretation(
            interpretation,
            make_evidence(),
        )
