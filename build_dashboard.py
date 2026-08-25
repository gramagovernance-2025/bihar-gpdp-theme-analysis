"""
GPDP Theme-wise Dashboard — Bihar
===================================
Both projects and estimated cost are shown PER GRAM PANCHAYAT - not as raw
totals. Raw totals mechanically favor districts with more GPs regardless of
actual investment intensity - see Part V of ../01_gpdp_theme_wise_analysis.do,
which found that once GPDP investment is normalized this way, its correlation
with PAI performance scores collapses from ~-0.27 (raw) to close to zero.
GP count (rather than population) is used throughout because GPDP funds and
projects are allocated to Gram Panchayats as the planning unit, not to
residents directly. Raw totals are still shown in hover tooltips and
description text for context.

Section 1 (District x Theme): two bar charts (Projects per GP, Estimated Cost
                   per GP) by theme, toggled by a District dropdown (38
                   districts + "Bihar (All Districts)" as the 39th option).
                   Each bar chart's x-axis rescales to the selected entity's
                   own data range.
Section 2 (District Ranking by Theme): two bar charts ranking all 38
                   districts by theme (per-GP projects, per-GP cost),
                   toggled by a Theme dropdown; plus two normalized
                   choropleth "density" maps of Bihar, toggled by their own,
                   separate Theme dropdown.
Section 4 (PAI Performance Analysis): PAI theme-wise performance scores
                   (0-100), independent of GPDP investment - a district
                   ranking bar chart + choropleth map (own Theme/Overall
                   dropdown, same wiring pattern as Section 2), plus a
                   static scatter of GPDP cost/GP vs. PAI Overall score by
                   district, visualizing the near-zero/slightly negative
                   relationship found in Part V of the do-file.

Data inputs:
  - dashboard/data/theme_district_summary.csv, produced by Part IV of
    ../01_gpdp_theme_wise_analysis.do (one row per District x Theme with
    n_projects, tot_cost).
  - ../output/PAI/district_population_2011.dta (Gram Panchayat count per
    district, from 7_Optimal GPWard Sizes/data/
    GPVillageAmenities_UGP_collapsed.dta) - the denominator for every
    normalized figure in this dashboard.
  - ../output/PAI/pai_theme_scores.dta (PAI theme-wise and overall scores
    per district, transcribed from PAI_Score_Analysis.pdf in Part V).

Structure/style follows 7_Optimal GPWard Sizes/dashboard/build_dashboard.py
(deep red theme, card/kpi-strip layout, Plotly dropdown + JS-synced panels).
"""

import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
from plotly.colors import sample_colorscale as _sample_cs

pio.templates.default = "none"

# ── Paths ─────────────────────────────────────────────────────────────────────
ROOT      = Path(__file__).parent
DATA_CSV  = ROOT / "data" / "theme_district_summary.csv"
POP_DTA   = ROOT.parent / "PAI" / "district_population_2011.dta"
PAI_DTA   = ROOT.parent / "PAI" / "pai_theme_scores.dta"
GEO_PATH  = Path(r"C:\Users\ankita\Dropbox\Bihar Gates Team\3_Jeevika"
                  r"\4_MIS_Dashboard_Data\2_Data\3_Geo\bihar_districts.geojson")
HTML_OUT  = ROOT / "dashboard.html"

# ── Palette (deep red theme, matching 7_Optimal GPWard Sizes/dashboard) ──────
RED       = "#7a1f2b"
RED_DARK  = "#5a1620"
RED_TINT  = "#f7ecec"
INK       = "#222"; MUTE = "#666"
GRID      = "#e8ecf0"; PAPER = "#ffffff"
FONT      = dict(family="'Segoe UI', Arial, sans-serif", color=INK)
REDS_SCALE = 'Reds'

BIHAR_LABEL = "Bihar (All Districts)"

PROJ_COL = 'proj_per_gp'
COST_COL = 'cost_per_gp_lakh'


# ── Load data ────────────────────────────────────────────────────────────────
def load_data():
    df = pd.read_csv(DATA_CSV)
    df['n_projects'] = df['n_projects'].astype(int)
    df['tot_cost']   = df['tot_cost'].astype(float)

    gps = pd.read_stata(POP_DTA)[['DistrictName', 'n_gps']]
    df = df.merge(gps, on='DistrictName', how='left')
    if df['n_gps'].isna().any():
        missing = df.loc[df['n_gps'].isna(), 'DistrictName'].unique()
        raise ValueError(f"No GP-count match for districts: {list(missing)}")

    df[PROJ_COL] = df['n_projects'] / df['n_gps']
    df[COST_COL] = df['tot_cost'] / df['n_gps'] / 1e5  # Rs. lakh per GP
    return df


PAI_THEME_COLS = [f'Theme_{i}' for i in range(1, 10)]


