"""Freddie Mac loan-level credit performance dashboard.

Reads freddie.duckdb (built by run_all.py) and visualizes delinquency,
roll rates, early-default curves, prepayment, and a DTI/LTV risk grid.

Run:  streamlit run app.py
"""
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st

DB_PATH = Path(__file__).resolve().parent / "freddie.duckdb"

st.set_page_config(
    page_title="Freddie Mac Credit Performance",
    page_icon="🏠",
    layout="wide",
)

DELQ_LABELS = {0: "Current", 1: "30 days", 2: "60 days", 3: "90+ days"}
SCORE_ORDER = ["<680", "680-719", "720-759", "760+"]
DTI_ORDER = ["<=30", "31-40", "41-50", ">50"]
LTV_ORDER = ["<=60", "61-80", "81-90", ">90"]


# --------------------------------------------------------------------------
# Data access
# --------------------------------------------------------------------------
@st.cache_resource
def get_con(path: str) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(path, read_only=True)


@st.cache_data(show_spinner=False)
def run(sql: str, vintages: tuple | None = None) -> pd.DataFrame:
    """Run a query. If `vintages` is given, the SQL's single ? is bound to it."""
    cur = get_con(str(DB_PATH)).cursor()
    if vintages is None:
        return cur.execute(sql).fetchdf()
    return cur.execute(sql, [list(vintages)]).fetchdf()


if not DB_PATH.exists():
    st.error(
        "freddie.duckdb not found next to app.py. Run `python run_all.py` "
        "first to build it from your Freddie Mac files."
    )
    st.stop()

# --------------------------------------------------------------------------
# Sidebar filters
# --------------------------------------------------------------------------
all_vintages = run("SELECT DISTINCT vintage FROM loans ORDER BY 1")["vintage"].tolist()

st.sidebar.header("Filters")
selected = st.sidebar.multiselect("Origination vintage", all_vintages, default=all_vintages)
min_cell = st.sidebar.slider(
    "Min loans per heatmap cell", 1, 200, 10,
    help="Cells with fewer loans are hidden because their rates are noisy.",
)
if not selected:
    st.warning("Select at least one vintage in the sidebar.")
    st.stop()
V = tuple(selected)

st.sidebar.caption(
    "Rates describe the loaded sample, not the whole Freddie Mac portfolio."
)

# --------------------------------------------------------------------------
# Header + KPIs
# --------------------------------------------------------------------------
st.title("Freddie Mac Single-Family Loan Performance")
st.caption("Loan-level credit analysis built with SQL (DuckDB) and Streamlit")

kpi = run(
    """
    SELECT COUNT(*) AS loans,
           AVG(credit_score) AS avg_score,
           AVG(ltv) AS avg_ltv,
           AVG(dti) AS avg_dti,
           SUM(orig_upb) / 1e9 AS upb_bn
    FROM loans WHERE list_contains(?, vintage)
    """,
    V,
).iloc[0]
months = run(
    "SELECT COUNT(*) AS n FROM loan_panel WHERE list_contains(?, vintage)", V
).iloc[0]["n"]

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Loans", f"{int(kpi['loans']):,}")
c2.metric("Loan-months", f"{int(months):,}")
c3.metric("Avg credit score", f"{kpi['avg_score']:.0f}")
c4.metric("Avg LTV / DTI", f"{kpi['avg_ltv']:.0f} / {kpi['avg_dti']:.0f}")
c5.metric("Original UPB", f"${kpi['upb_bn']:.2f}B")

tab_credit, tab_roll, tab_curve, tab_prepay, tab_grid, tab_dq = st.tabs(
    [
        "Credit score",
        "Roll rates",
        "Early delinquency",
        "Prepayment",
        "DTI / LTV grid",
        "Data quality",
    ]
)

