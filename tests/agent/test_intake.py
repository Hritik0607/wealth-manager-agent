"""Tests for intake: the graph pauses to ask and to confirm. The LLM is a fake (no cost)."""

from collections.abc import Sequence
from typing import Any

import pytest
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatResult
from langchain_core.runnables import Runnable, RunnableLambda
from langgraph.types import Command
from pydantic import BaseModel, Field

from wealth_advisor.agent.graph import build_graph, new_checkpointer
from wealth_advisor.agent.intake import INTAKE_PROMPT, IntakeFacts, format_inr, read_back
from wealth_advisor.domain.enums import AssetClass, RiskPreference
from wealth_advisor.domain.profile import UserFinancialProfile

PRIYA_SAYS = (
    "I have ₹50,000 to invest for 5 years and I don't like risk. I save about 20% of my "
    "salary, my job is steady, I have one FD and 4 months of emergency money."
)
PRIYA_SHORT = "I have ₹50,000 for 5 years and I don't like risk."
PRIYA_READ_BACK = (
    "You want to invest ₹50,000 for 5 years, with low risk. You save 20% of your income, "
    "your income is steady, you already hold debt investments, and you keep 4 months of "
    "expenses aside. Is that right?"
)


def _facts(**changes: Any) -> IntakeFacts:
    """Priya's 7 facts as the LLM would return them, with any changes applied."""
    facts: dict[str, Any] = {
        "amount_inr": 50_000,
        "horizon_years": 5,
        "risk_preference": "low",
        "monthly_savings_rate": 0.2,
        "income_is_stable": True,
        "existing_investments": ["debt"],
        "emergency_fund_months": 4,
    }
    return IntakeFacts(**{**facts, **changes})


ONLY_THE_GOAL = _facts(
    monthly_savings_rate=None,
    income_is_stable=None,
    existing_investments=None,
    emergency_fund_months=None,
)


class FakeIntakeLlm(BaseChatModel):
    """Stands in for the real LLM: returns prepared IntakeFacts, one per call, and keeps
    every list of messages it was sent, so tests can check what the LLM was shown."""

    replies: list[IntakeFacts]
    seen: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "fake-intake"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise NotImplementedError("Intake only uses with_structured_output")

    def with_structured_output(  # type: ignore[override]
        self, schema: Any, **kwargs: Any
    ) -> Runnable[Sequence[BaseMessage], IntakeFacts]:
        def answer(messages: Sequence[BaseMessage]) -> IntakeFacts:
            self.seen.append(list(messages))
            return self.replies.pop(0)

        return RunnableLambda(answer)


class Conversation:
    """One user talking to the graph: start it, then answer each pause."""

    def __init__(self, *replies: IntakeFacts) -> None:
        self.llm = FakeIntakeLlm(replies=list(replies))
        self.graph = build_graph(self.llm, checkpointer=new_checkpointer())
        self.config: Any = {"configurable": {"thread_id": "priya"}}

    def start(self, text: str) -> dict[str, Any]:
        return self.graph.invoke({"messages": [HumanMessage(text)]}, self.config)

    def answer(self, reply: object) -> dict[str, Any]:
        return self.graph.invoke(Command(resume=reply), self.config)


def _pause(result: dict[str, Any]) -> dict[str, str]:
    """What the graph is asking the user, e.g. {"kind": "confirm", "message": "..."}."""
    value: dict[str, str] = result["__interrupt__"][0].value
    return value


# ---------- Priya says everything at once ----------


def test_priyas_sentence_is_read_back_for_confirmation() -> None:
    chat = Conversation(_facts())

    paused = chat.start(PRIYA_SAYS)

    assert _pause(paused) == {"kind": "confirm", "message": PRIYA_READ_BACK}
    assert "profile" not in paused  # nothing is saved before she says yes


def test_yes_saves_priyas_profile(priya: UserFinancialProfile) -> None:
    chat = Conversation(_facts())
    chat.start(PRIYA_SAYS)

    done = chat.answer({"confirmed": True})

    assert done["profile"] == priya
    assert "__interrupt__" not in done  # finished: nothing more to ask


def test_the_llm_gets_the_rules_first_then_the_users_words() -> None:
    chat = Conversation(_facts())

    chat.start(PRIYA_SAYS)

    [sent] = chat.llm.seen
    assert sent[0] == SystemMessage(INTAKE_PROMPT)
    assert [m.content for m in sent[1:]] == [PRIYA_SAYS]


# ---------- something is missing or wrong ----------


def test_missing_facts_are_asked_for_not_guessed() -> None:
    chat = Conversation(ONLY_THE_GOAL)

    paused = chat.start(PRIYA_SHORT)

    assert _pause(paused) == {
        "kind": "ask_missing",
        "message": "To work out your risk level, I also need to know: "
        "how much of your income you save each month; whether your income is steady; "
        "what you already invest in (e.g. FDs, mutual funds, gold, or nothing); "
        "how many months of expenses you keep aside for emergencies.",
    }


