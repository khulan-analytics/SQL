# Freddie Mac Mortgage Credit Performance (SQL + Streamlit)

Loan-level credit analysis of 50,000 Freddie Mac single-family mortgages originated in 2025 (541,883 monthly observations, $17.5B original balance). The pipeline is written in **SQL (DuckDB)**, from raw files to data-quality checks to analysis, with an interactive **Streamlit** dashboard on top.

**Live dashboard:** [add your Streamlit app link here]

## Key findings

- **Credit score is the strongest separator of risk.** Borrowers scored below 680 are 6.7% of loans, yet 2.55% of them reached 60+ days late versus 0.20% of borrowers scored 760+ (about 13x).
- **60 days late is the tipping point.** 58% of 30-day-late loans are current the next month. At 60 days late only 25% cure and 47% roll to 90+.
- **Leverage and income burden compound.** Loans with LTV above 90 and DTI of 41-50 reached 60+ days late 1.05% of the time, versus 0.16% for DTI 30 or less and LTV 61-80.
- **Overall performance is healthy.** 99.7% of current loans stay current the next month, and about 0.5% of loans were 60+ days late by month 12.
- **Prepayment:** 17.6% of Q1 2025 loans have paid off versus 2.4% of Q4 (largely a seasoning effect).

| Credit score | Loans | Ever 30+ days late | Ever 60+ | Ever 90+ |
|---|---|---|---|---|
| Below 680 | 3,366 | 7.87% | 2.55% | 1.34% |
| 680-719 | 6,497 | 4.37% | 1.11% | 0.65% |
| 720-759 | 12,011 | 2.81% | 0.52% | 0.29% |
| 760+ | 28,103 | 1.46% | 0.20% | 0.10% |

| This month \ Next month | Current | 30 days | 60 days | 90+ days |
|---|---|---|---|---|
| Current | 99.70% | 0.30% | 0.00% | 0.00% |
| 30 days late | 58.28% | 25.32% | 15.95% | 0.45% |
| 60 days late | 25.08% | 7.95% | 19.88% | 47.09% |
| 90+ days late | 13.90% | 1.74% | 3.47% | 80.89% |

## Dashboard

The Streamlit app reads `freddie.duckdb` and has six tabs: credit score, roll rates, early delinquency by vintage, prepayment, DTI/LTV risk grid, and data-quality checks. A sidebar filter selects origination vintages.

## How SQL is used

| File | What it does | Techniques |
|---|---|---|
| `01_load.sql` | Loads the pipe-delimited files (no header row) and names the columns | `read_csv`, wildcard paths (works with more quarters), `all_varchar` |
| `02_clean.sql` | Builds typed `loans` and `loan_months` tables, a vintage field, data-quality checks, and the `loan_panel` view | `TRY_CAST`, `NULLIF` for sentinel codes (9999, 999, 99), `try_strptime`, `CASE`, `UNION ALL`, joins, views |
| `03_analysis.sql` | Portfolio queries | CTEs, window functions (`LEAD` for roll rates), conditional aggregation, `FILTER`, joins |
| `run_all.py` | Builds `freddie.duckdb` by running the SQL files in order | Python + DuckDB |

A few choices worth noting:
- Everything loads as text first, so identifiers are never altered, and typing happens in the cleaning step.
- Sentinel "not available" codes become real `NULL`s so they do not distort averages.
- A `dq_checks` view runs on every build: loans with no performance rows, orphan rows, duplicate loans and loan-months, vintage vs first-payment year, and credit scores outside 300-850. The only nonzero result is 4 loans with no performance rows, which is expected in a random sample.
- Roll rates use `LEAD` over each loan's monthly history, so no self-join is needed.

## Run it locally

```
pip install -r requirements.txt
python run_all.py          # rebuilds freddie.duckdb from the files in data/ (optional)
streamlit run app.py
```

To rebuild from source, download the Freddie Mac Single-Family Loan-Level sample files and put them in a `data/` folder named like `*orig*.txt` and `*perf*.txt`.

## Project structure

```
app.py              Streamlit dashboard
freddie.duckdb      Cleaned database (derived from the sample files)
01_load.sql         Load raw files
02_clean.sql        Clean, type, validate, build loan_panel
03_analysis.sql     Analysis queries
run_all.py          Builds the database
requirements.txt    Python dependencies
```

## Data

Source: [Freddie Mac Single-Family Loan-Level Dataset](https://www.freddiemac.com/research/datasets/sf-loanlevel-dataset) (2025 sample files). The raw files are not included in this repository; `freddie.duckdb` is derived from them. Check Freddie Mac's terms of use before redistributing any data.

## Limitations

- **Sample, not the full portfolio.** Rates describe this random sample.
- **Short seasoning.** All loans were originated in 2025 (average age 5.6 months, maximum 17), so defaults and losses are rare. Later vintages' early-delinquency figures are lower bounds.
- **Descriptive, not causal.** The analysis does not control for other borrower characteristics at the same time.
- **Definitions matter.** Rates are "share of loans that ever reached a status", which grows with seasoning.
- **To verify against the user guide for this release:** the column mapping (performance columns 33 and 35 are unlabeled, and column 34 is labeled `servicer_name` from its values), the sentinel codes, and zero-balance code `01` meaning paid off.

## Next steps

- Load older vintages (for example 2006-2008 vs 2012-2014) with the same SQL to compare default curves across credit cycles.
- Add cumulative default by vintage and loss severity.
- Add a multivariate model (for example logistic regression on score, LTV and DTI) to separate overlapping effects.
