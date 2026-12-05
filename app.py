"""Sleep Clinic Patient Cohort Tracker.

Streamlit app summarizing the simulated sleep-clinic cohort by lifestyle program:
enrollment, loss to follow-up, age, sex and baseline values.

Loss to follow-up is defined against a data cutoff ("as of" date):
  * followed up - a follow-up visit is recorded on or before the as-of date
  * pending     - no follow-up yet, but still inside the expected follow-up window
  * lost        - no follow-up by the as-of date and the window has passed
"""

from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

APP_TITLE = "Sleep Clinic Patient Cohort Tracker"
DATA_URL = (
    "https://raw.githubusercontent.com/ariannerhea/"
    "Sleep_Quality_Propensity_Score_Matching/main/02-source-data/sleep_clinic_psm.csv"
)
# Local copies are used first (no network needed); the GitHub URL is the fallback.
LOCAL_PATHS = [
    Path(__file__).parent / "data" / "sleep_clinic_psm.csv",
    Path(__file__).parent / "02-source-data" / "sleep_clinic_psm.csv",
    Path(__file__).parent.parent / "02-source-data" / "sleep_clinic_psm.csv",
]

DAYS_PER_MONTH = 30.4375
HEATMAP_MAX_MONTH = 12  # last column is "12+"

PROGRAMS = {
    "Diet": "diet_program",
    "Physical activity": "activity_program",
    "Alcohol reduction": "alcohol_program",
    "Weight loss": "weight_loss_program",
}
GROUP_ORDER = list(PROGRAMS) + ["Any program", "No program (controls)", "All patients"]

BASELINE_VARS = {
    "ess_baseline": ("ESS", "{:.0f}"),
    "bmi": ("BMI (kg/m²)", "{:.1f}"),
    "pir": ("Income-poverty ratio", "{:.2f}"),
    "hei_baseline": ("HEI-2020", "{:.1f}"),
    "mvpa_baseline": ("Activity (min/wk)", "{:.0f}"),
    "drinks_wk_baseline": ("Drinks/wk", "{:.1f}"),
}

# Histogram panels: age plus the baseline measures. Bin width per variable
# (None = let Plotly choose about 30 bins).
DIST_VARS = {"age": ("Age (years)", "{:.0f}"), **BASELINE_VARS}
BIN_SIZE = {"age": 2, "ess_baseline": 1}

