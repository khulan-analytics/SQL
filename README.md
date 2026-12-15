# Freddie Mac Mortgage Credit Performance

This project looks at how 50,000 Freddie Mac mortgages originated in 2025 have performed so far (about 542,000 monthly loan records, $17.5B of original balance). The question I wanted to answer is simple: which loans go bad early, and how quickly do they get worse?

I did the loading, cleaning, validation and analysis in SQL with DuckDB, then built a Streamlit dashboard so the results are easy to explore.

Live dashboard: [https://gitsqpl.streamlit.app/]

## What I found

Credit score separates risk better than anything else in the data. Borrowers scored under 680 make up under 7% of the sample, but 2.55% of them have been 60 or more days late at some point, compared with 0.20% of borrowers scored 760 and up. That is about 13 times higher.

| Credit score | Loans | Ever 30+ days late | Ever 60+ | Ever 90+ |
|---|---|---|---|---|
| Under 680 | 3,366 | 7.87% | 2.55% | 1.34% |
| 680-719 | 6,497 | 4.37% | 1.11% | 0.65% |
| 720-759 | 12,011 | 2.81% | 0.52% | 0.29% |
| 760+ | 28,103 | 1.46% | 0.20% | 0.10% |

A loan that is one payment behind usually recovers. 58% are current again the next month. At two payments behind, only 25% recover and 47% slide to 90+ days, so the 60-day mark looks like the point where intervention matters most.

| This month / Next month | Current | 30 days | 60 days | 90+ days |
|---|---|---|---|---|
| Current | 99.70% | 0.30% | 0.00% | 0.00% |
| 30 days late | 58.28% | 25.32% | 15.95% | 0.45% |
| 60 days late | 25.08% | 7.95% | 19.88% | 47.09% |
| 90+ days late | 13.90% | 1.74% | 3.47% | 80.89% |

High LTV and high DTI together are worse than either alone. Loans with an LTV above 90 and a DTI of 41-50 reached 60+ days late 1.05% of the time, versus 0.16% for loans with a DTI of 30 or less and an LTV of 61-80.

Overall the sample is healthy. 99.7% of current loans stay current the next month, and about 0.5% of loans were 60+ days late by month 12. Prepayment is already visible: 17.6% of Q1 loans have paid off against 2.4% of Q4 loans, though that mostly reflects that Q1 loans are older.

## How I built it

The whole pipeline is SQL. Python only runs the files in order.

- `01_load.sql` loads the raw files. They are pipe-delimited with no header row, so I name the columns here. Everything loads as text first so ZIP codes and loan IDs are not altered, and I convert types afterward. The file pattern uses wildcards, so adding more quarters needs no code changes.
- `02_clean.sql` builds typed `loans` and `loan_months` tables. Freddie Mac codes missing values as 9999 or 999, so I turn those into NULLs to keep them out of the averages. It also derives each loan's vintage from its ID and builds a `loan_panel` view with one row per loan per month.
- `03_analysis.sql` holds the portfolio queries. For roll rates I used the `LEAD` window function to compare each loan's status with its next month, which avoids a self-join. Delinquency rates use conditional aggregation over each loan's worst status.
- `run_all.py` builds `freddie.duckdb` and prints the data-quality checks.

I also wrote a `dq_checks` view that runs on every build. It looks for loans with no performance rows, orphan rows, duplicate loans and loan-months, a mismatch between vintage and first payment year, and credit scores outside 300-850. The only nonzero result is 4 loans with no performance rows, which is expected in a random sample.

## Running it

```
pip install -r requirements.txt
streamlit run app.py
```

To rebuild the database from the source files, download the Freddie Mac Single-Family Loan-Level sample, put the files in a `data/` folder with names that match `*orig*.txt` and `*perf*.txt`, and run `python run_all.py` first.

## Files

```
app.py              Streamlit dashboard
freddie.duckdb      cleaned database built from the sample files
01_load.sql         load raw files
02_clean.sql        clean, type, validate, build loan_panel
03_analysis.sql     analysis queries
run_all.py          builds the database
requirements.txt    dependencies
```

## Data

The source is the [Freddie Mac Single-Family Loan-Level Dataset](https://www.freddiemac.com/research/datasets/sf-loanlevel-dataset), 2025 sample files. The raw files are not in this repo, only the database derived from them. Check Freddie Mac's terms of use before redistributing anything.

## Caveats

- This is a random sample, so the rates describe the sample and not the full portfolio.
- Every loan was originated in 2025 (average age under 6 months), so defaults and losses are still rare. The early-delinquency figures for the newer vintages are lower bounds.
- The analysis is descriptive. It does not control for borrower characteristics at the same time, so none of it shows cause and effect.
- "Ever late" rates grow with seasoning, so they should not be compared across vintages of different ages.
- Still to confirm against the user guide for this release: the column names (performance columns 33 and 35 are unlabeled, and column 34 is named `servicer_name` only because its values look like company names), the missing-value codes, and zero-balance code 01 meaning paid off.

## Next

I want to run the same SQL on older vintages, such as 2006-2008 against 2012-2014, to compare default curves across credit cycles. After that I would add cumulative default and loss severity, and a regression model to separate the effects of score, LTV and DTI.