def load_pai():
    pai = pd.read_stata(PAI_DTA)
    reader = pd.io.stata.StataReader(PAI_DTA)
    labels = reader.variable_labels()
    # variable label is "PAI score: <full theme name>" - build a dropdown
    # label matching the GPDP ThemeName convention ("Theme N - <name>")
    theme_names = {c: f"Theme {c.split('_')[1]} - {labels[c].replace('PAI score: ', '')}"
                   for c in PAI_THEME_COLS}
    return pai, theme_names


def load_geojson():
    with open(GEO_PATH, encoding='utf-8') as f:
        gj = json.load(f)
    for feat in gj['features']:
        d = feat['properties']['dist']
        feat['properties']['dist'] = 'KAIMUR (BHABUA)' if d == 'KAIMUR' else d
    return gj


def div(fig, first=False):
    return pio.to_html(fig, include_plotlyjs=('inline' if first else False),
                        full_html=False, config={'displayModeBar': False, 'responsive': True})


def _bar_colors(values, scale, grey='#ddd'):
    valid = [v for v in values if v is not None]
    if not valid:
        return [grey] * len(values)
    vmin, vmax = min(valid), max(valid)
    out = []
    for v in values:
        if v is None:
            out.append(grey)
        else:
            t = (v - vmin) / (vmax - vmin) if vmax > vmin else 0.5
            out.append(_sample_cs(scale, [t])[0])
    return out


def fmt_proj_rate(v):
    return f"{v:,.2f} per GP"


def fmt_cost_rate(v):
    return f"Rs. {v:,.2f} lakh per GP"


def _xrange(vals):
    """Per-entity x-axis range so small entities aren't dwarfed by the
    largest one's fixed scale (e.g. Bihar aggregate vs a single district)."""
    m = max(vals) if vals else 0
    return [0, m * 1.12] if m > 0 else [0, 1]


def _hover(labels, rate_vals, raw_vals, is_proj):
    out = []
    for lab, rate, raw in zip(labels, rate_vals, raw_vals):
        if is_proj:
            out.append(f'<b>{lab}</b><br>{fmt_proj_rate(rate)}<br>({raw:,.0f} projects total)<extra></extra>')
        else:
            out.append(f'<b>{lab}</b><br>{fmt_cost_rate(rate)}<br>(Rs. {raw:,.0f} total)<extra></extra>')
    return out


# ── SECTION 1: District x Theme bars (dropdown: 38 districts + Bihar) ────────
def build_district_entities(df):
    districts = sorted(df['DistrictName'].unique())
    total_bihar_gps = df.drop_duplicates('DistrictName')['n_gps'].sum()

    bihar = df.groupby('ThemeName', as_index=False)[['n_projects', 'tot_cost']].sum()
    bihar[PROJ_COL] = bihar['n_projects'] / total_bihar_gps
    bihar[COST_COL] = bihar['tot_cost'] / total_bihar_gps / 1e5
    bihar['n_gps'] = total_bihar_gps  # so district_descs() picks the correct denominator

    entities = [(d, df[df['DistrictName'] == d]) for d in districts]
    entities.append((BIHAR_LABEL, bihar))
    return entities


def fig_entity_bars(entities, metric_col, raw_col, xaxis_title, is_proj, with_dropdown):
    fig = go.Figure()
    buttons = []
    cat_orders = []
    ranges = []

    for i, (label, tdf) in enumerate(entities):
        s = tdf[['ThemeName', metric_col, raw_col]].dropna().sort_values(metric_col)
        themes = s['ThemeName'].tolist()
        vals = s[metric_col].tolist()
        raws = s[raw_col].tolist()
        colors = _bar_colors(vals, REDS_SCALE)
        hover = _hover(themes, vals, raws, is_proj)

        fig.add_trace(go.Bar(
            x=vals, y=themes, orientation='h', visible=(i == 0),
            marker=dict(color=colors, line=dict(width=0)),
            hovertemplate=hover, showlegend=False,
        ))
        cat_orders.append(themes)
        rng = _xrange(vals)
        ranges.append(rng)
        if with_dropdown:
            buttons.append(dict(
                label=label, method='update',
                args=[{'visible': [j == i for j in range(len(entities))]},
                      {'yaxis.categoryorder': 'array', 'yaxis.categoryarray': themes,
                       'xaxis.range': rng}],
            ))

    layout = dict(
        height=420, margin=dict(l=190, r=20, t=(78 if with_dropdown else 46), b=40),
        paper_bgcolor=PAPER, plot_bgcolor=PAPER, font=FONT, bargap=0.22,
        xaxis=dict(title=xaxis_title, gridcolor=GRID, zeroline=False, linecolor=GRID,
                   showline=True, tickfont=dict(size=10), range=ranges[0]),
        yaxis=dict(gridcolor=GRID, showgrid=False, tickfont=dict(size=10), linecolor=GRID,
                   automargin=True, categoryorder='array', categoryarray=cat_orders[0]),
        annotations=[dict(text='Sorted low → high (top = highest)', x=0.5, y=1.045, xref='paper', yref='paper',
                          showarrow=False, font=dict(size=10, color=MUTE), xanchor='center')],
    )
    if with_dropdown:
        layout['updatemenus'] = [dict(buttons=buttons, x=0, xanchor='left', y=1.18, yanchor='top',
                                       bgcolor='white', bordercolor=GRID, font=dict(size=11))]
    fig.update_layout(**layout)
    return fig, cat_orders, ranges


