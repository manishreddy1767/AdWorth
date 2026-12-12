
from math import isfinite


class FinancialResolver:

    @staticmethod
    def validate_amount(value, name):

        if value is None:
            return None

        value = float(value)

        if not isfinite(value) or value < 0:

            raise ValueError(
                f"Invalid financial amount: {name}"
            )

        return value

    def resolve(
        self,
        request,
        financial_terms,
        ad_id,
        scope_id,
    ):

        financial_terms = financial_terms or {}

        resolved = {
            "outcome_value_usd":
                request.outcome_value_usd,

            "incentive_cost_usd":
                request.incentive_cost_usd,

            "value_is_net_of_incentives":
                False,
        }

        precedence = [
            None,
            (None, scope_id),
            ad_id,
            (ad_id, scope_id),
        ]

        for key in precedence:

            terms = financial_terms.get(key)

            if terms is None:
                continue

            value = terms.get(
                "outcome_value_usd"
            )

            incentive = terms.get(
                "incentive_cost_usd"
            )

            if value is not None:

                resolved["outcome_value_usd"] = value

                resolved[
                    "value_is_net_of_incentives"
                ] = terms.get(
                    "value_is_net_of_incentives",
                    False,
                )

            if incentive is not None:

                resolved[
                    "incentive_cost_usd"
                ] = incentive

            if terms.get(
                "value_is_net_of_incentives"
            ):

                resolved[
                    "value_is_net_of_incentives"
                ] = True

        resolved["outcome_value_usd"] = (
            self.validate_amount(
                resolved["outcome_value_usd"],
                "outcome_value_usd",
            )
        )

        resolved["incentive_cost_usd"] = (
            self.validate_amount(
                resolved["incentive_cost_usd"],
                "incentive_cost_usd",
            )
        )

        if resolved[
            "value_is_net_of_incentives"
        ]:

            resolved["incentive_cost_usd"] = 0.0

        return resolved

    def net_value(
        self,
        confirmed_outcomes,
        spend_usd,
        terms,
    ):

        value = terms.get(
            "outcome_value_usd"
        )

        incentive = terms.get(
            "incentive_cost_usd"
        )

        if (
            confirmed_outcomes is None
            or value is None
            or incentive is None
        ):

            return None

        return (
            confirmed_outcomes
            * (value - incentive)
            - spend_usd
        )
