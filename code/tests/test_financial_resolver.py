
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1]),
)

from tools.financial_resolver import FinancialResolver


@pytest.fixture
def resolver():

    return FinancialResolver()


@pytest.fixture
def request_data():

    return SimpleNamespace(
        outcome_value_usd=20.0,
        incentive_cost_usd=3.0,
    )


def test_request_defaults(resolver, request_data):

    terms = resolver.resolve(
        request_data, {}, "ad_01", "scope_01"
    )

    assert terms["outcome_value_usd"] == 20
    assert terms["incentive_cost_usd"] == 3


def test_campaign_terms(resolver, request_data):

    terms = resolver.resolve(
        request_data,
        {
            None: {
                "outcome_value_usd": 25
            }
        },
        "ad_01",
        "scope_01",
    )

    assert terms["outcome_value_usd"] == 25


def test_scope_terms(resolver, request_data):

    terms = resolver.resolve(
        request_data,
        {
            (None, "scope_01"): {
                "outcome_value_usd": 30
            }
        },
        "ad_01",
        "scope_01",
    )

    assert terms["outcome_value_usd"] == 30


def test_ad_specific_terms(resolver, request_data):

    terms = resolver.resolve(
        request_data,
        {
            "ad_01": {
                "outcome_value_usd": 22
            }
        },
        "ad_01",
        "scope_01",
    )

    assert terms["outcome_value_usd"] == 22


def test_specific_precedence(resolver, request_data):

    terms = resolver.resolve(
        request_data,
        {
            None: {
                "outcome_value_usd": 25
            },
            (None, "scope_01"): {
                "outcome_value_usd": 30
            },
            "ad_01": {
                "outcome_value_usd": 35
            },
            ("ad_01", "scope_01"): {
                "outcome_value_usd": 40
            },
        },
        "ad_01",
        "scope_01",
    )

    assert terms["outcome_value_usd"] == 40


def test_net_contribution(resolver, request_data):

    terms = resolver.resolve(
        request_data,
        {
            "ad_09": {
                "outcome_value_usd": 22,
                "value_is_net_of_incentives": True,
            }
        },
        "ad_09",
        "scope_1379",
    )

    assert terms["incentive_cost_usd"] == 0

    assert resolver.net_value(
        10, 100, terms
    ) == 120


def test_gross_contribution(resolver, request_data):

    terms = resolver.resolve(
        request_data,
        {},
        "ad_01",
        "scope_01",
    )

    assert resolver.net_value(
        10, 100, terms
    ) == 70


def test_missing_incentive(resolver):

    request_data = SimpleNamespace(
        outcome_value_usd=20,
        incentive_cost_usd=None,
    )

    terms = resolver.resolve(
        request_data,
        {},
        "ad_01",
        "scope_01",
    )

    assert resolver.net_value(
        10, 100, terms
    ) is None


def test_missing_outcomes(resolver):

    assert resolver.net_value(
        None,
        100,
        {
            "outcome_value_usd": 20,
            "incentive_cost_usd": 3,
        },
    ) is None


def test_negative_financial_amount(resolver):

    with pytest.raises(ValueError):

        resolver.validate_amount(
            -10,
            "outcome_value_usd",
        )


def test_nonfinite_financial_amount(resolver):

    with pytest.raises(ValueError):

        resolver.validate_amount(
            float("inf"),
            "outcome_value_usd",
        )


def test_zero_outcomes(resolver):

    assert resolver.net_value(
        0,
        100,
        {
            "outcome_value_usd": 20,
            "incentive_cost_usd": 3,
        },
    ) == -100