def district_descs(entities):
    out = []
    for label, tdf in entities:
        n_gps = tdf['n_gps'].iloc[0] if 'n_gps' in tdf.columns and len(tdf) else None
        n = int(tdf['n_projects'].sum())
        cost = float(tdf['tot_cost'].sum())
        proj_rate = n / n_gps if n_gps else float(tdf[PROJ_COL].mean())
        cost_rate = cost / n_gps / 1e5 if n_gps else float(tdf[COST_COL].mean())
        n_th = tdf['ThemeName'].nunique()
        out.append(f"{label}: {fmt_proj_rate(proj_rate)} ({n:,} projects total) · "
                    f"{fmt_cost_rate(cost_rate)} (Rs. {cost:,.0f} total), across {n_th} theme(s).")
    return out


# ── SECTION 2a: District ranking by theme (dropdown: themes) ─────────────────
def build_theme_entities(df):
    totals = df.groupby('ThemeName')[PROJ_COL].sum().sort_values(ascending=False)
    themes = totals.index.tolist()
    return [(t, df[df['ThemeName'] == t]) for t in themes]


def fig_theme_rank_bars(entities, metric_col, raw_col, xaxis_title, is_proj, with_dropdown):
    fig = go.Figure()
    buttons = []
    cat_orders = []
    ranges = []

    for i, (theme, tdf) in enumerate(entities):
        s = tdf[['DistrictName', metric_col, raw_col]].dropna().sort_values(metric_col)
        dists = s['DistrictName'].tolist()
        vals = s[metric_col].tolist()
        raws = s[raw_col].tolist()
        colors = _bar_colors(vals, REDS_SCALE)
        hover = _hover(dists, vals, raws, is_proj)

        fig.add_trace(go.Bar(
            x=vals, y=dists, orientation='h', visible=(i == 0),
            marker=dict(color=colors, line=dict(width=0)),
            hovertemplate=hover, showlegend=False,
        ))
        cat_orders.append(dists)
        rng = _xrange(vals)
        ranges.append(rng)
        if with_dropdown:
            buttons.append(dict(
                label=theme, method='update',
                args=[{'visible': [j == i for j in range(len(entities))]},
                      {'yaxis.categoryorder': 'array', 'yaxis.categoryarray': dists,
                       'xaxis.range': rng}],
            ))

    layout = dict(
        height=760, margin=dict(l=195, r=20, t=(78 if with_dropdown else 46), b=40),
        paper_bgcolor=PAPER, plot_bgcolor=PAPER, font=FONT, bargap=0.18,
        xaxis=dict(title=xaxis_title, gridcolor=GRID, zeroline=False, linecolor=GRID,
                   showline=True, tickfont=dict(size=9), range=ranges[0]),
        yaxis=dict(gridcolor=GRID, showgrid=False, tickfont=dict(size=8), linecolor=GRID,
                   automargin=True, categoryorder='array', categoryarray=cat_orders[0]),
        annotations=[dict(text='Sorted low → high (top = highest-ranked district)', x=0.5, y=1.025,
                          xref='paper', yref='paper', showarrow=False,
                          font=dict(size=10, color=MUTE), xanchor='center')],
    )
    if with_dropdown:
        layout['updatemenus'] = [dict(buttons=buttons, x=0, xanchor='left', y=1.1, yanchor='top',
                                       bgcolor='white', bordercolor=GRID, font=dict(size=11))]
    fig.update_layout(**layout)
    return fig, cat_orders, ranges


def theme_descs(entities, total_bihar_gps):
    # Denominator is ALWAYS Bihar's total GP count, not sum(n_gps) over the
    # rows present for this theme - some themes (1, 2, 7, 9) are missing rows
    # for districts with zero projects under that theme (the CSV only has
    # rows for District x Theme pairs with >=1 project), so summing n_gps
    # over present rows would silently undercount the true total.
    out = []
    for theme, tdf in entities:
        n = int(tdf['n_projects'].sum())
        cost = float(tdf['tot_cost'].sum())
        proj_rate = n / total_bihar_gps
        cost_rate = cost / total_bihar_gps / 1e5
        n_d = tdf['DistrictName'].nunique()
        out.append(f"{theme}: {fmt_proj_rate(proj_rate)} ({n:,} projects total) · "
                    f"{fmt_cost_rate(cost_rate)} (Rs. {cost:,.0f} total), across {n_d} district(s) with recorded activity.")
    return out


