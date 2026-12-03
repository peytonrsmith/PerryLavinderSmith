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
from branca.element import MacroElement, Template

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
# SITE SYMBOLOGY: 5 quantile classes, each with its own size and gray shade
# Quantile classes put ~20% of detected sites in each class, so sizes and
# shades are spread evenly across the map instead of most sites looking alike
N_CLASSES = 5
RADII = [2.5, 3.5, 5, 6.5, 8.5]                                   # px, small to large
GRAYS = ['#d9d9d9', '#bdbdbd', '#969696', '#636363', '#252525']   # light to dark

detected = sites['mean_concentration_water'] > 0
conc_class, CLASS_EDGES = pd.qcut(sites.loc[detected, 'mean_concentration_water'],
                                 q=N_CLASSES, labels=False, retbins=True, duplicates='drop')
sites['conc_class'] = conc_class  # class edges (µg/L) are kept for the legend
sites['no_data'] = sites['conc_class'].isna()

sites['radius'] = sites['conc_class'].map(lambda c: 2 if pd.isna(c) else RADII[int(c)])
sites['fill'] = sites['conc_class'].map(lambda c: '#ffffff' if pd.isna(c) else GRAYS[int(c)])

# Draw big circles first so small ones sit on top and stay clickable
sites = sites.sort_values('mean_concentration_water', ascending=False, na_position='first')


def site_style(feature):
    """Per-site style from its concentration class; hollow marker if no detection."""
    p = feature['properties']
    if p['no_data']:
        return {'radius': 2, 'fillOpacity': 0, 'color': '#777777', 'weight': 0.8}
    return {'radius': p['radius'], 'fillColor': p['fill'], 'fillOpacity': 0.85,
            'color': '#ffffff', 'weight': 0.6}


def site_legend_html():
    """One legend for the sites: size + shade per class, with µg/L ranges."""
    def fmt(v):
        return f'{v:.2g}' if v < 1 else f'{v:,.1f}'

    rows = ''
    for i in range(len(CLASS_EDGES) - 1):
        d = 2 * RADII[i]
        rows += (
            f'<div style="display:flex;align-items:center;margin:1px 0;">'
            f'<div style="width:{2 * max(RADII) + 2}px;display:flex;justify-content:center;">'
            f'<div style="width:{d}px;height:{d}px;border-radius:50%;background:{GRAYS[i]};'
            f'border:1px solid #888;"></div></div>'
            f'<span style="margin-left:6px;">{fmt(CLASS_EDGES[i])} to {fmt(CLASS_EDGES[i + 1])}</span></div>'
        )
    return (
        '<div style="background:rgba(255,255,255,0.9);padding:4px 7px;'
        'border:1px solid #ccc;border-radius:4px;font-size:11px;line-height:1.2;'
        'font-family:sans-serif;">'
        '<b>Stream conc. (µg/L)</b>' + rows + '</div>'
    )


class SiteLegend(MacroElement):
    """Adds the site legend as a real Leaflet control in the top right, so it
    stacks with the other map controls instead of floating over the map."""
    def __init__(self, html):
        super().__init__()
        self._name = 'SiteLegend'
        self.html = html
        self._template = Template("""
        {% macro script(this, kwargs) %}
        var siteLegend = L.control({position: 'topright'});
        siteLegend.onAdd = function () {
            var div = L.DomUtil.create('div');
            div.innerHTML = {{ this.html|tojson }};
            return div;
        };
        siteLegend.addTo({{ this._parent.get_name() }});
        {% endmacro %}
        """)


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

    # Monitoring sites: size + gray shade by concentration class (set in site_style)
    stations.explore(
        m=m,
        marker_kwds={'radius': 3},
        style_kwds={'style_function': site_style},
        tooltip=['station_nm', 'mean_concentration_water', 'mean_pesticide_use'],
        tooltip_kwds={'aliases': ['Station', 'Concentration (µg/L)', 'Pesticide use (kg)']},
        popup=['station_nm', 'site_id', 'state_cd', 'huc_cd', 'Drainage_area_km2',
               'mean_concentration_water', 'mean_pesticide_use'],
        popup_kwds={'aliases': ['Station', 'Site ID', 'State', 'HUC', 'Drainage area (km²)',
                                'Concentration (µg/L)', 'Pesticide use (kg)']},
        name='Monitoring sites',
    )

    # Site legend (top right, under the layer button, so it stays visible at any map height)
    m.add_child(SiteLegend(site_legend_html()))

    # Start zoomed to the lower 48
    m.fit_bounds([[24.5, -125], [49.5, -66.5]])

    folium.LayerControl().add_to(m)

    # Move the zoom buttons below the legends so they don't overlap
    m.get_root().header.add_child(folium.Element(
        '<style>'
        # Make the map exactly fill its window/iframe, so the page never scrolls
        # and the legends can't slide out of view
        'html, body { height: 100%; margin: 0; overflow: hidden; }'
        '.folium-map { position: absolute !important; top: 0; bottom: 0; '
        'left: 0; right: 0; height: 100% !important; width: 100% !important; }'
        '.leaflet-top.leaflet-left { top: 130px; }'
        '.leaflet-interactive:focus { outline: none; }'  # remove the square click box
        '.maplegend { display: none; }'  # hide the "NaN" box geopandas adds for counties with no data
        '</style>'
    ))
    # Keep the map from jumping when you click a county or site.
    # Clicking focuses the shape, and the browser scrolls the page to "show" it,
    # which shoves the whole map (and legends) up. This stops the focus and
    # snaps any accidental scroll back to the top.
    m.get_root().html.add_child(folium.Element(
        '<script>'
        'document.addEventListener("mousedown", function (e) {'
        '  if (e.target.closest && e.target.closest(".leaflet-interactive")) e.preventDefault();'
        '}, true);'
        'document.addEventListener("scroll", function (e) {'
        '  var t = e.target === document ? document.scrollingElement : e.target;'
        '  if (t && (t.scrollTop || t.scrollLeft)) { t.scrollTop = 0; t.scrollLeft = 0; }'
        '}, true);'
        '</script>'
    ))
    return m

def map_iframe(m):
    """Return the map as an iframe that fills its card's full height.
    Use this in app.py instead of m._repr_html_(), which locks the map to a
    fixed width:height ratio and gets cut off in full screen."""
    import html
    src = html.escape(m.get_root().render())
    return (f'<iframe srcdoc="{src}" style="flex:1 1 auto;width:100%;height:100%;'
            f'min-height:0;border:none;display:block;"></iframe>')

# %%
# MAKE MAP
# Only runs when this file is run directly, not when app.py imports it
if __name__ == '__main__':
    m = make_map(map_df, sites)
    m.save(out_path / 'pesticide_map.html')