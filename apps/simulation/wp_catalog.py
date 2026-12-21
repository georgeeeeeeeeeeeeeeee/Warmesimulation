"""Manufacturer anchors and bounded estimates for heat-pump performance maps."""
from __future__ import annotations

import math


_VIESSMANN = "https://www.viessmann.de/de/produkte/waermepumpe/vitocal-300-g-42-kw.html"
_VIESSMANN_IE = "https://www.viessmann.de/de/produkte/waermepumpe/vitocal-300-g-ie.html"
_VIESSMANN_AIR = "https://www.viessmann.de/de/produkte/waermepumpe/vitocal-250-a.html"
_CARRIER = "https://www.carrier.com/commercial/en/eu/products/heating/water-to-water-heat-pumps/61xwhze/"
_2G = "https://2-g.com/de/produkte/waermepumpe/afilia-water-series"

WP_CATALOG = {
    "Viessmann": {
        "Vitocal 250-A Typ 10 230V": {
            "source_type": "Luft/Wasser", "source_ref_c": 7.0, "sink_ref_c": 35.0,
            "heat_ref_kw": 7.3, "cop_ref": 5.3, "p_min_ref_kw": 2.6, "p_max_ref_kw": 12.0,
            "source_bounds_c": (-15.0, 20.0), "sink_bounds_c": (25.0, 70.0),
            "data_status": "Herstelleranker A7/W35; min/max und Kennfeld abgeleitet",
            "source_url": _VIESSMANN_AIR,
        },
        "Vitocal 250-A Typ 10 400V": {
            "source_type": "Luft/Wasser", "source_ref_c": 7.0, "sink_ref_c": 35.0,
            "heat_ref_kw": 7.3, "cop_ref": 5.5, "p_min_ref_kw": 2.6, "p_max_ref_kw": 12.0,
            "source_bounds_c": (-15.0, 20.0), "sink_bounds_c": (25.0, 70.0),
            "data_status": "Herstelleranker A7/W35; min/max und Kennfeld abgeleitet",
            "source_url": _VIESSMANN_AIR,
        },
        "Vitocal 250-A Typ 13": {
            "source_type": "Luft/Wasser", "source_ref_c": 7.0, "sink_ref_c": 35.0,
            "heat_ref_kw": 8.1, "cop_ref": 5.4, "p_min_ref_kw": 2.6, "p_max_ref_kw": 14.0,
            "source_bounds_c": (-15.0, 20.0), "sink_bounds_c": (25.0, 70.0),
            "data_status": "Herstelleranker A7/W35; min/max und Kennfeld abgeleitet",
            "source_url": _VIESSMANN_AIR,
        },
        "Vitocal 250-A Typ 16": {
            "source_type": "Luft/Wasser", "source_ref_c": 7.0, "sink_ref_c": 35.0,
            "heat_ref_kw": 8.5, "cop_ref": 5.3, "p_min_ref_kw": 2.6, "p_max_ref_kw": 16.0,
            "source_bounds_c": (-15.0, 20.0), "sink_bounds_c": (25.0, 70.0),
            "data_status": "Herstelleranker A7/W35; min/max und Kennfeld abgeleitet",
            "source_url": _VIESSMANN_AIR,
        },
        "Vitocal 250-A Typ 19": {
            "source_type": "Luft/Wasser", "source_ref_c": 7.0, "sink_ref_c": 35.0,
            "heat_ref_kw": 9.0, "cop_ref": 5.3, "p_min_ref_kw": 2.6, "p_max_ref_kw": 18.5,
            "source_bounds_c": (-15.0, 20.0), "sink_bounds_c": (25.0, 70.0),
            "data_status": "Herstelleranker A7/W35; min/max und Kennfeld abgeleitet",
            "source_url": _VIESSMANN_AIR,
        },
        "Vitocal 300-G ie 06": {
            "source_type": "Sole/Wasser", "source_ref_c": 0.0, "sink_ref_c": 35.0,
            "heat_ref_kw": 3.25, "cop_ref": 4.7, "p_min_ref_kw": 1.8, "p_max_ref_kw": 9.3,
            "source_bounds_c": (-5.0, 25.0), "sink_bounds_c": (25.0, 70.0),
            "data_status": "Herstelleranker; Kennfeld abgeleitet",
            "source_url": _VIESSMANN_IE,
        },
        "Vitocal 300-G ie 12": {
            "source_type": "Sole/Wasser", "source_ref_c": 0.0, "sink_ref_c": 35.0,
            "heat_ref_kw": 5.26, "cop_ref": 5.0, "p_min_ref_kw": 3.2, "p_max_ref_kw": 12.2,
            "source_bounds_c": (-5.0, 25.0), "sink_bounds_c": (25.0, 70.0),
            "data_status": "Herstelleranker; Kennfeld abgeleitet",
            "source_url": _VIESSMANN_IE,
        },
        "Vitocal 300-G ie 16": {
            "source_type": "Sole/Wasser", "source_ref_c": 0.0, "sink_ref_c": 35.0,
            "heat_ref_kw": 6.16, "cop_ref": 5.0, "p_min_ref_kw": 3.2, "p_max_ref_kw": 15.6,
            "source_bounds_c": (-5.0, 25.0), "sink_bounds_c": (25.0, 70.0),
            "data_status": "Herstelleranker; Kennfeld abgeleitet",
            "source_url": _VIESSMANN_IE,
        },
        "Vitocal 300-G 301.A21": {
            "source_type": "Sole/Wasser", "source_ref_c": 0.0, "sink_ref_c": 35.0,
            "heat_ref_kw": 21.2, "cop_ref": 4.7, "p_min_ref_kw": 6.4, "p_max_ref_kw": 21.2,
            "source_bounds_c": (-5.0, 25.0), "sink_bounds_c": (25.0, 60.0),
            "data_status": "Herstelleranker; Mindestleistung geschätzt",
            "source_url": _VIESSMANN,
        },
        "Vitocal 300-G 301.A29": {
            "source_type": "Sole/Wasser", "source_ref_c": 0.0, "sink_ref_c": 35.0,
            "heat_ref_kw": 28.8, "cop_ref": 4.8, "p_min_ref_kw": 8.6, "p_max_ref_kw": 28.8,
            "source_bounds_c": (-5.0, 25.0), "sink_bounds_c": (25.0, 60.0),
            "data_status": "Herstelleranker; Mindestleistung geschätzt",
            "source_url": _VIESSMANN,
        },
        "Vitocal 300-G 301.A45": {
            "source_type": "Sole/Wasser", "source_ref_c": 0.0, "sink_ref_c": 35.0,
            "heat_ref_kw": 42.8, "cop_ref": 4.6, "p_min_ref_kw": 12.8, "p_max_ref_kw": 42.8,
            "source_bounds_c": (-5.0, 25.0), "sink_bounds_c": (25.0, 60.0),
            "data_status": "Herstelleranker; Mindestleistung geschätzt",
            "source_url": _VIESSMANN,
        },
        "Vitocal 300-G Wasser/Wasser 28 kW": {
            "source_type": "Wasser/Wasser", "source_ref_c": 10.0, "sink_ref_c": 35.0,
            "heat_ref_kw": 28.1, "cop_ref": 4.7, "p_min_ref_kw": 8.4, "p_max_ref_kw": 28.1,
            "source_bounds_c": (5.0, 25.0), "sink_bounds_c": (25.0, 60.0),
            "data_status": "W/W-Leistungsbereich Hersteller; Leistungsgröße/COP interpoliert",
            "source_url": _VIESSMANN,
        },
        "Vitocal 300-G Wasser/Wasser 43 kW": {
            "source_type": "Wasser/Wasser", "source_ref_c": 10.0, "sink_ref_c": 35.0,
            "heat_ref_kw": 43.5, "cop_ref": 4.6, "p_min_ref_kw": 13.0, "p_max_ref_kw": 43.5,
            "source_bounds_c": (5.0, 25.0), "sink_bounds_c": (25.0, 60.0),
            "data_status": "W/W-Leistungsbereich Hersteller; Leistungsgröße/COP interpoliert",
            "source_url": _VIESSMANN,
        },
        "Vitocal 300-G Wasser/Wasser 59 kW": {
            "source_type": "Wasser/Wasser", "source_ref_c": 10.0, "sink_ref_c": 35.0,
            "heat_ref_kw": 58.9, "cop_ref": 4.5, "p_min_ref_kw": 17.7, "p_max_ref_kw": 58.9,
            "source_bounds_c": (5.0, 25.0), "sink_bounds_c": (25.0, 60.0),
            "data_status": "W/W-Leistungsbereich Hersteller; Leistungsgröße/COP interpoliert",
            "source_url": _VIESSMANN,
        },
        "Vitocal 350-G BW 352.A027": {
            "source_type": "Wasser/Wasser", "source_ref_c": 10.0, "sink_ref_c": 35.0,
            "heat_ref_kw": 27.2, "cop_ref": 4.2, "p_min_ref_kw": 8.2, "p_max_ref_kw": 27.2,
            "source_bounds_c": (5.0, 25.0), "sink_bounds_c": (25.0, 70.0),
            "data_status": "Datenblattanker W10/W35; Mindestleistung und Flächen interpoliert",
            "source_url": "https://www.viessmann.de/content/dam/public-brands/master/products/heat-pump/vitocal-350-g/DB-5811552_Vitocal_300-G_350-G_117-kW.pdf/_jcr_content/renditions/original./DB-5811552_Vitocal_300-G_350-G_117-kW.pdf",
        },
    },
    "2G": {
        "afilia C-90-B-r-6-L": {
            "source_type": "Wasser/Wasser", "source_ref_c": 10.0, "sink_ref_c": 90.0,
            "heat_ref_kw": 63.0, "cop_ref": 2.29, "p_min_ref_kw": 15.75, "p_max_ref_kw": 63.0,
            "source_bounds_c": (5.0, 45.0), "sink_bounds_c": (45.0, 95.0),
            "data_status": "Herstelleranker; Mindestleistung geschätzt",
            "source_url": _2G,
        },
        "afilia C-90hts-B-r-6-L": {
            "source_type": "Wasser/Wasser", "source_ref_c": 40.0, "sink_ref_c": 90.0,
            "heat_ref_kw": 174.0, "cop_ref": 3.67, "p_min_ref_kw": 43.5, "p_max_ref_kw": 174.0,
            "source_bounds_c": (25.0, 55.0), "sink_bounds_c": (45.0, 95.0),
            "data_status": "Herstelleranker; Mindestleistung geschätzt",
            "source_url": _2G,
        },
        "afilia C-50-S-r-06L": {
            "source_type": "Wasser/Wasser", "source_ref_c": 10.0, "sink_ref_c": 50.0,
            "heat_ref_kw": 525.0, "cop_ref": 4.24, "p_min_ref_kw": 131.25, "p_max_ref_kw": 525.0,
            "source_bounds_c": (5.0, 45.0), "sink_bounds_c": (35.0, 90.0),
            "data_status": "Herstelleranker; Mindestleistung geschätzt",
            "source_url": _2G,
        },
        "afilia C-70-S-r-06": {
            "source_type": "Wasser/Wasser", "source_ref_c": 35.0, "sink_ref_c": 70.0,
            "heat_ref_kw": 974.0, "cop_ref": 5.59, "p_min_ref_kw": 243.5, "p_max_ref_kw": 974.0,
            "source_bounds_c": (25.0, 50.0), "sink_bounds_c": (50.0, 90.0),
            "data_status": "Herstelleranker; Mindestleistung geschätzt",
            "source_url": _2G,
        },
        "afilia C-50-G-r-700": {
            "source_type": "Wasser/Wasser", "source_ref_c": 7.5, "sink_ref_c": 46.0,
            "heat_ref_kw": 796.0, "cop_ref": 4.26, "p_min_ref_kw": 199.0, "p_max_ref_kw": 796.0,
            "source_bounds_c": (0.0, 25.0), "sink_bounds_c": (30.0, 75.0),
            "data_status": "Herstelleranker 10/5 → 36/56 °C; min. Leistung und Kennfeld abgeleitet",
            "source_url": _2G,
        },
        "afilia C-50-G-r-1100": {
            "source_type": "Wasser/Wasser", "source_ref_c": 7.5, "sink_ref_c": 46.0,
            "heat_ref_kw": 1203.0, "cop_ref": 4.31, "p_min_ref_kw": 300.75, "p_max_ref_kw": 1203.0,
            "source_bounds_c": (0.0, 25.0), "sink_bounds_c": (30.0, 75.0),
            "data_status": "Herstelleranker 10/5 → 36/56 °C; min. Leistung und Kennfeld abgeleitet",
            "source_url": _2G,
        },
        "afilia C-50-G-r-1400": {
            "source_type": "Wasser/Wasser", "source_ref_c": 7.5, "sink_ref_c": 46.0,
            "heat_ref_kw": 1602.0, "cop_ref": 4.32, "p_min_ref_kw": 400.5, "p_max_ref_kw": 1602.0,
            "source_bounds_c": (0.0, 25.0), "sink_bounds_c": (30.0, 75.0),
            "data_status": "Herstelleranker 10/5 → 36/56 °C; min. Leistung und Kennfeld abgeleitet",
            "source_url": _2G,
        },
        "afilia C-50-G-r-1800": {
            "source_type": "Wasser/Wasser", "source_ref_c": 7.5, "sink_ref_c": 46.0,
            "heat_ref_kw": 1996.0, "cop_ref": 4.32, "p_min_ref_kw": 499.0, "p_max_ref_kw": 1996.0,
            "source_bounds_c": (0.0, 25.0), "sink_bounds_c": (30.0, 75.0),
            "data_status": "Herstelleranker 10/5 → 36/56 °C; min. Leistung und Kennfeld abgeleitet",
            "source_url": _2G,
        },
        "afilia C-95-G-r-350": {
            "source_type": "Wasser/Wasser", "source_ref_c": 48.0, "sink_ref_c": 95.0,
            "heat_ref_kw": 1215.0, "cop_ref": 5.16, "p_min_ref_kw": 303.75, "p_max_ref_kw": 1215.0,
            "source_bounds_c": (35.0, 60.0), "sink_bounds_c": (65.0, 100.0),
            "data_status": "Herstelleranker; Mindestleistung geschätzt",
            "source_url": _2G,
        },
    },
    "Carrier": {
        "AquaForce 61XWHLZE": {
            "source_type": "Wasser/Wasser", "source_ref_c": 10.0, "sink_ref_c": 50.0,
            "heat_ref_kw": 2500.0, "cop_ref": None, "eta_ii": 0.45,
            "p_min_ref_kw": 200.0, "p_max_ref_kw": 2500.0,
            "source_bounds_c": (0.0, 20.0), "sink_bounds_c": (35.0, 85.0),
            "data_status": "Leistungsband Hersteller; COP-/Teillastkennfeld geschätzt",
            "source_url": _CARRIER,
        },
        "AquaForce 61XWHZE": {
            "source_type": "Wasser/Wasser", "source_ref_c": 20.0, "sink_ref_c": 55.0,
            "heat_ref_kw": 2500.0, "cop_ref": None, "eta_ii": 0.45,
            "p_min_ref_kw": 200.0, "p_max_ref_kw": 2500.0,
            "source_bounds_c": (10.0, 35.0), "sink_bounds_c": (35.0, 85.0),
            "data_status": "Leistungsband Hersteller; COP-/Teillastkennfeld geschätzt",
            "source_url": _CARRIER,
        },
        "AquaForce 61XWHHZE": {
            "source_type": "Wasser/Wasser", "source_ref_c": 35.0, "sink_ref_c": 60.0,
            "heat_ref_kw": 2500.0, "cop_ref": None, "eta_ii": 0.45,
            "p_min_ref_kw": 200.0, "p_max_ref_kw": 2500.0,
            "source_bounds_c": (25.0, 55.0), "sink_bounds_c": (35.0, 85.0),
            "data_status": "Leistungsband Hersteller; COP-/Teillastkennfeld geschätzt",
            "source_url": _CARRIER,
        },
    },
}


