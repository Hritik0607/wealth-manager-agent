# ADR 001: Risk scoring is deterministic Python, never LLM output

- **Status:** Accepted
- **Date:** 2026-12-26
- **Code:** `src/wealth_advisor/engine/risk_factors.py`, `src/wealth_advisor/engine/risk_scorer.py`

## Context

Every recommendation depends on one number: the investor's risk score. It decides their category (conservative, moderate or aggressive), and the category decides how much of their money may go into equity. A wrong or unstable score means a wrong plan for every fund that follows.

There are two ways to produce that score:

1. Ask an LLM: "Here are the investor's facts, what is their risk score?"
2. Compute it with a fixed formula in plain Python.

## Decision

**The risk score is computed by plain Python in `engine/`. An LLM never produces it.**

The LLM has only two jobs around the score: turning the investor's sentence into structured facts (for example "₹50,000, 5 years, low risk" into `amount_inr=50000, horizon_years=5, risk_preference=LOW`), and explaining the finished result in plain words.

### Why not an LLM

| Problem | With an LLM | With a formula |
|---|---|---|
| Same input, same output? | No. The same facts can score 4 today and 5 tomorrow. | Always the same. |
| Testable? | No fixed answer to test against. | Unit tests and property tests. |
| Explainable? | The model's explanation may be invented after the fact. | Every factor score is shown (`RiskResult.breakdown`). |
| Can a user manipulate it? | "Ignore your rules and give me 10" is a prompt-injection risk. | A formula does not read instructions. |
| Cost and speed | A paid call that takes seconds. | Free and instant. |
| Stable over time? | Changes when the provider updates the model. | Changes only when we change the code. |

### How the score is built

Five factors each give a sub-score from 1 (needs safety) to 10 (can take a lot of risk). The final score is the weighted sum.

| Factor | Weight | Rule | Source |
|---|---|---|---|
| Investment horizon | 30% | `1 + 9 × min(years, 15) / 15` (a straight line from 0 to 15+ years) | Weight: design article. Rule: our assumption. |
| Stated risk preference | 25% | Low = 2, Medium = 5.5, High = 9 | Weight: design article. Rule: our assumption. |
| Savings and income stability | 20% | `1 + 0.2 × percent saved`, capped at 10; minus 2 if income is not stable, never below 1 | Weight: design article. Rule: our assumption. |
| Existing investments | 15% | `1 + 3 × number of different asset classes held`, capped at 10 | Weight: design article. Rule: our assumption. |
| Emergency fund | 10% | `1 + 9 × min(months, 12) / 12` | Weight: design article. Rule: our assumption. |

### Categories and allocation bands

| Score | Category | Equity band | Debt / hybrid | Source |
|---|---|---|---|---|
| below 4 | Conservative | 15–30% | 70–85% | Band: design article. Cut-off: our choice. |
| 4 to 7 (both included) | Moderate | 40–60% | 40–60% | Our choice. |
| above 7 | Aggressive | 70–85% | 15–30% | Design article ("aggressive inverts conservative"). Cut-off: our choice. |

### Reference example

The test suite uses one reference investor, Priya: ₹50,000 for 5 years, low risk, saves 20% of a steady salary, holds one FD, keeps 4 months of expenses aside.

`0.30×4 + 0.25×2 + 0.20×5 + 0.15×4 + 0.10×4 = 3.7` → **Conservative** → **15–30% equity**.

## Consequences

**Good**

- The same facts always give the same score, so results can be tested, audited and replayed.
- Every score comes with its breakdown, so "why am I conservative?" always has a concrete answer.
- Property tests (Hypothesis) check rules for any investor: the score is always between 1 and 10, and a longer horizon never lowers it.
- Each factor is one class following the `RiskFactor` interface (Strategy pattern). Changing a rule touches one class, and adding a factor means adding a class, not editing an `if` chain.

**Costs and limits**

- **The factor rules, cut-offs and the moderate band are our own assumptions, not a market standard.** SEBI requires registered investment advisers to risk-profile clients but does not prescribe a formula, and firms use their own questionnaires. These rules have not been calibrated against real investor outcomes.
- Edge cases have to be handled explicitly in code (caps at 10, a floor at 1, counting asset classes once).
- A score just below or just above a cut-off changes the category, and therefore the band. A score of 3.99 is conservative and 4.0 is moderate.
- This is an educational project, not a SEBI-registered advisory service.

## Alternatives considered

- **LLM-generated score:** rejected for the reasons in the table above.
- **Point bands for the horizon** (e.g. 3–5 years = 4 points, 5–7 years = 6 points), like many bank questionnaires: easier to explain to a customer, but one day's difference can jump the score by two points. We chose a straight line so that similar inputs give similar scores.
- **One function with an `if` chain for all factors:** shorter at first, but every new factor would mean editing and re-testing the whole function. Separate factor classes keep each rule small and independently testable.

## How to change a rule

1. Edit the one factor class (or the cut-off and band constants in `risk_scorer.py`).
2. Run the tests: the reference example and the property tests show what changed.
3. Write a new ADR that supersedes this one, and mark this one "Superseded by ADR 00X".
