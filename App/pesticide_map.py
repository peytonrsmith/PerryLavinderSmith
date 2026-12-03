# %% [markdown]
# # Pesticide Use and Stream Concentrations Map
# - County pesticide use (high estimate, kg), mean 2013–2017
# - USGS stream monitoring sites, mean pesticide concentration in water (µg/L)
#
# **CONDA RECIPE**
# ```bash
# conda create -n env700-shiny -c conda-forge python=3.12 shiny geopandas pandas matplotlib folium mapclassify jupyterlab ipykernel
# ```
#
#
#
# ---
# %%
# SETUP
# Packages
from pathlib import Path
import numpy as np
import pandas as pd
import geopandas as gpd
import folium
import matplotlib
from matplotlib.colors import ListedColormap

# Paths
# All data lives in App/data so the app can be deployed on its own
app_path = Path(__file__).parent.resolve()
data_path = app_path / 'data'
out_path = data_path

# %%
# LOAD COUNTIES
map_df = gpd.read_file(data_path / 'counties_pesticide.gpkg').to_crs('EPSG:4326')

#Simplify Data so the map loads faster
states = map_df[['STATEFP', 'geometry']].dissolve(by='STATEFP')
states['geometry'] = states.geometry.simplify(0.01)

map_df['geometry'] = map_df.geometry.simplify(0.01)

# %%
# LOAD SITES
sites = gpd.read_file(data_path / 'sites.gpkg').to_crs('EPSG:4326')

# Needed to fix my poor mergining in the cleaned_ecotox
sites = sites.drop(columns=[c for c in sites.columns if c.endswith('_y')])
sites.columns = [c.removesuffix('_x') for c in sites.columns]

# Round data for popups
sites['mean_concentration_water'] = sites['mean_concentration_water'].round(3)
sites['mean_pesticide_use'] = sites['mean_pesticide_use'].round(0)
map_df['pest_kg'] = map_df['pest_kg'].round(0)

# Log10 versions for coloring, so the legend has evenly spaced labels
map_df['log_pest_kg'] = np.log10(map_df['pest_kg'].where(map_df['pest_kg'] > 0))
sites['log_conc'] = np.log10(sites['mean_concentration_water'].where(sites['mean_concentration_water'] > 0))

# %%
# SITE SYMBOLOGY: size + grayscale both scale with concentration
# Circle size range in pixels
R_MIN, R_MAX = 3, 14

# Clip the scale at the 2nd/98th percentiles so a few extreme sites
# don't squash everything else into tiny dots
CONC_LO, CONC_HI = sites['log_conc'].quantile([0.02, 0.98])

def conc_to_radius(log_c):
    """Map log10 concentration to a radius so circle AREA grows linearly with log concentration."""
    t = np.clip((log_c - CONC_LO) / (CONC_HI - CONC_LO), 0, 1)
    return np.sqrt(R_MIN**2 + t * (R_MAX**2 - R_MIN**2))

# Sites with no detection / no data get the smallest size and a hollow marker
sites['no_data'] = sites['log_conc'].isna()
sites['radius'] = conc_to_radius(sites['log_conc']).fillna(R_MIN)

# Draw big circles first so small ones sit on top and stay clickable
sites = sites.sort_values('mean_concentration_water', ascending=False, na_position='first')

# Grayscale ramp that starts at light gray instead of white,
# so low sites still show up against the basemap
GRAYS = ListedColormap(matplotlib.colormaps['Greys'](np.linspace(0.3, 1.0, 256)))


def site_style(feature):
    """Per-site style: radius from concentration, hollow marker if no data."""
    props = feature['properties']
    style = {'radius': props['radius']}
    if props['no_data']:
        style.update({'fillOpacity': 0, 'color': '#555555', 'weight': 1})
    return style


