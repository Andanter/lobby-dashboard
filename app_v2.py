"""
German Lobby Register — Interactive Dashboard (v2)
Run with:  streamlit run app.py
Requires:  streamlit, plotly, pandas, pycountry
Data files (same folder): dashboard_data.json, revolving_door_data.json

v2 changes:
- Corrected foreign definition (address type == FOREIGN, ~5%)
- New "Berlin office" filter + foreign-but-Berlin-based view
- New Cities tab (Berlin dominance)
- Revolving door shown as % of organizations
"""

import json
import pandas as pd
import plotly.express as px
import streamlit as st

# ---------------------------------------------------------------- page setup
st.set_page_config(
    page_title="German Lobby Register Dashboard",
    page_icon="🏛️",
    layout="wide",
)

BUNDESTAG_SEATS = 630  # 21st Bundestag (post-2025 reform)

# ---------------------------------------------------------------- data loading
@st.cache_data
def load_data():
    with open("dashboard_data.json", encoding="utf-8") as f:
        df = pd.DataFrame(json.load(f))
    rd = pd.read_json("revolving_door_data.json")

    try:
        import pycountry

        def to_iso3(code):
            try:
                return pycountry.countries.get(alpha_2=code).alpha_3
            except Exception:
                return None

        df["iso3"] = df["country_code"].apply(to_iso3)
    except ImportError:
        df["iso3"] = None

    # Backwards-compatibility: if older data lacks new columns, fill them
    if "has_berlin_office" not in df.columns:
        df["has_berlin_office"] = False
    if "addr_type" not in df.columns:
        df["addr_type"] = None

    return df, rd


df, rd = load_data()

# ---------------------------------------------------------------- helper
def euro(x):
    if pd.isna(x):
        return "—"
    if x >= 1e9:
        return f"€{x/1e9:.2f}B"
    if x >= 1e6:
        return f"€{x/1e6:.1f}M"
    if x >= 1e3:
        return f"€{x/1e3:.0f}K"
    return f"€{x:.0f}"


# ---------------------------------------------------------------- sidebar filters
st.sidebar.title("🔎 Filters")
st.sidebar.caption("All charts and tables update with these filters.")

all_sectors = sorted({s for lst in df["sectors"] for s in lst})
sel_sectors = st.sidebar.multiselect("Sector", all_sectors)

origin = st.sidebar.radio("Origin", ["All", "German only", "Foreign only"], index=0)

berlin_only = st.sidebar.checkbox("Only organizations with a Berlin office")
rd_only = st.sidebar.checkbox("Only organizations with former officials")

min_spend = st.sidebar.slider(
    "Minimum lobbying spend (€)",
    min_value=0, max_value=2_000_000, value=0, step=50_000, format="€%d",
)

search = st.sidebar.text_input("Search organization name")

# ---------------------------------------------------------------- apply filters
fdf = df.copy()
if sel_sectors:
    fdf = fdf[fdf["sectors"].apply(lambda lst: any(s in lst for s in sel_sectors))]
if origin == "German only":
    fdf = fdf[~fdf["is_foreign"]]
elif origin == "Foreign only":
    fdf = fdf[fdf["is_foreign"]]
if berlin_only:
    fdf = fdf[fdf["has_berlin_office"]]
if rd_only:
    fdf = fdf[fdf["has_revolving_door"]]
if min_spend > 0:
    fdf = fdf[fdf["spend_midpoint"].fillna(0) >= min_spend]
if search:
    fdf = fdf[fdf["name"].str.contains(search, case=False, na=False)]

# ---------------------------------------------------------------- header
st.title("🏛️ German Lobby Register — Interactive Dashboard")
st.markdown(
    "Who lobbies the **Bundestag**, how much they spend, where they're based, "
    "and who used to work in government. Source: official Bundestag Lobby Register."
)

