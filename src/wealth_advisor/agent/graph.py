"""The research graph: the steps of a conversation and the arrows between them.

So far (T6.3) it holds the intake part. T6.4 adds risk, allocation and writing after it.

    START -> intake --(something missing or wrong)--> ask_missing --(answer)--> intake
                    \\
                     --(all 7 facts usable)--> confirm --(No + correction)--> intake
                                                       \\
                                                        --(Yes)--> END (profile saved)

ask_missing and confirm PAUSE the graph with interrupt(): it stops, the question is
shown to the user, and the graph continues from the same spot when they answer.
A checkpointer (a save point) remembers where each conversation stopped. Use
new_checkpointer(): it only lets our own listed types back out of a save point.

Replies the graph expects when it continues (Command(resume=...)):
    after ask_missing: the user's answer as text, e.g. "I save 20%, my job is steady, ..."
    after confirm:     {"confirmed": True}  or  {"confirmed": False, "correction": "it's 7 years"}
The Yes/No comes from a button, so no LLM has to guess whether "ok sure" means yes.
"""

from typing import Any, Literal

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt

from wealth_advisor.agent.intake import (
    extract_facts,
    find_problems,
    question_for,
    read_back,
    to_profile,
)
from wealth_advisor.agent.state import ResearchState

# Our own types that may be stored in a save point. A save point is read back into live
# Python objects, so only types on this list are allowed (like a building's guest list):
# anything else in a tampered save point is refused instead of being loaded.
# (The profile's Goal is stored inside the profile, so it needs no line of its own;
# enums are stored on their own, so they do.)
SAVED_TYPES: list[tuple[str, str]] = [
    ("wealth_advisor.agent.intake", "IntakeFacts"),
    ("wealth_advisor.domain.profile", "UserFinancialProfile"),
    ("wealth_advisor.domain.enums", "RiskPreference"),
    ("wealth_advisor.domain.enums", "AssetClass"),
]


def new_checkpointer() -> InMemorySaver:
    """A save point kept in memory (lost when the program stops; Postgres in v0.5)."""
    return InMemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=SAVED_TYPES))


def build_graph(
    llm: BaseChatModel, checkpointer: BaseCheckpointSaver[Any] | None = None
) -> CompiledStateGraph[ResearchState, None, ResearchState, ResearchState]:
    """The graph, using `llm` to understand the user (the app passes the INTAKE model).

    A checkpointer is needed for the pauses; the app and tests pass new_checkpointer().
    """

    def intake(state: ResearchState) -> dict[str, Any]:
        """Step 1 (LLM): read everything the user said and fill in the 7 facts."""
        facts = extract_facts(llm, state["messages"])
        return {"facts": facts, "problems": find_problems(facts)}

    def after_intake(state: ResearchState) -> Literal["ask_missing", "confirm"]:
        """Python decides the next step: ask again, or read the facts back."""
        return "ask_missing" if state["problems"] else "confirm"

    def ask_missing(state: ResearchState) -> dict[str, Any]:
        """PAUSE: ask for what is missing. The answer is added to the chat for intake."""
        answer = interrupt({"kind": "ask_missing", "message": question_for(state["problems"])})
        return {"messages": [HumanMessage(str(answer))]}

    def confirm(state: ResearchState) -> Command[Literal["intake", "__end__"]]:
        """PAUSE: read the facts back. Yes -> save the profile. No -> intake reads the fix."""
        profile = to_profile(state["facts"])  # find_problems already checked it works
        reply = interrupt({"kind": "confirm", "message": read_back(profile)})
        if reply.get("confirmed") is True:
            return Command(goto="__end__", update={"profile": profile})
        correction = str(reply.get("correction", "")).strip() or "That is not right."
        return Command(goto="intake", update={"messages": [HumanMessage(correction)]})

    graph = StateGraph(ResearchState)
    graph.add_node("intake", intake)
    graph.add_node("ask_missing", ask_missing)
    graph.add_node("confirm", confirm)
    graph.add_edge(START, "intake")
    graph.add_conditional_edges("intake", after_intake)
    graph.add_edge("ask_missing", "intake")
    return graph.compile(checkpointer=checkpointer)