def test_the_answer_is_read_together_with_the_first_message(
    priya: UserFinancialProfile,
) -> None:
    chat = Conversation(ONLY_THE_GOAL, _facts())
    chat.start(PRIYA_SHORT)
    answer = "I save 20%, my job is steady, I have one FD and 4 months of savings."

    paused = chat.answer(answer)

    assert [m.content for m in chat.llm.seen[1][1:]] == [PRIYA_SHORT, answer]
    assert _pause(paused) == {"kind": "confirm", "message": PRIYA_READ_BACK}
    assert chat.answer({"confirmed": True})["profile"] == priya


def test_an_impossible_fact_is_asked_for_again() -> None:
    chat = Conversation(_facts(monthly_savings_rate=20))  # 20 instead of 0.2

    paused = chat.start(PRIYA_SAYS)

    assert _pause(paused) == {
        "kind": "ask_missing",
        "message": "To work out your risk level, I also need to know: how much of your "
        "income you save each month (Input should be less than or equal to 1).",
    }


# ---------- "No, that's not right" ----------


def test_no_with_a_correction_reads_the_facts_again() -> None:
    chat = Conversation(_facts(), _facts(horizon_years=7))
    chat.start(PRIYA_SAYS)

    paused = chat.answer({"confirmed": False, "correction": "It's 7 years, not 5."})

    assert chat.llm.seen[1][-1].content == "It's 7 years, not 5."  # the fix is read last
    assert "for 7 years" in _pause(paused)["message"]
    assert chat.answer({"confirmed": True})["profile"].goal.horizon_years == 7


def test_no_without_words_still_asks_again() -> None:
    chat = Conversation(_facts(), _facts())
    chat.start(PRIYA_SAYS)

    paused = chat.answer({"confirmed": False})

    assert chat.llm.seen[1][-1].content == "That is not right."
    assert _pause(paused)["kind"] == "confirm"


# ---------- the save point ----------


class NotOnTheList(BaseModel):
    secret: str


def test_the_save_point_refuses_a_type_not_on_its_list() -> None:
    serde = new_checkpointer().serde

    loaded = serde.loads_typed(serde.dumps_typed({"value": NotOnTheList(secret="x")}))

    assert loaded == {"value": {"secret": "x"}}  # plain data only: no object is rebuilt


@pytest.mark.parametrize(
    "value",
    [
        _facts(),
        UserFinancialProfile.model_validate(
            {
                "goal": {"amount_inr": 50_000, "horizon_years": 5, "risk_preference": "low"},
                "monthly_savings_rate": 0.2,
                "income_is_stable": True,
                "emergency_fund_months": 4,
            }
        ),
        RiskPreference.LOW,
        AssetClass.DEBT,
    ],
    ids=["IntakeFacts", "UserFinancialProfile", "RiskPreference", "AssetClass"],
)
def test_each_listed_type_comes_back_as_itself(value: object) -> None:
    serde = new_checkpointer().serde

    loaded = serde.loads_typed(serde.dumps_typed(value))

    assert type(loaded) is type(value)
    assert loaded == value


def test_our_types_come_back_from_the_save_point_as_real_objects(
    priya: UserFinancialProfile,
) -> None:
    # Every pause stores the notebook in the save point and reads it back. If one of our
    # types were missing from SAVED_TYPES, it would come back as a plain dict.
    chat = Conversation(ONLY_THE_GOAL, _facts(), _facts())
    chat.start(PRIYA_SHORT)
    chat.answer("I save 20%, my job is steady, I have one FD and 4 months of savings.")
    chat.answer({"confirmed": False, "correction": "Please check again."})

    chat.answer({"confirmed": True})

    saved = chat.graph.get_state(chat.config).values  # read back from the save point
    assert isinstance(saved["facts"], IntakeFacts)
    assert isinstance(saved["profile"], UserFinancialProfile)
    assert saved["profile"] == priya


# ---------- the read-back wording ----------


def test_read_back_wording_for_other_answers(priya: UserFinancialProfile) -> None:
    other = priya.model_copy(
        update={
            "goal": priya.goal.model_copy(update={"horizon_years": 1, "amount_inr": 250_000}),
            "income_is_stable": False,
            "existing_investments": (),
            "monthly_savings_rate": 0.125,
        }
    )

    text = read_back(other)

    assert "invest ₹2,50,000 for 1 year," in text
    assert "You save 12.5% of your income" in text
    assert "your income is not steady, you have no other investments," in text


@pytest.mark.parametrize(
    ("amount", "shown"),
    [(999, "999"), (50_000, "50,000"), (100_000, "1,00,000"), (12_500_000, "1,25,00,000")],
)
def test_rupees_use_indian_digit_grouping(amount: int, shown: str) -> None:
    assert format_inr(amount) == shown