def size_legend_html():
    """Small legend box explaining circle sizes, with real µg/L labels."""
    # Pick round reference values (powers of 10) across the scaled range
    exps = np.unique(np.round(np.linspace(CONC_LO, CONC_HI, 3)))
    rows = ''
    for e in exps:
        val = 10 ** e
        d = 2 * float(conc_to_radius(e))
        rows += (
            f'<div style="display:flex;align-items:center;margin:4px 0;">'
            f'<div style="width:{2 * R_MAX}px;display:flex;justify-content:center;">'
            f'<div style="width:{d}px;height:{d}px;border-radius:50%;'
            f'background:#777;border:1px solid #000;"></div></div>'
            f'<span style="margin-left:8px;">{val:g} µg/L</span></div>'
        )
    # Hollow marker for no detection / no data
    d = 2 * R_MIN
    rows += (
        f'<div style="display:flex;align-items:center;margin:4px 0;">'
        f'<div style="width:{2 * R_MAX}px;display:flex;justify-content:center;">'
        f'<div style="width:{d}px;height:{d}px;border-radius:50%;'
        f'border:1px solid #555;"></div></div>'
        f'<span style="margin-left:8px;">No detection / no data</span></div>'
    )
    return (
        '<div style="position:fixed;bottom:30px;right:10px;z-index:9999;'
        'background:white;padding:8px 10px;border:1px solid #ccc;border-radius:4px;'
        'font-size:12px;font-family:sans-serif;">'
        '<b>Stream Concentration</b>' + rows + '</div>'
    )


#Things far beyond my coding ability that I had to ask AI to do because I hate making dashboards
# %%
# FUNCTIONS
def make_map(counties, stations):
    """Build an interactive map with clickable counties and monitoring sites."""
    m = counties.explore(
        column='log_pest_kg',
        cmap='YlOrBr',
        style_kwds={'color': '#999999', 'weight': 0.3},
        missing_kwds={'color': 'white', 'fillOpacity': 0.3},
        highlight_kwds={'color': '#1f4e79', 'weight': 3, 'fillOpacity': 0.8},
        tooltip=['NAME', 'pest_kg'],
        tooltip_kwds={'aliases': ['County', 'Pesticide use (kg)']},
        popup=['NAME', 'GEOID', 'pest_kg'],
        popup_kwds={'aliases': ['County', 'FIPS', 'Pesticide use (kg)']},
        legend_kwds={'caption': 'Mean Annual Pesticide Use, High Estimate (log10 kg)'},
        name='Counties',
        tiles='Esri.WorldGrayCanvas',
    )

    # State boundaries (drawn on top of counties, not clickable)
    folium.GeoJson(
        states,
        name='State boundaries',
        style_function=lambda f: {'color': '#333333', 'weight': 1.2, 'fillOpacity': 0},
        interactive=False,
    ).add_to(m)

    # Monitoring sites: grayscale fill + size both scale with concentration
    stations.explore(
        m=m,
        column='log_conc',
        cmap=GRAYS,
        vmin=CONC_LO,
        vmax=CONC_HI,
        missing_kwds={'color': 'white'},
        marker_kwds={'radius': R_MIN},
        style_kwds={'color': 'black', 'weight': 0.6, 'fillOpacity': 0.75,
                    'style_function': site_style},
        tooltip=['station_nm', 'mean_concentration_water', 'mean_pesticide_use'],
        tooltip_kwds={'aliases': ['Station', 'Concentration (µg/L)', 'Pesticide use (kg)']},
        popup=['station_nm', 'site_id', 'state_cd', 'huc_cd', 'Drainage_area_km2',
               'mean_concentration_water', 'mean_pesticide_use'],
        popup_kwds={'aliases': ['Station', 'Site ID', 'State', 'HUC', 'Drainage area (km²)',
                                'Concentration (µg/L)', 'Pesticide use (kg)']},
        legend_kwds={'caption': 'Stream Concentration (log10 µg/L)'},
        name='Monitoring sites',
    )

    # Size legend (bottom right)
    m.get_root().html.add_child(folium.Element(size_legend_html()))

    folium.LayerControl().add_to(m)

    # Move the zoom buttons below the legends so they don't overlap
    m.get_root().header.add_child(folium.Element(
        '<style>'
        '.leaflet-top.leaflet-left { top: 130px; }'
        '.leaflet-interactive:focus { outline: none; }'  # remove the square click box
        '</style>'
    ))
    return m

# %%
# MAKE MAP
# Only runs when this file is run directly, not when app.py imports it
if __name__ == '__main__':
    m = make_map(map_df, sites)
    m.save(out_path / 'pesticide_map.html')