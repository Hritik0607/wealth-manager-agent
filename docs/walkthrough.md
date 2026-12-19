# Following Priya through the system

This document explains every part of the Wealth Research Agent through **one example**, from the moment she types her question to the moment she sees cited fund suggestions. Every box in the [v0.1 diagram](architecture/v0.1.png) has a section here, in the order her request travels.

> Educational project. Nothing here is investment advice.

## Priya, our running example

| | |
|---|---|
| **What she types** | "I have ₹50,000 to invest for 5 years. I don't want much risk." |
| **Expected risk score** | 3.7 out of 10 → **Conservative** |
| **Expected equity band** | 15–30% equity, the rest in debt and other low-risk assets |

Her full answers (age, savings, existing investments) are added in US-2, when her profile is built in code. The same values are used in every test, so the numbers in this document are the same numbers the tests check.

## How each section is written

Every box gets the same five parts:

1. **What:** what this box is.
2. **Why:** what would go wrong without it.
3. **Priya here:** what goes in and what comes out, with her real values.
4. **Code:** the files, and the lines that do real work, explained.
5. **Proof:** the test that checks it, using Priya's numbers.

Sections marked *not built yet* are filled in by the task that builds that box.

---

## 0. Project foundation

**What:** the Python package (`src/wealth_advisor`), its config (`pyproject.toml`) and the tooling that checks every change.

**Why:** every other box is code inside this package. Without a reproducible setup, "it works on my machine" bugs creep in, and nobody can trust that a change was checked.

**Priya here:** she never touches this layer. It is the ground everything else stands on.

**Code:**

| File | What it does |
|---|---|
| `pyproject.toml` | One place for the project's name, version, Python version, dependencies and tool settings. |
| `.python-version` | Pins Python 3.12, so every machine uses the same version. |
| `uv.lock` | Pins the exact version of every installed package, so `uv sync` builds the same environment everywhere. |
| `src/wealth_advisor/__init__.py` | Makes `wealth_advisor` a package. `__version__` is read from the installed package metadata, so the version is written only once, in `pyproject.toml`. |
| `.gitignore` | Keeps the virtual environment, caches and `.env` (secrets) out of git. |
| `[tool.ruff]` in `pyproject.toml` | **ruff** is the linter and formatter. It finds likely bugs (unused imports, mutable default arguments) and formats every file the same way, so code reviews are about logic, not spacing. |
| `[tool.mypy]` in `pyproject.toml` | **mypy** checks type hints without running the code. `domain/` and `engine/`, where all the money maths lives, get the strictest settings: every function there must be fully typed. |
| `.pre-commit-config.yaml` | Runs file hygiene checks, ruff and mypy automatically on every `git commit`. If a check fails or fixes a file, the commit is stopped, so bad code never enters history. |
| `src/wealth_advisor/config.py` | One typed `Settings` object holds all configuration. Values come from `WEALTH_*` environment variables, then `.env`, then defaults, and invalid values are rejected at startup instead of failing later. `database_url` is a `SecretStr`, so printing or logging the settings shows `**********`, never the password. |
| `.env.example` | Documents every setting with a safe example value. You copy it to `.env` (git-ignored) and put real values there. |
| `.github/workflows/ci.yml` | **CI** runs the same checks (ruff, mypy, pytest) on a clean GitHub machine after every push. Pre-commit can be skipped on a laptop; CI cannot, so it is the final gate before a merge. The badge at the top of the README shows the result for `main`. |

The code lives under `src/`, not at the repo root. That way tests can only import the package as installed, so a packaging mistake fails a test locally instead of breaking a deployment later.

Nothing in the code reads `os.environ` directly. `get_settings()` builds the settings once at the program's entry point, and everything below receives the `Settings` object as an argument (dependency injection). Tests build their own `Settings(...)` with exactly the values they need, without touching the real environment.

The pre-commit hooks run ruff and mypy through `uv run`, so they use exactly the versions pinned in `uv.lock`, the same versions CI uses. There is no "passes locally, fails in CI" because of a version mismatch.

**Proof:**

- `tests/test_smoke.py` imports the package and checks that it has a version. If this test fails, nothing else can work.
- Commit a file like `def add( a,b ): return a+b` with an unused import: the hooks remove the import, reformat the code, and stop the commit until the fixed file is staged again.
- `tests/test_config.py` checks that an environment variable overrides `.env`, `.env` overrides the default, an invalid value like `WEALTH_APP_ENV=staging` is rejected, and the database password never appears when the settings are printed.
- Push a branch: the **Actions** tab on GitHub shows the CI run, and a green check appears next to the commit.

---

## 1. Investor and Streamlit UI

*Not built yet (US-8).*

## 2. Cost guard

*Not built yet (US-8).*

## 3. Step 1: Intake (LLM)

*Not built yet (US-6).*

## 4. Step 2: Profile (Python)

*Not built yet (US-2, US-3, US-6).*

## 5. Step 3: MF research (LLM) and agent tools

*Not built yet (US-6).*

## 6. Step 4: Allocate (Python)

*Not built yet (US-4, US-6).*

## 7. Step 5: Write (LLM)

*Not built yet (US-6).*

## 8. Step 6: Validate (Python)

*Not built yet (US-7).*

## 9. Step 7: Disclose (Python)

*Not built yet (US-7).*

## 10. Domain services

### Risk engine

*Not built yet (US-3).*

### Fund metrics

*Not built yet (US-4).*

### Allocator

*Not built yet (US-4).*

### Drift calculator

*Not built yet (US-4). Built and tested in v0.1, but nothing in Priya's v0.1 request calls it. It is first used by the daily review cycle in v0.5.*

## 11. Data access and storage

*Not built yet (US-5).*

## 12. Nightly NAV refresh

*Not built yet (US-9).*