# --------------------------------------------------------------------------
# 1. Delinquency by credit score band
# --------------------------------------------------------------------------
with tab_credit:
    st.subheader("Share of loans ever delinquent, by credit score band")
    df = run(
        """
        WITH loan_level AS (
            SELECT loan_seq_no,
                   CASE WHEN credit_score < 680 THEN '<680'
                        WHEN credit_score < 720 THEN '680-719'
                        WHEN credit_score < 760 THEN '720-759'
                        ELSE '760+' END AS score_band,
                   MAX(delq_months) AS worst
            FROM loan_panel
            WHERE list_contains(?, vintage) AND credit_score IS NOT NULL
            GROUP BY 1, 2
        )
        SELECT score_band,
               COUNT(*) AS loans,
               100.0 * AVG((worst >= 1)::INT) AS "30+ days",
               100.0 * AVG((worst >= 2)::INT) AS "60+ days",
               100.0 * AVG((worst >= 3)::INT) AS "90+ days"
        FROM loan_level GROUP BY 1
        """,
        V,
    )
    long = df.melt(
        id_vars=["score_band", "loans"],
        value_vars=["30+ days", "60+ days", "90+ days"],
        var_name="Severity",
        value_name="pct",
    )
    fig = px.bar(
        long, x="score_band", y="pct", color="Severity", barmode="group",
        category_orders={"score_band": SCORE_ORDER},
        labels={"score_band": "Credit score at origination", "pct": "% of loans ever delinquent"},
        text=long["pct"].map(lambda v: f"{v:.2f}%"),
        hover_data={"loans": True},
    )
    fig.update_traces(textposition="outside")
    fig.update_layout(yaxis_ticksuffix="%", legend_title_text="")
    st.plotly_chart(fig, width="stretch")
    st.caption("A loan counts once, at its worst delinquency status over its observed life.")

# --------------------------------------------------------------------------
# 2. Roll-rate matrix
# --------------------------------------------------------------------------
with tab_roll:
    st.subheader("Roll rates: delinquency status this month vs. next month")
    rr = run(
        """
        WITH s AS (
            SELECT loan_seq_no,
                   LEAST(delq_months, 3) AS cur,
                   LEAD(LEAST(delq_months, 3)) OVER (
                       PARTITION BY loan_seq_no ORDER BY report_month) AS nxt
            FROM loan_panel
            WHERE list_contains(?, vintage) AND delq_months IS NOT NULL
        )
        SELECT cur, nxt, COUNT(*) AS n FROM s WHERE nxt IS NOT NULL GROUP BY 1, 2
        """,
        V,
    )
    counts = (
        rr.pivot(index="cur", columns="nxt", values="n")
        .reindex(index=range(4), columns=range(4))
        .fillna(0)
    )
    pct = counts.div(counts.sum(axis=1).replace(0, pd.NA), axis=0) * 100
    pct = pct.astype(float)
    pct.index = [DELQ_LABELS[i] for i in pct.index]
    pct.columns = [DELQ_LABELS[i] for i in pct.columns]
    fig = px.imshow(
        pct, text_auto=".1f", aspect="auto", color_continuous_scale="Blues",
        labels=dict(x="Next month", y="This month", color="% of row"),
    )
    fig.update_xaxes(side="top")
    st.plotly_chart(fig, width="stretch")
    st.caption(
        "Each row sums to 100%. Loans that pay off or leave the data in the next month "
        "are excluded from the transition counts."
    )
    with st.expander("Transition counts"):
        cnt = counts.astype(int)
        cnt.index = pct.index
        cnt.columns = pct.columns
        st.dataframe(cnt)

# --------------------------------------------------------------------------
# 3. Early-delinquency curve
# --------------------------------------------------------------------------
with tab_curve:
    st.subheader("Cumulative share of loans 60+ days late, by loan age")
    cv = run(
        """
        WITH f AS (
            SELECT loan_seq_no, vintage,
                   MIN(loan_age) FILTER (WHERE delq_months >= 2) AS first_age
            FROM loan_panel WHERE list_contains(?, vintage)
            GROUP BY 1, 2
        ),
        t AS (SELECT vintage, COUNT(*) AS n FROM f GROUP BY 1),
        c AS (SELECT vintage, first_age AS age, COUNT(*) AS k
              FROM f WHERE first_age IS NOT NULL GROUP BY 1, 2)
        SELECT c.vintage, c.age,
               100.0 * SUM(c.k) OVER (PARTITION BY c.vintage ORDER BY c.age) / t.n AS cum_pct
        FROM c JOIN t USING (vintage)
        ORDER BY 1, 2
        """,
        V,
    )
    if cv.empty:
        st.info("No loans in the selected vintages have reached 60+ days late yet.")
    else:
        fig = px.line(
            cv, x="age", y="cum_pct", color="vintage", line_shape="hv",
            labels={"age": "Loan age (months)", "cum_pct": "Cumulative % 60+ days late"},
        )
        fig.add_vline(x=12, line_dash="dot", annotation_text="month 12")
        fig.update_layout(yaxis_ticksuffix="%", legend_title_text="Vintage")
        st.plotly_chart(fig, width="stretch")

    m12 = run(
        """
        WITH f AS (
            SELECT loan_seq_no,
                   MIN(loan_age) FILTER (WHERE delq_months >= 2) AS first_age
            FROM loan_panel WHERE list_contains(?, vintage) GROUP BY 1
        )
        SELECT 100.0 * AVG(COALESCE((first_age <= 12)::INT, 0)) AS pct FROM f
        """,
        V,
    ).iloc[0]["pct"]
    st.metric("Loans 60+ days late by month 12", f"{(m12 or 0):.2f}%")
    st.caption(
        "Curves are drawn only where a first 60+ event occurred. Young vintages have "
        "had little time to season, so compare them with caution."
    )

