"""Intake: turn the user's own words into the 7 facts the risk engine needs, then confirm.

Think of a bank's front desk filling in a form while you talk. The clerk (the LLM) only
writes down what you said. If a box is empty, they ask you; they never guess. At the
end they read the form back to you, and you tick "correct" or say what to fix.

    Priya:  "I have ₹50,000 to invest for 5 years and I don't like risk. I save about 20%
             of my salary, my job is steady, I have one FD and 4 months of emergency money."
    LLM  -> IntakeFacts(amount_inr=50000, horizon_years=5, risk_preference="low",
                        monthly_savings_rate=0.2, income_is_stable=True,
                        existing_investments=["debt"], emergency_fund_months=4)
    Python reads it back: "You want to invest ₹50,000 for 5 years, with low risk. ..."

Only the understanding is done by the LLM. Finding the gaps, the wording of every
question and the read-back are plain Python, so the numbers Priya sees are exactly
the numbers we will use.
"""

from typing import Literal

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AnyMessage, SystemMessage
from pydantic import BaseModel, Field, ValidationError

from wealth_advisor.domain.profile import UserFinancialProfile

INTAKE_PROMPT = """You read what an investor in India wrote and fill in 7 facts about them.

Rules:
- Use only what the investor actually said. If a fact was not mentioned, use null. Never guess.
- If they changed their mind or corrected something, use their latest answer.
- monthly_savings_rate is a fraction from 0 to 1: "I save 20%" -> 0.2.
- existing_investments: FDs, RDs, PPF, bonds and debt funds are "debt"; shares and equity
  mutual funds are "equity"; gold and silver are "commodity"; REITs and InvITs are
  "alternative". "I have no investments" -> []. Not mentioned -> null.
- risk_preference: "don't like risk", "safe", "low risk" -> "low"; "some risk", "balanced"
  -> "medium"; "high returns, I can take risk" -> "high".
"""


class IntakeFacts(BaseModel):
    """The 7 facts, exactly as the LLM understood them. None means "not mentioned"."""

    # No defaults on purpose: the LLM must fill in every field, with null when unknown.
    amount_inr: int | None = Field(description="Money to invest, in whole rupees")
    horizon_years: float | None = Field(description="How many years the money can stay invested")
    risk_preference: Literal["low", "medium", "high"] | None = Field(
        description="How much risk the investor says they are comfortable with"
    )
    monthly_savings_rate: float | None = Field(
        description="Share of monthly income saved, from 0 to 1 (0.2 means 20%)"
    )
    income_is_stable: bool | None = Field(description="True if the investor has a steady income")
    existing_investments: list[Literal["equity", "debt", "commodity", "alternative"]] | None = (
        Field(description="Kinds of investments already held; [] if none")
    )
    emergency_fund_months: float | None = Field(
        description="Months of expenses kept aside for emergencies"
    )


# How each fact is asked for, in plain words.
FACT_QUESTIONS: dict[str, str] = {
    "amount_inr": "how much you want to invest",
    "horizon_years": "for how many years the money can stay invested",
    "risk_preference": "how much risk you are comfortable with (low, medium or high)",
    "monthly_savings_rate": "how much of your income you save each month",
    "income_is_stable": "whether your income is steady",
    "existing_investments": "what you already invest in (e.g. FDs, mutual funds, gold, or nothing)",
    "emergency_fund_months": "how many months of expenses you keep aside for emergencies",
}


def extract_facts(llm: BaseChatModel, messages: list[AnyMessage]) -> IntakeFacts:
    """Ask the LLM to fill in the 7 facts from everything the user has said so far."""
    structured = llm.with_structured_output(IntakeFacts)  # the reply must fit IntakeFacts
    facts = structured.invoke([SystemMessage(INTAKE_PROMPT), *messages])
    if not isinstance(facts, IntakeFacts):
        raise TypeError(f"Expected IntakeFacts from the LLM, got {type(facts).__name__}")
    return facts


def to_profile(facts: IntakeFacts) -> UserFinancialProfile:
    """The checked domain profile. Raises ValidationError if a fact is missing or impossible."""
    return UserFinancialProfile.model_validate(
        {
            "goal": {
                "amount_inr": facts.amount_inr,
                "horizon_years": facts.horizon_years,
                "risk_preference": facts.risk_preference,
            },
            "monthly_savings_rate": facts.monthly_savings_rate,
            "income_is_stable": facts.income_is_stable,
            "existing_investments": facts.existing_investments,
            "emergency_fund_months": facts.emergency_fund_months,
        }
    )


def find_problems(facts: IntakeFacts) -> list[str]:
    """What is still missing or impossible, in plain words. Empty when all 7 are usable.

    Example: savings of 20 (instead of 0.2) -> ["how much of your income you save each
    month (Input should be less than or equal to 1)"].
    """
    missing = [name for name in FACT_QUESTIONS if getattr(facts, name) is None]
    if missing:
        return [FACT_QUESTIONS[name] for name in missing]
    try:
        to_profile(facts)
    except ValidationError as error:
        return [f"{_fact_named_in(e['loc'])} ({e['msg']})" for e in error.errors()]
    return []


def _fact_named_in(location: tuple[int | str, ...]) -> str:
    """The plain-words fact for an error location, e.g. ("goal", "horizon_years") or
    ("existing_investments", 0) -> the question for that fact."""
    name = next(str(part) for part in location if str(part) in FACT_QUESTIONS)
    return FACT_QUESTIONS[name]


def question_for(problems: list[str]) -> str:
    """One friendly question listing everything we still need."""
    return "To work out your risk level, I also need to know: " + "; ".join(problems) + "."


def read_back(profile: UserFinancialProfile) -> str:
    """The profile in plain words, for the user to confirm. Priya's:

    "You want to invest ₹50,000 for 5 years, with low risk. You save 20% of your income,
    your income is steady, you already hold debt investments, and you keep 4 months of
    expenses aside. Is that right?"
    """
    goal = profile.goal
    years = f"{goal.horizon_years:g} year" + ("" if goal.horizon_years == 1 else "s")
    held = (
        "you already hold "
        + " and ".join(a.value for a in profile.existing_investments)
        + " investments"
        if profile.existing_investments
        else "you have no other investments"
    )
    return (
        f"You want to invest ₹{format_inr(goal.amount_inr)} for {years}, "
        f"with {goal.risk_preference.value} risk. "
        f"You save {round(profile.monthly_savings_rate * 100, 2):g}% of your income, "
        f"your income is {'steady' if profile.income_is_stable else 'not steady'}, {held}, "
        f"and you keep {profile.emergency_fund_months:g} months of expenses aside. "
        "Is that right?"
    )


def format_inr(amount: int) -> str:
    """Indian digit grouping: 50000 -> "50,000", 100000 -> "1,00,000", 12500000 -> "1,25,00,000"."""
    digits = str(amount)
    if len(digits) <= 3:
        return digits
    rest, last_three = digits[:-3], digits[-3:]
    pairs: list[str] = []
    while len(rest) > 2:
        pairs.insert(0, rest[-2:])
        rest = rest[:-2]
    return ",".join([rest, *pairs, last_three])
