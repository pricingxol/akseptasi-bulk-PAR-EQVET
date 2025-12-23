import streamlit as st
import pandas as pd
import numpy as np
from io import BytesIO

# =========================
# PAGE CONFIG
# =========================
st.set_page_config(
    page_title="Bulk Profitability Checker – PAR & EQVET",
    layout="wide"
)

st.title("📊 Bulk Profitability Checker – PAR & EQVET")
st.caption("Tool untuk mengecek profitability portofolio (bukan pricing)")

# =========================
# ASSUMPTIONS (USER INPUT)
# =========================
st.sidebar.header("Asumsi Profitability")

loss_ratio = st.sidebar.number_input(
    "% Asumsi Loss Ratio",
    min_value=0.0, max_value=1.0, value=0.45, step=0.01
)

premi_xol = st.sidebar.number_input(
    "% Premi XOL",
    min_value=0.0, max_value=1.0, value=0.12, step=0.01
)

expense_ratio = st.sidebar.number_input(
    "% Expense",
    min_value=0.0, max_value=1.0, value=0.20, step=0.01
)

# =========================
# FIXED COMMISSION (EMBED)
# =========================
KOMISI_BPPDAN = 0.35
KOMISI_MAIPARK = 0.30

# =========================
# FILE UPLOAD
# =========================
uploaded_file = st.file_uploader(
    "📁 Upload Excel (wajib memiliki sheet: PAR dan EQVET)",
    type=["xlsx"]
)

process_btn = st.button("🚀 Proses Profitability")

# =========================
# CORE ENGINE
# =========================
def run_profitability(df, coverage):

    df.columns = [c.strip() for c in df.columns]

    # =========================
    # BASIC CALC
    # =========================
    df["TSI_IDR"] = df["TSI Full Value original currency"] * df["Kurs"]
    df["Limit_IDR"] = df["Limit of Liability original currency"] * df["Kurs"]
    df["TopRisk_IDR"] = df["Top Risk original currency"] * df["Kurs"]
    df["ExposureBasis"] = df[["Limit_IDR", "TopRisk_IDR"]].max(axis=1)

    # =========================
    # RETENTION
    # =========================
    df["S_Askrindo"] = df["% Askrindo Share"] * df["ExposureBasis"]

    # =========================
    # RISK POOL
    # =========================
    if coverage == "PAR":
        df["Pool_amt"] = np.minimum(
            0.025 * df["S_Askrindo"],
            500_000_000 * df["% Askrindo Share"]
        )
        komisi_pool = KOMISI_BPPDAN

    else:  # EQVET
        rate = np.where(
            df["Wilayah Gempa Prioritas"] == "DKI-JABAR-BANTEN",
            0.10,
            0.25
        )
        df["Pool_amt"] = np.minimum(
            rate * df["S_Askrindo"],
            10_000_000_000 * df["% Askrindo Share"]
        )
        komisi_pool = KOMISI_MAIPARK

    df["%POOL"] = df["Pool_amt"] / df["ExposureBasis"]

    # =========================
    # FACULTATIVE & OR
    # =========================
    df["Fac_amt"] = df["% Fakultatif Share"] * df["ExposureBasis"]
    df["OR_amt"] = df["S_Askrindo"] - df["Pool_amt"] - df["Fac_amt"]
    df["%OR"] = df["OR_amt"] / df["ExposureBasis"]

    # =========================
    # PREMIUM
    # =========================
    df["Prem100"] = df["Rate"] * df["% LOL Premi"] * df["TSI_IDR"]
    df["Prem_Askrindo"] = df["Prem100"] * df["% Askrindo Share"]
    df["Prem_POOL"] = df["Prem100"] * df["%POOL"]
    df["Prem_Fac"] = df["Prem100"] * df["% Fakultatif Share"]
    df["Prem_OR"] = df["Prem100"] * df["%OR"]

    # =========================
    # COST & COMMISSION
    # =========================
    df["Acq_amt"] = df["% Akuisisi"] * df["Prem_Askrindo"]
    df["Komisi_POOL"] = komisi_pool * df["Prem_POOL"]

    # =========================
    # EXPECTED LOSS
    # =========================
    df["EL_100"] = loss_ratio * df["Prem100"]
    df["EL_Askrindo"] = df["EL_100"] * df["% Askrindo Share"]
    df["EL_POOL"] = df["EL_100"] * df["%POOL"]
    df["EL_Fac"] = df["EL_100"] * df["% Fakultatif Share"]

    # =========================
    # XL & EXPENSE
    # =========================
    df["XL_cost"] = premi_xol * df["Prem_OR"]
    df["Expense"] = expense_ratio * df["Prem_Askrindo"]

    # =========================
    # FINAL RESULT
    # =========================
    df["Result"] = (
        df["Prem_Askrindo"]
        - df["Prem_POOL"]
        - df["Prem_Fac"]
        - df["Acq_amt"]
        + df["Komisi_POOL"]
        - df["EL_Askrindo"]
        + df["EL_POOL"]
        + df["EL_Fac"]
        - df["XL_cost"]
        - df["Expense"]
    )

    return df


# =========================
# RUN PROCESS
# =========================
if process_btn:

    if uploaded_file is None:
        st.error("❗ Upload file Excel terlebih dahulu.")
        st.stop()

    xls = pd.ExcelFile(uploaded_file)

    if not {"PAR", "EQVET"}.issubset(set(xls.sheet_names)):
        st.error("❗ Excel wajib memiliki sheet PAR dan EQVET.")
        st.stop()

    df_par = pd.read_excel(xls, sheet_name="PAR")
    df_eqv = pd.read_excel(xls, sheet_name="EQVET")

    res_par = run_profitability(df_par, "PAR")
    res_eqv = run_profitability(df_eqv, "EQVET")

    def summarize(df):
        prem = df["Prem_Askrindo"].sum()
        res = df["Result"].sum()
        pct = res / prem if prem != 0 else 0
        return prem, res, pct

    par_prem, par_res, par_pct = summarize(res_par)
    eq_prem, eq_res, eq_pct = summarize(res_eqv)

    # =========================
    # SUMMARY TABLE
    # =========================
    summary_df = pd.DataFrame({
        "Coverage": ["PAR", "EQVET"],
        "Jumlah Premi Ourshare": [par_prem, eq_prem],
        "Result": [par_res, eq_res],
        "%Result": [par_pct, eq_pct]
    })

    st.subheader("📊 Summary Profitability")
    st.dataframe(
        summary_df.style.format({
            "Jumlah Premi Ourshare": "{:,.0f}",
            "Result": "{:,.0f}",
            "%Result": "{:.2%}"
        }),
        use_container_width=True
    )

    # =========================
    # DETAIL TABLES
    # =========================
    st.subheader("📋 Detail PAR")
    st.dataframe(res_par, use_container_width=True)

    st.subheader("📋 Detail EQVET")
    st.dataframe(res_eqv, use_container_width=True)

    # =========================
    # DOWNLOAD OUTPUT
    # =========================
    output = BytesIO()
    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        res_par.to_excel(writer, index=False, sheet_name="PAR")
        res_eqv.to_excel(writer, index=False, sheet_name="EQVET")

    st.download_button(
        label="📥 Download Excel Output",
        data=output.getvalue(),
        file_name="Profitability_Output_PAR_EQVET.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