# ---------------------------------------------------------------- KPI row
n = len(fdf)
total_spend = fdf["spend_midpoint"].sum()
n_foreign = int(fdf["is_foreign"].sum())
n_rd = int(fdf["has_revolving_door"].sum())
n_berlin = int(fdf["has_berlin_office"].sum())

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Organizations", f"{n:,}")
c2.metric("Total declared spend", euro(total_spend))
c3.metric("Foreign-based", f"{n_foreign:,}", f"{(n_foreign/n*100):.1f}% of selection" if n else "—")
c4.metric("With ex-officials", f"{n_rd:,}", f"{(n_rd/n*100):.1f}% of selection" if n else "—")
c5.metric("Has Berlin office", f"{n_berlin:,}", f"{(n_berlin/n*100):.1f}% of selection" if n else "—")

if n:
    st.caption(
        f"That's **{n/BUNDESTAG_SEATS:.1f} organizations per Bundestag member** "
        f"(of {BUNDESTAG_SEATS} seats) in the current selection."
    )

st.divider()

# ---------------------------------------------------------------- tabs
tab_spend, tab_geo, tab_cities, tab_sector, tab_rd, tab_explore = st.tabs(
    ["💰 Spenders", "🌍 Geography", "🏙️ German Cities", "📊 Sectors",
     "🔁 Revolving Door", "🔎 Explore"]
)

