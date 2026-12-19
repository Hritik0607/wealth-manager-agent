# Wealth Research Agent

[![CI](https://github.com/Hritik0607/wealth-manager-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Hritik0607/wealth-manager-agent/actions/workflows/ci.yml)

An agentic research assistant for Indian investors. You describe a goal in plain language ("₹50,000 for 5 years, low risk"), and it researches funds and suggests an allocation in which **every number carries its source and date**. The LLM reasons and explains. Deterministic Python does all the calculations.

> **Educational project, not investment advice.** It uses free public data and is not registered with SEBI.

**Status:** v0.1 in development.

## Architecture

![Target architecture](docs/architecture/target.png)

- [v0.1 request flow](docs/architecture/v0.1.png): what the first release builds, coloured by whether the LLM or Python does each step.
- [Walkthrough](docs/walkthrough.md): every part of the system explained through one running example.

## Run locally

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync                      # create .venv and install the locked dependencies
uv run pre-commit install    # run ruff + mypy on every commit
uv run pytest                # run the tests
```
