# Fund data

These files are the inputs of the nightly refresh. Every value says where it came from and when,
because each one ends up as a citation next to a number shown to the user.

## `universe.csv`: the funds the system researches (v0.1)

One row per fund. 74 funds as of 2 Jan 2027: 21 equity, 53 debt.

| Column | Meaning | Example |
|---|---|---|
| `scheme_code` | AMFI scheme code (mfapi.in uses the same codes) | `120716` |
| `name` | scheme name as published | `UTI Nifty 50 Index Fund - Direct Plan - Growth` |
| `asset_class` | our bucket: `equity` or `debt` | `equity` |
| `category` | the scheme's official category, kept so anyone can check the list | `Other Scheme - Index Funds` |
| `source`, `as_of` | where the name and category came from, and when they were checked | `mfapi.in`, `2027-01-02` |
| `ter_percent` | Total Expense Ratio of the Direct plan, in %, exactly as published | `0.22` |
| `ter_source`, `ter_as_of` | where the TER came from, and its date | `AMFI TER disclosure, Direct Plan - Total TER`, `2026-12-31` |

### How the list was chosen

A fund is in the list only if it passes every rule:

1. **Direct Plan, Growth option.**
2. **v0.1 categories only.** Equity: Nifty 50 or BSE Sensex index funds (large companies only).
   Debt: liquid funds and short-duration funds. Credit-risk funds are left out.
3. **At least 3 years of NAVs** (the report cards use the last 3 years) and a NAV in the last 10 days,
   so closed or merged funds are left out.
4. **A TER from AMFI's TER disclosure** (month: December 2026), matched by scheme name. Funds whose name
   didn't match are left out, never guessed. A TER above 1% would be refused as suspicious (none was).
5. **One code per fund.** If the same fund appeared under several codes, the one with the longest
   history was kept.

## `risk_free_rate.csv`: the safe rate used for the Sharpe ratio

| Column | Meaning | Example |
|---|---|---|
| `rate_percent` | the rate, in % | `6.00` |
| `name` | which rate | `RBI Policy Repo Rate` |
| `source`, `as_of` | where it was read, and when | `rbi.org.in, Current Rates > Policy Rates`, `2027-01-02` |

The repo rate changes only at RBI policy meetings. When it changes, update this row and its date.