# ---- TAB 1: SPENDERS --------------------------------------------------------
with tab_spend:
    st.subheader("Top lobbying spenders")
    top_n = st.slider("How many to show", 5, 40, 20, key="spend_n")
    top = fdf.dropna(subset=["spend_midpoint"]).nlargest(top_n, "spend_midpoint")
    if len(top):
        fig = px.bar(
            top.sort_values("spend_midpoint"),
            x="spend_midpoint", y="name", orientation="h",
            color="spend_midpoint", color_continuous_scale="Blues",
            labels={"spend_midpoint": "Lobbying spend (€)", "name": ""},
            hover_data={"country": True, "fiscal_year": True},
        )
        fig.update_layout(height=max(400, top_n * 22), coloraxis_showscale=False,
                          margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No organizations with spending data in this selection.")

# ---- TAB 2: GEOGRAPHY -------------------------------------------------------
with tab_geo:
    st.subheader("Where lobbyists are based")
    st.caption("Foreign = registered address type is FOREIGN (~5% of all organizations).")
    geo = (
        fdf.dropna(subset=["iso3"])
        .groupby(["country", "iso3"])
        .agg(orgs=("register_number", "count"), spend=("spend_midpoint", "sum"))
        .reset_index()
    )
    exclude_de = st.checkbox("Exclude Germany (to see the foreign landscape)", value=True)
    geo_map = geo[geo["country"] != "Germany"] if exclude_de else geo
    if len(geo_map):
        fig = px.choropleth(
            geo_map, locations="iso3", color="orgs",
            hover_name="country",
            hover_data={"orgs": True, "spend": ":,.0f", "iso3": False},
            color_continuous_scale="Reds" if exclude_de else "Blues",
            labels={"orgs": "Organizations"},
        )
        fig.update_layout(height=480, margin=dict(l=0, r=0, t=10, b=0),
                          geo=dict(showframe=False))
        st.plotly_chart(fig, use_container_width=True)

    # Foreign-but-Berlin-based callout
    foreign_berlin = fdf[fdf["is_foreign"] & fdf["has_berlin_office"]]
    st.info(f"**{len(foreign_berlin)} foreign-based organizations also run a Berlin office** "
            "— headquartered abroad but physically present near parliament.")

    st.markdown("**Top countries in this selection**")
    st.dataframe(
        geo.sort_values("orgs", ascending=False)
        .assign(spend=lambda d: d["spend"].apply(euro))
        .rename(columns={"country": "Country", "orgs": "Organizations", "spend": "Total spend"})
        [["Country", "Organizations", "Total spend"]],
        use_container_width=True, hide_index=True,
    )

# ---- TAB 3: GERMAN CITIES (NEW) ---------------------------------------------
with tab_cities:
    st.subheader("Where German lobbyists are based")
    st.caption("Registered city for German-based organizations.")
    german = fdf[~fdf["is_foreign"]]
    city_counts = german["city"].value_counts().head(20).reset_index()
    city_counts.columns = ["City", "Organizations"]
    if len(city_counts):
        fig = px.bar(
            city_counts.sort_values("Organizations"),
            x="Organizations", y="City", orientation="h",
            color="Organizations", color_continuous_scale="Blues",
        )
        fig.update_layout(height=600, coloraxis_showscale=False,
                          margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)

        berlin = int((german["city"] == "Berlin").sum())
        if len(german):
            st.info(f"**Berlin alone accounts for {berlin:,} organizations "
                    f"({berlin/len(german)*100:.1f}% of German organizations)** — "
                    "lobbyists locate next to parliament.")

# ---- TAB 4: SECTORS ---------------------------------------------------------
with tab_sector:
    st.subheader("Lobbying by sector")
    st.caption("Organizations appear in every sector they declare, so totals overlap by design.")
    sec_rows = []
    for sector in all_sectors:
        mask = fdf["sectors"].apply(lambda lst: sector in lst)
        if mask.sum():
            sec_rows.append({
                "Sector": sector,
                "Organizations": int(mask.sum()),
                "Spend": fdf.loc[mask, "spend_midpoint"].sum(),
            })
    sec_df = pd.DataFrame(sec_rows).sort_values("Spend", ascending=False)
    metric_choice = st.radio("Rank by", ["Money in play", "Number of organizations"],
                             horizontal=True)
    col = "Spend" if metric_choice == "Money in play" else "Organizations"
    if len(sec_df):
        fig = px.bar(
            sec_df.head(18).sort_values(col), x=col, y="Sector", orientation="h",
            color=col, color_continuous_scale="Teal", text="Organizations",
        )
        fig.update_layout(height=560, coloraxis_showscale=False,
                          margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)

# ---- TAB 5: REVOLVING DOOR --------------------------------------------------
with tab_rd:
    st.subheader("The revolving door — former government officials now lobbying")
    visible_regs = set(fdf["register_number"])
    rd_view = rd[rd["register_number"].isin(visible_regs)]

    a, b, c = st.columns(3)
    a.metric("Former officials", f"{len(rd_view):,}")
    b.metric("Organizations involved", f"{rd_view['register_number'].nunique():,}")
    share = (fdf["has_revolving_door"].mean() * 100) if len(fdf) else 0
    c.metric("Share of orgs in selection", f"{share:.1f}%")

    if len(rd_view):
        st.markdown("**Where they came from**")
        st.bar_chart(rd_view["gov_type"].value_counts())

        st.markdown("**People (filtered to current selection)**")
        st.dataframe(
            rd_view.rename(columns={
                "person": "Person", "org_name": "Now at", "gov_type": "Came from",
                "detail": "Former role", "end_date": "Left govt",
            })[["Person", "Now at", "Came from", "Former role", "Left govt"]],
            use_container_width=True, hide_index=True,
        )
    else:
        st.info("No revolving-door records in this selection.")

# ---- TAB 6: EXPLORE ---------------------------------------------------------
with tab_explore:
    st.subheader(f"All {len(fdf):,} organizations in this selection")
    show = fdf.assign(
        Spend=lambda d: d["spend_midpoint"].apply(euro),
        Sectors=lambda d: d["sectors"].apply(lambda lst: ", ".join(sorted(lst)[:4])),
    ).rename(columns={
        "name": "Organization", "country": "Country", "city": "City",
        "activity_type": "Type", "has_revolving_door": "Ex-official?",
        "has_berlin_office": "Berlin office?",
    })[["Organization", "Type", "Country", "City", "Spend", "Sectors",
        "Ex-official?", "Berlin office?"]]
    st.dataframe(show, use_container_width=True, hide_index=True, height=600)
    st.download_button(
        "⬇️ Download this selection as CSV",
        fdf.to_csv(index=False).encode("utf-8"),
        "lobby_selection.csv", "text/csv",
    )

st.divider()
st.caption("Built from the official German Bundestag Lobby Register · figures are self-declared by registrants.")
