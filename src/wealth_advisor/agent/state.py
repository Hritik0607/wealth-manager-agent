"""The graph's state: one shared notebook that every step reads and writes.

Think of a patient's file passed from desk to desk in a clinic. The receptionist writes
down what the patient said; the doctor reads it and adds a diagnosis; nobody re-asks.
Here, each step of the graph returns only the lines it adds, and LangGraph updates the file.

For Priya, after intake and her "Yes", the notebook holds:
    messages  ["I have ₹50,000 to invest for 5 years and I don't like risk. ..."]
    facts     IntakeFacts(amount_inr=50000, horizon_years=5, risk_preference="low", ...)
    problems  []                    (nothing missing or wrong)
    profile   UserFinancialProfile(...)   (set only after she confirms)
"""

from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

from wealth_advisor.agent.intake import IntakeFacts
from wealth_advisor.domain.profile import UserFinancialProfile


class ResearchState(TypedDict, total=False):
    """Everything the graph knows about one conversation. total=False: lines start empty."""

    # What the user typed, in order. add_messages means a step's new messages are
    # ADDED to the list (like a chat), instead of replacing it.
    messages: Annotated[list[AnyMessage], add_messages]
    facts: IntakeFacts  # the 7 facts as the LLM understood them (any may be None)
    problems: list[str]  # missing or impossible facts, in plain words
    profile: UserFinancialProfile  # the confirmed profile: set only after the user says yes