# ── SECTION 2b: Density maps (own dropdown: themes) ───────────────────────────
def fig_theme_choropleth(entities, metric_col, raw_col, geojson, unit, is_proj, with_dropdown):
    all_dists = sorted(set(f['properties']['dist'] for f in geojson['features']))
    fig = go.Figure()
    buttons = []

    for i, (theme, tdf) in enumerate(entities):
        s = tdf.set_index('DistrictName')[metric_col]
        r = tdf.set_index('DistrictName')[raw_col]
        vals = [float(s.get(d, 0.0)) for d in all_dists]
        raws = [float(r.get(d, 0.0)) for d in all_dists]
        hover = _hover(all_dists, vals, raws, is_proj)

        fig.add_trace(go.Choropleth(
            geojson=geojson, locations=all_dists, z=vals, featureidkey='properties.dist',
            colorscale=REDS_SCALE, visible=(i == 0), zauto=True,
            marker_line_color='white', marker_line_width=0.8,
            colorbar=dict(thickness=11, len=0.6, y=0.42,
                          title=dict(text=unit, font=dict(size=9)), tickfont=dict(size=8)),
            hovertemplate=hover,
        ))
        if with_dropdown:
            buttons.append(dict(
                label=theme, method='restyle',
                args=[{'visible': [j == i for j in range(len(entities))]}],
            ))

    layout = dict(
        geo=dict(fitbounds='locations', visible=False, projection_type='mercator', bgcolor=PAPER,
                 domain=dict(x=[0, 1], y=[0, 0.94])),
        margin=dict(l=0, r=0, t=(58 if with_dropdown else 10), b=10),
        height=460, paper_bgcolor=PAPER, font=FONT, autosize=True,
    )
    if with_dropdown:
        layout['updatemenus'] = [dict(buttons=buttons, x=0, xanchor='left', y=1.1, yanchor='top',
                                       bgcolor='white', bordercolor=GRID, font=dict(size=11))]
    fig.update_layout(**layout)
    return fig


# ── SECTION 4: PAI Performance Analysis (own dropdown: 9 themes + Overall) ──
def build_pai_entities(pai, theme_names):
    entities = [(theme_names[c], pai.set_index('DistrictName')[c]) for c in PAI_THEME_COLS]
    entities.append(('Overall - PAI Composite Score', pai.set_index('DistrictName')['Overall']))
    return entities


def fig_pai_rank_bars(entities, with_dropdown):
    fig = go.Figure()
    buttons = []
    cat_orders = []
    ranges = []

    for i, (label, s) in enumerate(entities):
        s = s.dropna().sort_values()
        dists = s.index.tolist()
        vals = s.tolist()
        colors = _bar_colors(vals, REDS_SCALE)
        hover = [f'<b>{d}</b><br>PAI score: {v:.2f}<extra></extra>' for d, v in zip(dists, vals)]

        fig.add_trace(go.Bar(
            x=vals, y=dists, orientation='h', visible=(i == 0),
            marker=dict(color=colors, line=dict(width=0)),
            hovertemplate=hover, showlegend=False,
        ))
        cat_orders.append(dists)
        rng = [0, 100]
        ranges.append(rng)
        if with_dropdown:
            buttons.append(dict(
                label=label, method='update',
                args=[{'visible': [j == i for j in range(len(entities))]},
                      {'yaxis.categoryorder': 'array', 'yaxis.categoryarray': dists,
                       'xaxis.range': rng}],
            ))

    layout = dict(
        height=760, margin=dict(l=195, r=20, t=(78 if with_dropdown else 46), b=40),
        paper_bgcolor=PAPER, plot_bgcolor=PAPER, font=FONT, bargap=0.18,
        xaxis=dict(title='PAI Score (0-100)', gridcolor=GRID, zeroline=False, linecolor=GRID,
                   showline=True, range=ranges[0]),
        yaxis=dict(gridcolor=GRID, showgrid=False, tickfont=dict(size=8), linecolor=GRID,
                   automargin=True, categoryorder='array', categoryarray=cat_orders[0]),
        annotations=[dict(text='Sorted low → high (top = highest-scoring district)', x=0.5, y=1.025,
                          xref='paper', yref='paper', showarrow=False,
                          font=dict(size=10, color=MUTE), xanchor='center')],
    )
    if with_dropdown:
        layout['updatemenus'] = [dict(buttons=buttons, x=0, xanchor='left', y=1.1, yanchor='top',
                                       bgcolor='white', bordercolor=GRID, font=dict(size=11))]
    fig.update_layout(**layout)
    return fig, cat_orders, ranges