# Reference data-viz palette (validated categorical slots 1-2; sequential blue ramp).
SEX_COLORS = {"Female": "#257de0", "Male": "#f47230"}
SEQ_BLUE = ["#f4f9ff", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
STATUS_COLORS = {"Followed up": "#008a17", "Pending": "#9c9c9c", "Lost to follow-up": "#ec4647"}


# --------------------------------------------------------------------------- data

@st.cache_data(show_spinner="Loading cohort…")
def load_data(source=None) -> pd.DataFrame:
    if source is None:
        local = next((p for p in LOCAL_PATHS if p.exists()), None)
        source = local if local is not None else DATA_URL
    df = pd.read_csv(source, parse_dates=["enrollment_date", "followup_date"])
    df["sex_label"] = df["sex"].map({"F": "Female", "M": "Male"}).fillna(df["sex"])
    return df


def cohort_status(df: pd.DataFrame, as_of: pd.Timestamp, window_months: float) -> pd.DataFrame:
    """Patients enrolled by the as-of date, with follow-up status at that date."""
    d = df[df["enrollment_date"] <= as_of].copy()
    d["days_enrolled"] = (as_of - d["enrollment_date"]).dt.days
    d["months_enrolled"] = np.floor(d["days_enrolled"] / DAYS_PER_MONTH).astype(int)
    followed = d["followup_date"].notna() & (d["followup_date"] <= as_of)
    due = d["days_enrolled"] > window_months * DAYS_PER_MONTH
    d["followed_up"] = followed
    d["due"] = due
    d["status"] = np.select(
        [followed, due], ["Followed up", "Lost to follow-up"], default="Pending"
    )
    return d


def group_masks(d: pd.DataFrame) -> dict:
    masks = {name: d[col] == 1 for name, col in PROGRAMS.items()}
    masks["Any program"] = d["any_intervention"] == 1
    masks["No program (controls)"] = d["any_intervention"] == 0
    masks["All patients"] = pd.Series(True, index=d.index)
    return masks


def summarize(d: pd.DataFrame, groups: list) -> pd.DataFrame:
    masks = group_masks(d)
    rows = []
    for g in groups:
        s = d[masks[g]]
        n = len(s)
        n_due = int(s["due"].sum())
        n_lost = int((s["status"] == "Lost to follow-up").sum())
        row = {
            "Program": g,
            "Enrolled": n,
            "Followed up": int(s["followed_up"].sum()),
            "Pending": int((s["status"] == "Pending").sum()),
            "Lost to follow-up": n_lost,
            "Due for follow-up": n_due,
            "LTFU %": (100 * n_lost / n_due) if n_due else np.nan,
            "Median age": s["age"].median() if n else np.nan,
            "Female %": 100 * (s["sex"] == "F").mean() if n else np.nan,
            "Male %": 100 * (s["sex"] == "M").mean() if n else np.nan,
            "Female n": int((s["sex"] == "F").sum()),
            "Male n": int((s["sex"] == "M").sum()),
        }
        for col, (label, _) in BASELINE_VARS.items():
            row[label] = s[col].median() if n else np.nan
        rows.append(row)
    return pd.DataFrame(rows).set_index("Program")


def no_followup_by_month(d: pd.DataFrame, groups: list):
    """% of patients with no follow-up recorded, by program x months since enrollment."""
    masks = group_masks(d)
    months = d["months_enrolled"].clip(upper=HEATMAP_MAX_MONTH)
    cols = list(range(HEATMAP_MAX_MONTH + 1))
    pct = pd.DataFrame(index=groups, columns=cols, dtype=float)
    cnt = pd.DataFrame(index=groups, columns=cols, dtype=float)
    tot = pd.DataFrame(index=groups, columns=cols, dtype=float)
    for g in groups:
        s = d[masks[g]]
        m = months[masks[g]]
        for c in cols:
            in_bucket = m == c
            n = int(in_bucket.sum())
            k = int((~s.loc[in_bucket, "followed_up"]).sum())
            tot.loc[g, c] = n
            cnt.loc[g, c] = k
            pct.loc[g, c] = 100 * k / n if n else np.nan
    labels = ["<1"] + [str(c) for c in cols[1:-1]] + [f"{HEATMAP_MAX_MONTH}+"]
    return pct, cnt, tot, labels


# --------------------------------------------------------------------------- charts

def heatmap_figure(pct, cnt, tot, labels, window_months):
    z = pct.values.astype(float)
    hover = np.empty(z.shape, dtype=object)
    for i, g in enumerate(pct.index):
        for j, lab in enumerate(labels):
            n, k = tot.iat[i, j], cnt.iat[i, j]
            if n:
                hover[i, j] = (
                    f"<b>{g}</b><br>Month {lab} since enrollment<br>"
                    f"No follow-up: {k:.0f} of {n:.0f} ({z[i, j]:.1f}%)"
                )
            else:
                hover[i, j] = f"<b>{g}</b><br>Month {lab}: no patients"
    text = np.where(np.isnan(z), "", np.vectorize(lambda v: f"{v:.0f}%")(np.nan_to_num(z)))
    fig = go.Figure(
        go.Heatmap(
            z=z,
            x=labels,
            y=list(pct.index),
            text=text,
            texttemplate="%{text}",
            textfont={"size": 11},
            customdata=hover,
            hovertemplate="%{customdata}<extra></extra>",
            colorscale=[[i / (len(SEQ_BLUE) - 1), c] for i, c in enumerate(SEQ_BLUE)],
            zmin=0,
            zmax=100,
            xgap=2,
            ygap=2,
            colorbar={"title": {"text": "% no<br>follow-up"}, "ticksuffix": "%", "thickness": 12},
        )
    )
    # Mark where the expected follow-up window ends: cells to the right are lost to follow-up.
    # Category positions are 0-based, so shift by the first month shown (0 if "<1" is present).
    first_month = 0 if labels[0] == "<1" else int(labels[0])
    boundary = min(window_months, HEATMAP_MAX_MONTH + 0.5) - first_month
    fig.add_vline(x=boundary - 0.5, line_width=2, line_dash="dash", line_color="#ec4647")
    fig.add_annotation(
        x=boundary - 0.5, y=1.0, yref="paper", yanchor="bottom", text="▼ follow-up window ends",
        showarrow=False, xanchor="center", font={"size": 11, "color": "#ec4647"},
    )
    fig.update_layout(
        height=90 + 42 * len(pct.index),
        margin={"l": 10, "r": 10, "t": 40, "b": 40},
        xaxis={"title": "Months since enrollment (as of cutoff)", "side": "bottom", "type": "category"},
        yaxis={"autorange": "reversed"},
    )
    return fig


def sex_figure(summary: pd.DataFrame):
    fig = go.Figure()
    for sex in ["Female", "Male"]:
        fig.add_bar(
            y=summary.index,
            x=summary[f"{sex} %"],
            name=sex,
            orientation="h",
            marker={"color": SEX_COLORS[sex], "line": {"color": "white", "width": 2}},
            customdata=summary[f"{sex} n"],
            text=[f"{v:.0f}%" for v in summary[f"{sex} %"]],
            textposition="inside",
            insidetextanchor="middle",
            textfont={"color": "white"},
            hovertemplate=f"<b>%{{y}}</b><br>{sex}: %{{customdata:,}} (%{{x:.1f}}%)<extra></extra>",
        )
    fig.update_layout(
        barmode="stack",
        height=60 + 40 * len(summary.index),
        margin={"l": 10, "r": 10, "t": 10, "b": 30},
        xaxis={"range": [0, 100], "ticksuffix": "%", "showgrid": False},
        yaxis={"autorange": "reversed"},
        legend={"orientation": "h", "y": -0.15, "x": 0, "traceorder": "normal"},
        bargap=0.35,
    )
    return fig


def status_figure(summary: pd.DataFrame):
    fig = go.Figure()
    for status in ["Followed up", "Pending", "Lost to follow-up"]:
        fig.add_bar(
            y=summary.index,
            x=summary[status],
            name=status,
            orientation="h",
            marker={"color": STATUS_COLORS[status], "line": {"color": "white", "width": 2}},
            hovertemplate=f"<b>%{{y}}</b><br>{status}: %{{x:,}}<extra></extra>",
        )
    fig.update_layout(
        barmode="stack",
        height=60 + 40 * len(summary.index),
        margin={"l": 10, "r": 10, "t": 10, "b": 30},
        xaxis={"title": "Patients", "showgrid": True, "gridcolor": "rgba(128,128,128,0.15)"},
        yaxis={"autorange": "reversed"},
        legend={"orientation": "h", "y": -0.25, "x": 0, "traceorder": "normal"},
        bargap=0.35,
    )
    return fig


MEDIAN_COLOR = "#f47230"
HIST_COLOR = "#257de0"


def _small_layout(fig, title):
    fig.update_layout(
        title={"text": title, "font": {"size": 14}, "x": 0, "xanchor": "left"},
        height=280,
        margin={"l": 10, "r": 10, "t": 60, "b": 30},
        showlegend=False,
        bargap=0.06,
        yaxis={"title": None, "gridcolor": "rgba(128,128,128,0.15)"},
        xaxis={"showgrid": False},
    )
    return fig


def histogram_figure(values: pd.Series, label: str, fmt: str, var: str):
    values = values.dropna()
    fig = go.Figure(
        go.Histogram(
            x=values,
            marker={"color": HIST_COLOR, "line": {"color": "white", "width": 1}},
            xbins={"size": BIN_SIZE[var]} if var in BIN_SIZE else None,
            nbinsx=None if var in BIN_SIZE else 30,
            hovertemplate=f"{label}: %{{x}}<br>Patients: %{{y:,}}<extra></extra>",
        )
    )
    if len(values):
        med = values.median()
        fig.add_vline(x=med, line_width=2, line_dash="dash", line_color=MEDIAN_COLOR)
        fig.add_annotation(
            x=med, y=1.0, yref="paper", yanchor="bottom", showarrow=False,
            text=f"median {fmt.format(med)}", font={"size": 11, "color": MEDIAN_COLOR},
        )
    return _small_layout(fig, label)


def gender_figure(sub: pd.DataFrame):
    counts = sub["sex_label"].value_counts().reindex(["Female", "Male"], fill_value=0)
    total = counts.sum()
    pct = (100 * counts / total) if total else counts * 0
    fig = go.Figure(
        go.Bar(
            x=["F", "M"],
            y=counts.values,
            marker={"color": [SEX_COLORS["Female"], SEX_COLORS["Male"]]},
            text=[f"{p:.0f}%" for p in pct],
            textposition="outside",
            customdata=np.stack([counts.index, pct.values], axis=-1),
            hovertemplate="%{customdata[0]}: %{y:,} (%{customdata[1]:.1f}%)<extra></extra>",
            width=0.55,
        )
    )
    fig.update_yaxes(range=[0, max(1, counts.max()) * 1.2])
    return _small_layout(fig, "Gender")


# --------------------------------------------------------------------------- page

def main():
    st.set_page_config(page_title=APP_TITLE, page_icon="🌙", layout="wide")
    st.title(APP_TITLE)
    st.caption(
        "Simulated cohort of sleep-clinic patients with ~6-month follow-up, from a "
        "[propensity score matching simulated project](https://github.com/ariannerhea/Sleep_Quality_Propensity_Score_Matching). "
        "Synthetic data, not real patients."
    )

    with st.sidebar:
        st.header("Settings")
        upload = st.file_uploader("Use a different cohort CSV (optional)", type="csv")
        df = load_data(upload) if upload is not None else load_data()

        min_d = df["enrollment_date"].min().date()
        max_d = max(df["enrollment_date"].max(), df["followup_date"].max()).date()
        default_d = (df["enrollment_date"].max() + pd.DateOffset(months=1)).date()
        as_of = pd.Timestamp(
            st.date_input("Data as of", value=min(default_d, max_d), min_value=min_d, max_value=max_d,
                          help="Only enrollments and follow-up visits on or before this date are counted.")
        )
        window = st.slider(
            "Expected follow-up window (months)", min_value=3.0, max_value=9.0, value=6.0, step=0.5,
            help="A patient with no follow-up by the as-of date is 'pending' while inside this window "
                 "and 'lost to follow-up' once it has passed.",
        )
        groups = st.multiselect("Programs", GROUP_ORDER, default=GROUP_ORDER)
        st.caption(
            "Programs overlap: a patient in two programs is counted in both. "
            "'Any program' and 'No program (controls)' do not overlap."
        )

    if not groups:
        st.info("Select at least one program in the sidebar.")
        return

    d = cohort_status(df, as_of, window)
    if d.empty:
        st.warning("No patients enrolled on or before the selected date.")
        return
    summary = summarize(d, groups)
    overall = summarize(d, ["All patients"]).iloc[0]

    # ---- headline numbers
    st.subheader(f"Cohort as of {as_of:%b %d, %Y}")
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Total enrolled", f"{int(overall['Enrolled']):,}")
    c2.metric("Followed up", f"{int(overall['Followed up']):,}")
    c3.metric("Pending follow-up", f"{int(overall['Pending']):,}")
    c4.metric("Lost to follow-up", f"{int(overall['Lost to follow-up']):,}")
    ltfu = overall["LTFU %"]
    c5.metric("LTFU rate", f"{ltfu:.1f}%" if pd.notna(ltfu) else "–",
              help="Lost to follow-up ÷ patients whose follow-up window has passed")
    c6.metric("Median age", f"{overall['Median age']:.0f}")

    # ---- enrollment & follow-up by program
    st.subheader("Enrollment and follow-up by program")
    st.plotly_chart(status_figure(summary), width="stretch")
    tbl = summary[["Enrolled", "Followed up", "Pending", "Lost to follow-up", "LTFU %"]]
    st.dataframe(
        tbl,
        width="stretch",
        column_config={"LTFU %": st.column_config.NumberColumn(
            format="%.1f%%", help="Lost to follow-up ÷ patients whose follow-up window has passed")},
    )

    # ---- heat map
    st.subheader("Patients without a follow-up visit, by months since enrollment")
    st.caption(
        "Each cell is the share of patients at that point since enrollment (as of the cutoff) with no "
        "follow-up recorded. Left of the dashed line they are still pending; right of it they are lost "
        "to follow-up. Hover a cell for counts."
    )
    pct, cnt, tot, labels = no_followup_by_month(d, groups)
    # Drop the "<1" month column so the x-axis starts at month 1.
    pct, cnt, tot, labels = pct.iloc[:, 1:], cnt.iloc[:, 1:], tot.iloc[:, 1:], labels[1:]
    st.plotly_chart(heatmap_figure(pct, cnt, tot, labels, window), width="stretch")

    # ---- demographics
    st.subheader("Age and sex by program")
    st.plotly_chart(sex_figure(summary), width="stretch")
    st.dataframe(
        summary[["Median age", "Female n", "Female %", "Male n", "Male %"]],
        width="stretch",
        column_config={
            "Median age": st.column_config.NumberColumn(format="%.0f"),
            "Female %": st.column_config.NumberColumn(format="%.1f%%"),
            "Male %": st.column_config.NumberColumn(format="%.1f%%"),
        },
    )

    # ---- baseline values
    st.subheader("Median baseline values by program")
    base_cols = [label for label, _ in BASELINE_VARS.values()]
    st.dataframe(
        summary[base_cols],
        width="stretch",
        column_config={
            label: st.column_config.NumberColumn(format=fmt.replace("{:", "%").replace("}", ""))
            for label, fmt in BASELINE_VARS.values()
        },
    )
    st.caption(
        "ESS = Epworth Sleepiness Scale (0–24; > 10 is excessive sleepiness). HEI-2020 = Healthy Eating "
        "Index (0–100). Activity = moderate-to-vigorous physical activity, minutes per week."
    )

    # ---- baseline distributions (own program filter)
    st.subheader("Baseline distributions")
    st.caption(
                "Use this section to view distributions (histograms) and central values (median) of each descriptive feature in the study."
                " Filter by program to see specific results; use to estimate potential imbalance across subgroups that may need to be addressed in the analysis."
        )
    dist_group = st.selectbox(
        "Program", GROUP_ORDER, index=GROUP_ORDER.index("All patients"), key="dist_program",
        help="Choose a program to see its patients' baseline distributions.",
    )
    sub = d[group_masks(d)[dist_group]]
    st.caption(
        f"{dist_group}: {len(sub):,} patients enrolled as of {as_of:%b %d, %Y}. "
        "The dashed line marks the median. Hover a bar for the range and count."
    )
    panels = [(c, label, fmt) for c, (label, fmt) in DIST_VARS.items()]
    panels.insert(1, ("sex", "Gender", None))  # Age, Gender, then the baseline measures
    for start in range(0, len(panels), 4):
        cols = st.columns(4)
        for col, (var, label, fmt) in zip(cols, panels[start:start + 4]):
            with col:
                fig = gender_figure(sub) if var == "sex" else histogram_figure(sub[var], label, fmt, var)
                st.plotly_chart(fig, width="stretch", key=f"dist_{var}")

    st.download_button(
        "Download program summary (CSV)",
        summary.round(2).to_csv().encode(),
        file_name=f"cohort_summary_{as_of:%Y%m%d}.csv",
        mime="text/csv",
    )


if __name__ == "__main__":
    main()
