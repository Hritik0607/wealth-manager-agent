"""Fixed lists of allowed values, used everywhere instead of loose strings.

Each class is a StrEnum: every member is also a plain string, so it can be saved
to the database, sent to the LLM or shown in the UI without any conversion.
"""

from enum import StrEnum


class RiskCategory(StrEnum):
    """How much risk an investor can take, decided by the risk engine (US-3)."""

    CONSERVATIVE = "conservative"  # score below 4
    MODERATE = "moderate"  # score 4 to 7
    AGGRESSIVE = "aggressive"  # score above 7


class RiskPreference(StrEnum):
    """How much risk the investor SAYS they are comfortable with, in their own words.

    This is only one input. The final RiskCategory also looks at their horizon,
    savings, existing investments and emergency fund.
    """

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class AssetClass(StrEnum):
    """What kind of thing the money is ultimately invested in.

    A mutual fund is not an asset class: it is a container. An index fund holds
    EQUITY, a liquid fund holds DEBT, a gold ETF holds COMMODITY.
    """

    EQUITY = "equity"  # shares of companies (stocks, equity funds, index funds)
    DEBT = "debt"  # loans that pay interest (FDs, bonds, debt funds)
    COMMODITY = "commodity"  # physical goods (gold, silver)
    ALTERNATIVE = "alternative"  # everything else, e.g. REITs and InvITs


class Action(StrEnum):
    """What we suggest doing with one investment."""

    BUY = "buy"  # start a new position
    INCREASE = "increase"  # add more to a position already held
    HOLD = "hold"  # keep it as it is
    DECREASE = "decrease"  # sell part of it
    EXIT = "exit"  # sell all of it