# --------------------------------------------------------------------------
# 4. Prepayment by vintage
# --------------------------------------------------------------------------
with tab_prepay:
    st.subheader("Share of loans paid off, by vintage")
    pp = run(
        """
        SELECT l.vintage,
               COUNT(*) AS loans,
               COUNT(*) FILTER (WHERE p.loan_seq_no IS NOT NULL) AS paid_off
        FROM loans l
        LEFT JOIN (SELECT DISTINCT loan_seq_no FROM loan_months
                   WHERE zero_bal_code = '01') p USING (loan_seq_no)
        WHERE list_contains(?, l.vintage)
        GROUP BY 1 ORDER BY 1
        """,
        V,
    )
    pp["pct_paid_off"] = 100.0 * pp["paid_off"] / pp["loans"]
    fig = px.bar(
        pp, x="vintage", y="pct_paid_off",
        text=pp["pct_paid_off"].map(lambda v: f"{v:.1f}%"),
        labels={"vintage": "Vintage", "pct_paid_off": "% of loans paid off"},
        hover_data={"loans": True, "paid_off": True},
    )
    fig.update_traces(textposition="outside")
    fig.update_layout(yaxis_ticksuffix="%")
    st.plotly_chart(fig, width="stretch")
    st.caption("Paid off = zero-balance code 01 (prepaid or matured). Verify against the user guide.")

# --------------------------------------------------------------------------
# 5. DTI x LTV risk grid
# --------------------------------------------------------------------------
with tab_grid:
    st.subheader("60+ day delinquency rate by DTI and LTV at origination")
    gr = run(
        """
        WITH loan_level AS (
            SELECT loan_seq_no, ANY_VALUE(dti) AS dti, ANY_VALUE(ltv) AS ltv,
                   MAX(delq_months) AS worst
            FROM loan_panel
            WHERE list_contains(?, vintage) AND dti IS NOT NULL AND ltv IS NOT NULL
            GROUP BY 1
        )
        SELECT CASE WHEN dti <= 30 THEN '<=30' WHEN dti <= 40 THEN '31-40'
                    WHEN dti <= 50 THEN '41-50' ELSE '>50' END AS dti_band,
               CASE WHEN ltv <= 60 THEN '<=60' WHEN ltv <= 80 THEN '61-80'
                    WHEN ltv <= 90 THEN '81-90' ELSE '>90' END AS ltv_band,
               COUNT(*) AS loans,
               100.0 * AVG((worst >= 2)::INT) AS pct_60plus
        FROM loan_level GROUP BY 1, 2
        """,
        V,
    )
    grid = gr.pivot(index="dti_band", columns="ltv_band", values="pct_60plus")
    n = gr.pivot(index="dti_band", columns="ltv_band", values="loans")
    grid = grid.reindex(index=DTI_ORDER, columns=LTV_ORDER)
    n = n.reindex(index=DTI_ORDER, columns=LTV_ORDER)
    grid = grid.where(n >= min_cell)
    fig = px.imshow(
        grid.astype(float), text_auto=".2f", aspect="auto",
        color_continuous_scale="Reds",
        labels=dict(x="LTV band", y="DTI band", color="% 60+"),
    )
    st.plotly_chart(fig, width="stretch")
    st.caption(f"Cells with fewer than {min_cell} loans are hidden (adjust in the sidebar).")
    with st.expander("Loan counts per cell"):
        st.dataframe(n.fillna(0).astype(int))

# --------------------------------------------------------------------------
# 6. Data quality
# --------------------------------------------------------------------------
with tab_dq:
    st.subheader("Data-quality checks")
    st.dataframe(run("SELECT * FROM dq_checks"), hide_index=True, width="stretch")
    st.caption(
        "All rows should be 0, except loans with no performance rows, which are "
        "expected in a random sample."
    )