def fig_pai_choropleth(entities, geojson, with_dropdown):
    all_dists = sorted(set(f['properties']['dist'] for f in geojson['features']))
    fig = go.Figure()
    buttons = []

    for i, (label, s) in enumerate(entities):
        vals = [float(s.get(d, None)) if d in s.index else None for d in all_dists]
        hover = [f'<b>{d}</b><br>PAI score: {v:.2f}<extra></extra>' if v is not None
                 else f'<b>{d}</b><br>No data<extra></extra>' for d, v in zip(all_dists, vals)]

        fig.add_trace(go.Choropleth(
            geojson=geojson, locations=all_dists, z=vals, featureidkey='properties.dist',
            colorscale=REDS_SCALE, visible=(i == 0), zauto=True,
            marker_line_color='white', marker_line_width=0.8,
            colorbar=dict(thickness=11, len=0.6, y=0.42,
                          title=dict(text='PAI score', font=dict(size=9)), tickfont=dict(size=8)),
            hovertemplate=hover,
        ))
        if with_dropdown:
            buttons.append(dict(
                label=label, method='restyle',
                args=[{'visible': [j == i for j in range(len(entities))]}],
            ))

    layout = dict(
        geo=dict(fitbounds='locations', visible=False, projection_type='mercator', bgcolor=PAPER,
                 domain=dict(x=[0, 1], y=[0, 0.94])),
        margin=dict(l=0, r=0, t=(58 if with_dropdown else 10), b=10),
        height=460, paper_bgcolor=PAPER, font=FONT, autosize=True,
    )
    if with_dropdown:
        layout['updatemenus'] = [dict(buttons=buttons, x=0, xanchor='left', y=1.1, yanchor='top',
                                       bgcolor='white', bordercolor=GRID, font=dict(size=11))]
    fig.update_layout(**layout)
    return fig


def pai_descs(entities):
    out = []
    for label, s in entities:
        s = s.dropna()
        out.append(f"{label}: Bihar average {s.mean():.2f}, ranging from {s.min():.2f} "
                    f"({s.idxmin().title()}) to {s.max():.2f} ({s.idxmax().title()}), across {len(s)} district(s).")
    return out


def fig_investment_vs_pai(df, pai):
    dist = df.groupby('DistrictName').agg(
        n_projects=('n_projects', 'sum'), tot_cost=('tot_cost', 'sum'), n_gps=('n_gps', 'first'),
    ).reset_index()
    dist['cost_per_gp_lakh'] = dist['tot_cost'] / dist['n_gps'] / 1e5
    m = dist.merge(pai[['DistrictName', 'Overall']], on='DistrictName')
    corr = m['cost_per_gp_lakh'].corr(m['Overall'])

    fig = go.Figure(go.Scatter(
        x=m['cost_per_gp_lakh'], y=m['Overall'], mode='markers+text',
        text=[d.title() for d in m['DistrictName']], textposition='top center',
        textfont=dict(size=8, color=MUTE),
        marker=dict(size=10, color=RED, line=dict(width=1, color='white')),
        hovertemplate='<b>%{text}</b><br>Cost/GP: Rs. %{x:.1f} lakh<br>PAI Overall: %{y:.2f}<extra></extra>',
        showlegend=False,
    ))
    fig.update_layout(
        height=460, margin=dict(l=60, r=30, t=50, b=55),
        paper_bgcolor=PAPER, plot_bgcolor=PAPER, font=FONT,
        xaxis=dict(title='GPDP Estimated Cost per GP (Rs. Lakh)', gridcolor=GRID, zeroline=False,
                   linecolor=GRID, showline=True),
        yaxis=dict(title='PAI Overall Score', gridcolor=GRID, zeroline=False, linecolor=GRID, showline=True),
        annotations=[dict(text=f'Correlation (Cost/GP, PAI Overall) = {corr:.2f} — weak negative',
                          x=0.5, y=1.06, xref='paper', yref='paper', showarrow=False,
                          font=dict(size=11, color=MUTE), xanchor='center')],
    )
    return fig