def manufacturers():
    return tuple(WP_CATALOG)


def models_for(manufacturer):
    return tuple(WP_CATALOG.get(manufacturer, {}))


def get_model(manufacturer, model):
    return WP_CATALOG.get(manufacturer, {}).get(model)


def _carnot_cop(source_c, sink_c):
    source_k = float(source_c) + 273.15
    sink_k = float(sink_c) + 273.15
    lift = sink_k - source_k
    if lift <= 0:
        return math.inf
    return sink_k / lift


def performance_at(manufacturer, model, source_c, sink_c):
    """Return bounded, provenance-tagged COP, capacity and Carnot-index estimates."""
    spec = get_model(manufacturer, model)
    if not spec:
        return None
    source_c = float(source_c)
    sink_c = float(sink_c)
    if sink_c - source_c < 5.0:
        return None
    source_low, source_high = spec["source_bounds_c"]
    sink_low, sink_high = spec["sink_bounds_c"]
    if source_c < source_low - 5 or source_c > source_high + 5:
        return None
    if sink_c < sink_low - 5 or sink_c > sink_high + 5:
        return None

    bounded_source = min(source_high, max(source_low, source_c))
    bounded_sink = min(sink_high, max(sink_low, sink_c))
    carnot = _carnot_cop(source_c, sink_c)
    reference_carnot = _carnot_cop(spec["source_ref_c"], spec["sink_ref_c"])
    eta_ii = spec.get("eta_ii")
    if eta_ii is None:
        eta_ii = float(spec["cop_ref"]) / reference_carnot
    distance = abs(source_c - bounded_source) + abs(sink_c - bounded_sink)
    eta_ii *= max(0.7, 1.0 - 0.005 * distance)
    cop = min(0.7 * carnot, max(1.05, eta_ii * carnot))
    reference_cop = float(spec["cop_ref"]) if spec.get("cop_ref") else eta_ii * reference_carnot
    scale = cop / max(reference_cop, 1.05)
    p_max = min(float(spec["p_max_ref_kw"]), float(spec["p_max_ref_kw"]) * scale)
    p_min = min(p_max, float(spec["p_min_ref_kw"]) * scale)
    return {
        "cop": cop,
        "carnot_cop": carnot,
        "performance_index": cop / carnot if math.isfinite(carnot) else 0.0,
        "p_min_kw": p_min,
        "p_max_kw": p_max,
        "estimated": True,
        "extrapolated": distance > 0,
        "data_status": spec["data_status"],
    }


def performance_surface(manufacturer, model, source_points=9, sink_points=9):
    spec = get_model(manufacturer, model)
    if not spec:
        return None
    source_low, source_high = spec["source_bounds_c"]
    sink_low, sink_high = spec["sink_bounds_c"]
    sources = [source_low + i * (source_high - source_low) / (source_points - 1) for i in range(source_points)]
    sinks = [sink_low + i * (sink_high - sink_low) / (sink_points - 1) for i in range(sink_points)]
    values = [[performance_at(manufacturer, model, source, sink) for source in sources] for sink in sinks]
    return {
        "source_c": sources,
        "sink_c": sinks,
        "cop": [[point["cop"] if point else math.nan for point in row] for row in values],
        "performance_index": [[point["performance_index"] if point else math.nan for point in row] for row in values],
        "p_min_kw": [[point["p_min_kw"] if point else math.nan for point in row] for row in values],
        "p_max_kw": [[point["p_max_kw"] if point else math.nan for point in row] for row in values],
        "data_status": spec["data_status"],
        "source_url": spec["source_url"],
    }