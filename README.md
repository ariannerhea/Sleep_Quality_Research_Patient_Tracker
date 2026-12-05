# Sleep Clinic Patient Cohort Tracker

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://YOUR-APP-NAME.streamlit.app)

A Streamlit dashboard for the simulated sleep-clinic cohort (5,000 patients) from a
[propensity score matching simulated project](https://github.com/ariannerhea/Sleep_Quality_Propensity_Score_Matching).
It shows each lifestyle program's enrollment, loss to follow-up, age, sex breakdown and median baseline values.

*Synthetic data, not real patients.*

## What it tracks

| Section | Metrics |
|---|---|
| Headline | Total enrolled, followed up, pending, lost to follow-up, LTFU rate, median age |
| Enrollment and follow-up | Followed up / pending / lost by program, with LTFU % |
| Heat map | % of patients with no follow-up visit by program × months since enrollment |
| Age and sex | Median age; female and male counts and percentages |
| Median baselines | ESS, BMI, income-poverty ratio, HEI-2020, activity (min/wk), drinks/wk |

Programs: Diet, Physical activity, Alcohol reduction, Weight loss, plus Any program, No program (controls) and All patients.
Programs overlap, so a patient enrolled in two programs is counted in both.

## How loss to follow-up is defined

The cohort file records a follow-up visit for every patient, so loss to follow-up is measured against a
**data cutoff** chosen in the sidebar ("Data as of"):

- **Followed up:** a follow-up visit on or before the as-of date
- **Pending:** no follow-up yet, but still inside the expected follow-up window (default 6 months)
- **Lost to follow-up:** no follow-up by the as-of date, and the window has passed

**LTFU rate** = lost to follow-up ÷ patients whose window has passed. Only patients enrolled on or before
the as-of date are counted. In this cohort every follow-up happens 150–209 days after enrollment, so a
window of 7 months or more will show 0% loss.

## Run locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

The app reads `data/sleep_clinic_psm.csv` (or `02-source-data/sleep_clinic_psm.csv` when placed in the
PSM repo). If neither file exists, it loads the CSV from GitHub. You can also upload a different cohort
CSV with the same columns from the sidebar.

## Deploy and link from GitHub

1. Push this folder to a GitHub repo.
2. At [share.streamlit.io](https://share.streamlit.io), choose **Create app**, then pick the repo, branch
   and `app.py`.
3. Copy the app URL into the badge at the top of this README, replacing `YOUR-APP-NAME`.

GitHub READMEs can't run an app inside the page, so the badge links readers to the live app.