# ── Assemble HTML ──────────────────────────────────────────────────────────────
def build_html(df, geojson, pai, pai_theme_names):
    n_districts = df['DistrictName'].nunique()
    n_themes    = df['ThemeName'].nunique()
    total_proj  = int(df['n_projects'].sum())
    total_cost  = float(df['tot_cost'].sum())
    total_gps   = float(df.drop_duplicates('DistrictName')['n_gps'].sum())
    bihar_proj_rate = total_proj / total_gps
    bihar_cost_rate = total_cost / total_gps / 1e5
    bihar_pai_avg   = float(pai['Overall'].mean())

    dist_entities  = build_district_entities(df)
    theme_entities = build_theme_entities(df)
    pai_entities   = build_pai_entities(pai, pai_theme_names)

    f_dist_proj, dist_proj_cats, dist_proj_rng = fig_entity_bars(
        dist_entities, PROJ_COL, 'n_projects', 'Projects per Gram Panchayat', True, with_dropdown=True)
    f_dist_cost, dist_cost_cats, dist_cost_rng = fig_entity_bars(
        dist_entities, COST_COL, 'tot_cost', "Estimated Cost per GP (Rs. Lakh)", False, with_dropdown=False)

    f_theme_proj, theme_proj_cats, theme_proj_rng = fig_theme_rank_bars(
        theme_entities, PROJ_COL, 'n_projects', 'Projects per Gram Panchayat', True, with_dropdown=True)
    f_theme_cost, theme_cost_cats, theme_cost_rng = fig_theme_rank_bars(
        theme_entities, COST_COL, 'tot_cost', "Estimated Cost per GP (Rs. Lakh)", False, with_dropdown=False)

    f_theme_map_proj = fig_theme_choropleth(theme_entities, PROJ_COL, 'n_projects', geojson,
                                             'Projects/GP', True, with_dropdown=True)
    f_theme_map_cost = fig_theme_choropleth(theme_entities, COST_COL, 'tot_cost', geojson,
                                             'Rs. Lakh/GP', False, with_dropdown=False)

    f_pai_rank, pai_cats, pai_rng = fig_pai_rank_bars(pai_entities, with_dropdown=True)
    f_pai_map  = fig_pai_choropleth(pai_entities, geojson, with_dropdown=False)
    f_pai_scatter = fig_investment_vs_pai(df, pai)

    _first = [True]
    def render(fig):
        h = div(fig, first=_first[0])
        _first[0] = False
        return h

    # Render order must match the HTML display order below - the first div
    # rendered gets the inline Plotly.js bundle, and it must be first in the
    # DOM too, or later figures would call Plotly.newPlot() before the
    # library that defines it has loaded.
    d_theme_map_proj = render(f_theme_map_proj)
    d_theme_map_cost = render(f_theme_map_cost)
    d_theme_proj     = render(f_theme_proj)
    d_theme_cost     = render(f_theme_cost)
    d_dist_proj      = render(f_dist_proj)
    d_dist_cost      = render(f_dist_cost)
    d_pai_rank       = render(f_pai_rank)
    d_pai_map        = render(f_pai_map)
    d_pai_scatter    = render(f_pai_scatter)

    dist_descs_js      = json.dumps(district_descs(dist_entities))
    dist_cost_cats_js  = json.dumps(dist_cost_cats)
    dist_cost_rng_js   = json.dumps(dist_cost_rng)
    theme_descs_js      = json.dumps(theme_descs(theme_entities, total_gps))
    theme_cost_cats_js  = json.dumps(theme_cost_cats)
    theme_cost_rng_js   = json.dumps(theme_cost_rng)
    map_descs_js         = json.dumps(theme_descs(theme_entities, total_gps))
    pai_descs_js         = json.dumps(pai_descs(pai_entities))

    kpi_html = f"""
<div class="kpi-strip">
  <div class="kpi-box">
    <div class="kpi-val">{n_districts:,}</div>
    <div class="kpi-lab">Districts</div>
  </div>
  <div class="kpi-box">
    <div class="kpi-val">{n_themes:,}</div>
    <div class="kpi-lab">GPDP Themes</div>
  </div>
  <div class="kpi-box">
    <div class="kpi-val">{bihar_proj_rate:,.2f}</div>
    <div class="kpi-lab">Projects per Gram Panchayat (Bihar avg)</div>
  </div>
  <div class="kpi-box">
    <div class="kpi-val">Rs. {bihar_cost_rate:,.2f} L</div>
    <div class="kpi-lab">Estimated Cost per GP, Rs. Lakh (Bihar avg)</div>
  </div>
  <div class="kpi-box">
    <div class="kpi-val">{bihar_pai_avg:,.2f}</div>
    <div class="kpi-lab">PAI Overall Score, 0-100 (simple avg across districts)</div>
  </div>
</div>"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>GPDP Theme-wise Dashboard — Bihar</title>
<style>
*, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{ background: #f7f8fa; color: {INK}; font-family: 'Segoe UI', Arial, sans-serif; }}
header {{
  background: {RED}; color: white; padding: 18px 32px;
  display: flex; align-items: baseline; gap: 16px;
}}
header h1 {{ font-size: 1.25rem; font-weight: 700; letter-spacing: .02em; }}
header span {{ font-size: .82rem; opacity: .75; }}
.kpi-strip {{
  display: flex; gap: 14px;
  padding: 16px 32px; background: #f4eded;
  border-bottom: 1px solid {GRID};
}}
.kpi-box {{
  flex: 1; background: #fff; border-radius: 8px;
  box-shadow: 0 1px 4px rgba(0,0,0,.08);
  padding: 14px 16px; text-align: center;
  border-top: 4px solid {RED};
}}
.kpi-val {{ font-size: 1.5rem; font-weight: 700; color: {RED}; line-height: 1.1; }}
.kpi-lab {{ font-size: .77rem; color: {MUTE}; margin-top: 5px; line-height: 1.4; }}
.wrap {{ padding: 26px 32px; max-width: 1400px; margin: 0 auto; }}
.card {{
  background: #fff; border-radius: 8px;
  box-shadow: 0 1px 4px rgba(0,0,0,.08);
  padding: 22px 26px; margin-bottom: 22px;
}}
.card h2 {{ font-size: 1.05rem; font-weight: 700; color: {RED}; margin-bottom: 5px; }}
.card h3 {{ font-size: .92rem; font-weight: 700; color: #333; margin-bottom: 8px; }}
.card p.subtitle {{ font-size: .87rem; color: #555; line-height: 1.55; }}
.highlight-intro {{
  font-size: .87rem; background: #f7f5f0; border: 1px solid #ddd6c8;
  padding: 12px 16px; border-radius: 6px; color: #5a5548; margin: 12px 0 0 0;
  line-height: 1.55; font-style: italic; font-weight: 400;
}}
.ch-note {{ font-size: .82rem; color: {MUTE}; margin-bottom: 10px; line-height: 1.5; }}
.split-row {{ display: flex; gap: 18px; align-items: flex-start; flex-wrap: wrap; }}
.split-col {{ flex: 1 1 46%; min-width: 320px; }}
.outcome-desc {{
  font-size: .85rem; color: {MUTE}; line-height: 1.6;
  background: rgba(247,236,236,0.95); border: 1px solid {RED};
  border-radius: 5px; padding: 10px 16px; margin-top: 12px;
}}
footer {{
  text-align: center; font-size: .75rem; color: #aaa;
  padding: 18px 32px 24px; border-top: 1px solid {GRID};
  margin-top: 8px; line-height: 1.7;
}}
</style>
</head>
<body>
<header>
  <h1>GPDP Theme-wise Dashboard — Bihar</h1>
  <span>Normalized GPDP project intensity and estimated cost, across {n_themes} themes ({total_proj:,} projects · Rs. {total_cost:,.0f} total, statewide)</span>
</header>
{kpi_html}

<div class="wrap">
  <div class="highlight-intro">Both projects and estimated cost are shown per Gram Panchayat
  (GPDP funds and projects are allocated to GPs as the planning unit, not to residents directly).
  Raw district totals mechanically favor districts with more GPs regardless of actual investment
  intensity — see hover tooltips and description text for the underlying raw totals.</div>

  <div class="card">
    <h2>Density Maps by Theme</h2>
    <p class="subtitle">Bihar districts shaded by the selected theme's per-GP projects and
    estimated cost. This dropdown is independent of the ranking charts below.</p>
    <div class="split-row" style="margin-top:16px">
      <div class="split-col" id="theme-map-proj-wrap">{d_theme_map_proj}</div>
      <div class="split-col" id="theme-map-cost-wrap">{d_theme_map_cost}</div>
    </div>
    <div class="outcome-desc" id="map-desc"></div>
  </div>

  <div class="card">
    <h2>District Ranking by Theme</h2>
    <p class="subtitle">Use the dropdown to select a GPDP theme. Both ranking charts (all 38
    districts, normalized) update together, each rescaled to that theme's own data.</p>
    <div class="split-row" style="margin-top:16px">
      <div class="split-col" id="theme-proj-wrap">{d_theme_proj}</div>
      <div class="split-col" id="theme-cost-wrap">{d_theme_cost}</div>
    </div>
    <div class="outcome-desc" id="theme-desc"></div>
  </div>

  <div class="card">
    <h2>Projects &amp; Cost by Theme, per District</h2>
    <p class="subtitle">Use the dropdown to select a district (or "{BIHAR_LABEL}" for the state
    aggregate — the 39th option). Both charts update together, each rescaled to that district's
    own data.</p>
    <div class="split-row" style="margin-top:16px">
      <div class="split-col" id="dist-proj-wrap">{d_dist_proj}</div>
      <div class="split-col" id="dist-cost-wrap">{d_dist_cost}</div>
    </div>
    <div class="outcome-desc" id="dist-desc"></div>
  </div>

  <div class="card">
    <h2>PAI Performance Analysis</h2>
    <p class="subtitle">PAI (Panchayat Achievement Index) scores measure actual panchayat
    performance, 0-100, independent of GPDP investment. Use the dropdown to select a theme (or
    "Overall" for the composite score) — this dropdown is independent of the GPDP dropdowns above.</p>
    <div class="split-row" style="margin-top:16px">
      <div class="split-col" id="pai-rank-wrap">{d_pai_rank}</div>
      <div class="split-col" id="pai-map-wrap">{d_pai_map}</div>
    </div>
    <div class="outcome-desc" id="pai-desc"></div>
    <div class="highlight-intro" style="margin-top:20px">Does more GPDP investment translate
    into better PAI performance? Comparing per-GP cost against each district's PAI Overall score
    shows a weak negative relationship — investment volume alone does not explain performance.</div>
    <div style="margin-top:14px">{d_pai_scatter}</div>
  </div>
</div>

<footer>
  Source: GPDP admin data (ThemeName x DistrictName), collapsed in 01_gpdp_theme_wise_analysis.do
  (Part IV). Denominator - Gram Panchayat count by district - from
  output/PAI/district_population_2011.dta (Part V). Both projects and cost (Rs. lakh) shown per
  GP; raw totals in hover/description text.
</footer>

<script>
var DIST_DESCS = {dist_descs_js};
var DIST_COST_CATS = {dist_cost_cats_js};
var DIST_COST_RNG = {dist_cost_rng_js};
var THEME_DESCS = {theme_descs_js};
var THEME_COST_CATS = {theme_cost_cats_js};
var THEME_COST_RNG = {theme_cost_rng_js};
var MAP_DESCS = {map_descs_js};
var PAI_DESCS = {pai_descs_js};

function wireMulti(sourceWrapId, targets, descId, DESCS) {{
  var srcDiv = document.querySelector('#' + sourceWrapId + ' .plotly-graph-div');
  if (descId) document.getElementById(descId).textContent = DESCS[0];
  if (!srcDiv) return;
  srcDiv.on('plotly_buttonclicked', function(evtData) {{
    var idx = evtData.active;
    if (descId) document.getElementById(descId).textContent = DESCS[idx];
    targets.forEach(function(t) {{
      var el = document.querySelector('#' + t.wrapId + ' .plotly-graph-div');
      if (!el) return;
      var vis = new Array(t.n).fill(false);
      vis[idx] = true;
      if (t.kind === 'restyle') {{
        Plotly.restyle(el, {{visible: vis}});
      }} else if (t.kind === 'bar') {{
        Plotly.update(el, {{visible: vis}}, {{
          'yaxis.categoryorder': 'array',
          'yaxis.categoryarray': t.catOrders[idx],
          'xaxis.range': t.ranges[idx],
        }});
      }}
    }});
  }});
}}

window.addEventListener('load', function() {{
  wireMulti('dist-proj-wrap', [
    {{wrapId: 'dist-cost-wrap', kind: 'bar', n: DIST_COST_CATS.length,
      catOrders: DIST_COST_CATS, ranges: DIST_COST_RNG}},
  ], 'dist-desc', DIST_DESCS);

  wireMulti('theme-proj-wrap', [
    {{wrapId: 'theme-cost-wrap', kind: 'bar', n: THEME_COST_CATS.length,
      catOrders: THEME_COST_CATS, ranges: THEME_COST_RNG}},
  ], 'theme-desc', THEME_DESCS);

  wireMulti('theme-map-proj-wrap', [
    {{wrapId: 'theme-map-cost-wrap', kind: 'restyle', n: MAP_DESCS.length}},
  ], 'map-desc', MAP_DESCS);

  wireMulti('pai-rank-wrap', [
    {{wrapId: 'pai-map-wrap', kind: 'restyle', n: PAI_DESCS.length}},
  ], 'pai-desc', PAI_DESCS);

  // Defensive resize pass: figures below very tall bar charts can compute a
  // zero/stale width on first synchronous paint - nudge them once layout settles.
  document.querySelectorAll('.plotly-graph-div').forEach(function(gd) {{
    try {{ Plotly.Plots.resize(gd); }} catch (e) {{}}
  }});
  setTimeout(function() {{
    document.querySelectorAll('.plotly-graph-div').forEach(function(gd) {{
      try {{ Plotly.Plots.resize(gd); }} catch (e) {{}}
    }});
  }}, 300);
}});
</script>
</body>
</html>"""

    HTML_OUT.write_text(html, encoding='utf-8')
    print(f"Saved: {HTML_OUT} ({HTML_OUT.stat().st_size/1e6:.1f} MB)")


if __name__ == '__main__':
    df = load_data()
    geojson = load_geojson()
    pai, pai_theme_names = load_pai()
    build_html(df, geojson, pai, pai_theme_names)
