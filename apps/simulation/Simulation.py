# -*- coding: utf-8 -*-
"""Eigenständige Python-Wärmesimulation v7 mit hydraulischen Rohrdruckverlusten mit Wärme-/Stromnetz und Schichtspeicher.

Integration:
    from apps.simulation.Simulation import create_simulation
    tab_simulation = ttk.Frame(notebook)
    notebook.add(tab_simulation, text="Simulation")
    create_simulation(tab_simulation)

Abhängigkeiten: pandas, numpy, matplotlib, openpyxl
"""
from __future__ import annotations
import io, math, re, os, sys, json, zipfile, xml.etree.ElementTree as ET, threading, traceback
from pathlib import Path
from dataclasses import dataclass
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from tkintermapview import TkinterMapView
import numpy as np
import pandas as pd
import requests
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from apps.simulation.wp_catalog import get_model, manufacturers, models_for, performance_at, performance_surface

COPERNIKUS_COLORS = {
    "bg": "#090f1a", "panel": "#111a26", "panel_alt": "#162231",
    "field": "#0d1521", "line": "#2b3c4d", "text": "#e8eff4",
    "muted": "#91a1ad", "amber": "#d99a55", "copper": "#b86f38",
    "cyan": "#69a9c5", "green": "#74a18a", "red": "#cc786e",
}

import matplotlib as mpl
mpl.rcParams.update({
    "figure.facecolor": COPERNIKUS_COLORS["bg"], "axes.facecolor": COPERNIKUS_COLORS["panel"],
    "axes.edgecolor": COPERNIKUS_COLORS["line"], "axes.labelcolor": COPERNIKUS_COLORS["text"],
    "xtick.color": COPERNIKUS_COLORS["muted"], "ytick.color": COPERNIKUS_COLORS["muted"],
    "text.color": COPERNIKUS_COLORS["text"], "grid.color": COPERNIKUS_COLORS["line"],
    "grid.alpha": 0.42, "legend.facecolor": COPERNIKUS_COLORS["panel"],
    "legend.edgecolor": COPERNIKUS_COLORS["line"], "font.family": "Segoe UI",
    "axes.titleweight": "bold",
})

APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
INPUT_DIR = APP_DIR / "input"
OUTPUT_DIR = APP_DIR / "output"

def geobasis_tile_url(zoom, x, y):
    return ("https://sgx.geodatenzentrum.de/wmts_basemapde/tile/1.0.0/"
            "de_basemapde_web_raster_farbe/default/GLOBAL_WEBMERCATOR/"
            f"{int(zoom):02d}/{int(y)}/{int(x)}.png")


def _s(v):
    if v is None or (isinstance(v,float) and math.isnan(v)): return ""
    return str(v).replace("\xa0"," ").strip()
def _n(v): return re.sub(r"[^a-z0-9]","",_s(v).lower())
def _f(v,default=0.0):
    try: return default if _s(v)=="" or _s(v)=="-" else float(v)
    except (ValueError,TypeError): return default
def _yes(v,default=True):
    if _s(v)=="": return default
    if isinstance(v,str): return v.strip().lower() in {"1","true","ja","j","yes","x","aktiv"}
    try: return bool(float(v))
    except Exception: return bool(v)
def _col(df,*names):
    cols={_n(c):c for c in df.columns}
    for name in names:
        k=_n(name)
        if k in cols:return cols[k]
    for name in names:
        k=_n(name)
        for ck,orig in cols.items():
            if k and (k in ck or ck in k): return orig
    return None
def _base(name,ids):
    name=_s(name)
    if name in ids:return name
    stripped=re.sub(r"_\d+$","",name)
    if stripped in ids:return stripped
    matches=[i for i in ids if name.startswith(i+"_")]
    return max(matches,key=len) if matches else name
def _medium(port):
    p=_s(port).upper()
    if "EL" in p or "STROM" in p: return "EL"
    if "VL" in p:return "VL"
    if "RL" in p:return "RL"
    return None

@dataclass
class Component:
    id:str; typ:str; aktiv:bool=True; prio:int=99
    node_in_1:str=""; node_out_1:str=""; node_in_2:str=""; node_out_2:str=""
    p_max_out:float=0.; m_dot_nom:float=0.; t_max_out:float=60.; t_min_in:float=0.
    cop_a:float|None=None; cop_b:float|None=None; t_lift_max:float|None=None
    volume:float=0.; t_init:float=45.; k_loss:float=0.
    storage_layers:int=10
    dp_nom_kpa:float=50.; eta_pump:float=0.50
    lastgang:str=""
    capacity_kwh:float=20.0
    soc_init_pct:float=50.0
    eta_charge:float=0.95
    eta_discharge:float=0.95
    tilt_deg:float=35.0
    azimuth_deg:float=180.0  # 180 = south; 90=east, 270=west
    # Zeitfenster: ISO-Datum/Uhrzeit, z. B. 2025-10-01 00:00; leer = unbegrenzt
    runtime_start:str=""
    runtime_end:str=""
    maintenance_start:str=""
    maintenance_end:str=""
    source_temp_min:float|None=None
    source_temp_max:float|None=None
    manufacturer:str=""
    model:str=""
    source_type:str=""
    p_min_kw:float=0.
    ground_lambda_w_mk:float=2.0
    ground_depth_m:float=100.0
    ground_borehole_count:int=1
    ground_borehole_spacing_m:float=8.0
    ground_arrangement:str="Raster"
    ground_extraction_w_m:float=50.0
    ground_regen_max_kw:float=100.0
    ground_initial_temp_c:float=10.0
    ground_min_temp_c:float=0.0
    ground_max_temp_c:float=18.0
    ground_probe_type:str="Doppel-U-Sonde"
    ground_probe_diameter_mm:float=32.0
    ground_probe_roughness_mm:float=0.01
    ground_glykol_pct:float=25.0
    ground_mass_flow_per_probe_kg_s:float=0.30
    ground_pressure_loss_per_probe_kpa:float=30.0
    ground_regeneration_enabled:bool=True
    temperature_curve_mode:str="fixed"
    monthly_supply_temperatures:str=""
    outdoor_reference_c:float=10.0
    outdoor_supply_slope_c_per_k:float=1.5
    outdoor_min_supply_c:float=75.0
    outdoor_max_supply_c:float=90.0
    @property
    def kind(self):
        t=_n(self.typ); i=_n(self.id)
        if t in {"wp","waermepumpe","heatpump"} or i.startswith("wp"):return "WP"
        if "waermetauscher" in t or "heatexchanger" in t or "tauscher" in t or i.startswith(("tauscher","wt")):return "Waermetauscher"
        if "speicher" in t or "storage" in t or "speicher" in i:return "Speicher"
        if "stromnetz" in t or t == "netz" or i.startswith(("netz", "stromnetz")): return "Netz"
        if "stromverbraucher" in t or "elektrischerverbraucher" in t or i.startswith(("stromverbraucher","elverbraucher")): return "Stromverbraucher"
        if "verbraucher" in t or "consumer" in t or "verbraucher" in i:return "Verbraucher"
        if "batterie" in t or "batteriespeicher" in t or i.startswith(("batterie","akku")): return "Batterie"
        if t in {"pv","pvanlage","photovoltaik","photovoltaikanlage"} or i.startswith(("pv","photovoltaik")): return "PV"
        if t in {"gas","gaskessel"} or i.startswith("gas"):return "Gas"
        if "pth" in t or "pvt" in t or "heizstab" in i:return "PtH"
        if "quelle" in t or i.startswith("quelle"):return "Quelle"
        if "pumpe" in t or "pump" in t or i.startswith(("pumpe", "pump")):return "Pumpe"
        if "knoten" in t:return "Knoten"
        return self.typ

@dataclass
class Connection:
    id:str; from_component:str; from_port:str; to_component:str; to_port:str; active:bool=True
    # Rohrparameter je Verbindung; Startwerte sind ausdrücklich editierbare Annahmen.
    length_m:float=10.0
    diameter_mm:float=32.0
    roughness_mm:float=0.01

def _parse_datetime(value):
    value=_s(value)
    if not value:return None
    try:
        ts=pd.Timestamp(value)
        if ts.tz is not None: ts=ts.tz_localize(None)
        return ts
    except Exception:return None

def _month_day(value):
    """Akzeptiert MM-DD oder ältere ISO-Datumswerte und gibt (Monat, Tag) zurück."""
    value=_s(value)
    if not value:return None
    try:
        if re.fullmatch(r"\d{1,2}-\d{1,2}",value):
            m,d=map(int,value.split("-"))
            pd.Timestamp(year=2000,month=m,day=d)
            return m,d
        dt=_parse_datetime(value)
        return (int(dt.month),int(dt.day)) if dt is not None else None
    except Exception:return None

def _in_time_window(ts, start, end):
    """Inklusives jährlich wiederkehrendes Monats-/Tagesfenster; leere Grenzen = offen."""
    a=_month_day(start); b=_month_day(end)
    cur=(int(ts.month),int(ts.day))
    if a is None and b is None:return True
    if a is None:return cur <= b
    if b is None:return cur >= a
    if a <= b:return a <= cur <= b
    return cur >= a or cur <= b

def _in_component_window(ts, component):
    """Einsatzfenster abzüglich eines optionalen Wartungsfensters."""
    if not _in_time_window(ts, component.runtime_start, component.runtime_end):return False
    if component.maintenance_start or component.maintenance_end:
        if _in_time_window(ts, component.maintenance_start, component.maintenance_end):return False
    return True

def water_properties(temp_c):
    """Näherungswerte für flüssiges Wasser bei Umgebungsdruck: rho [kg/m³], mu [Pa s]."""
    t=max(0.0,min(100.0,float(temp_c) if np.isfinite(temp_c) else 20.0))
    # Dichtekorrelation mit guter Genauigkeit im üblichen Heizungsbereich.
    rho=1000.0*(1.0-((t+288.9414)/(508929.2*(t+68.12963)))*(t-3.9863)**2)
    tk=t+273.15
    mu=2.414e-5*10.0**(247.8/(tk-140.0))
    return rho,mu

def pipe_pressure_loss(m_dot_kg_s, temp_c, diameter_mm, roughness_mm, length_m):
    """Darcy-Weisbach-Druckverlust eines geraden Wasserrohres, ohne Einzelverluste.

    Rückgabe: (dp_Pa, velocity_m_s, Reynolds). Rauheit und Durchmesser werden in mm,
    Rohrlänge in m übergeben. Für Re < 2300 gilt f=64/Re, sonst Swamee-Jain.
    """
    md=max(0.0,float(m_dot_kg_s)); d=float(diameter_mm)/1000.0
    eps=max(0.0,float(roughness_mm))/1000.0; length=max(0.0,float(length_m))
    if d<=0 or length<=0 or md<=0:return 0.0,0.0,0.0
    rho,mu=water_properties(temp_c)
    area=math.pi*d*d/4.0; velocity=md/(rho*area); re=rho*velocity*d/max(mu,1e-12)
    if re<1e-9:f=0.0
    elif re<2300.0:f=64.0/re
    else:f=0.25/(math.log10(eps/(3.7*d)+5.74/(re**0.9))**2)
    dp=f*(length/d)*(rho*velocity*velocity/2.0)
    return dp,velocity,re

def wp_heat_limit_for_mixed_supply(remaining_heat_kw, delivered_heat_kw, supply_points, wp_outlet_c, gas_outlet_c, return_c, target_c):
    """Maximum WP heat that can be mixed with a hot boiler stream at the target temperature.

    Flow is inferred from each stream's heat and temperature rise above return water;
    this is a steady hourly mixing approximation, not a pipe-network transient model.
    """
    remaining=max(0.0,float(remaining_heat_kw))
    if remaining<=0 or wp_outlet_c>=target_c or gas_outlet_c<=target_c:return remaining
    target_delta=max(0.5,float(target_c)-float(return_c))
    wp_delta=max(0.5,float(wp_outlet_c)-float(return_c))
    gas_delta=max(0.5,float(gas_outlet_c)-float(return_c))
    prior_flow_term=sum(max(0.0,float(heat))/max(0.5,float(temp)-float(return_c)) for heat,temp in supply_points)
    required_flow_term=max(0.0,float(delivered_heat_kw)+remaining)/target_delta
    denominator=1.0/wp_delta-1.0/gas_delta
    if denominator<=0:return remaining
    wp_limit=(required_flow_term-prior_flow_term-remaining/gas_delta)/denominator
    return max(0.0,min(remaining,wp_limit))

class SimulationEngine:
    def __init__(self):
        # Das Projekt startet vollständig in Python. Es wird keine Arbeitsmappe benötigt.
        self.path=None; self.inputs=pd.DataFrame(); self.components=[]; self.connections=[]
        self.cop_df=pd.DataFrame(columns=["T_Quelle","T_VL","COP"]); self.results=pd.DataFrame(); self.port_results=pd.DataFrame(); self.connection_results=pd.DataFrame()
        self.positions={}; self.warnings=[]; self.solar_scale_kw=1000.0
        self.site_latitude=51.05;self.site_longitude=13.74
        self.rule_strategy={"enabled":True,"air_cutoff_c":5.0,"winter_start_month":11,"winter_end_month":3,"winter_gas_priority":1,"geo_bonus":-1,"air_penalty":1,"winter_gas_bonus":-1}
        self._cop_lookup={}; self._cop_x=[]; self._cop_y=[]
        self.new_project()
    def new_project(self):
        self.path=None
        self.inputs=pd.DataFrame(columns=["Stunde","Bedarf","T_aussen","Solarstrahlung","T_Quelle_Geothermie","T_Ziel_Netz","T_Rueck_Netz"])
        self.components=[]; self.connections=[]
        self.cop_df=pd.DataFrame(columns=["T_Quelle","T_VL","COP"])
        self.results=pd.DataFrame(); self.port_results=pd.DataFrame(); self.connection_results=pd.DataFrame(); self.positions={}; self.warnings=[]
        self.solar_scale_kw=1000.0; self.rule_strategy={"enabled":True,"air_cutoff_c":5.0,"winter_start_month":11,"winter_end_month":3,"winter_gas_priority":1,"geo_bonus":-1,"air_penalty":1,"winter_gas_bonus":-1}; self._prepare_cop()
        self.site_latitude=51.05;self.site_longitude=13.74
    def import_timeseries(self, path, sheet_name=None):
        """Importiert ausschließlich Zeitreihen aus CSV/XLSX; keine Anlagenkonfiguration."""
        suffix=Path(path).suffix.lower()
        if suffix=='.csv':
            try: df=pd.read_csv(path, sep=None, engine='python', decimal=',')
            except Exception: df=pd.read_csv(path, sep=';', decimal=',')
        elif suffix in {'.xlsx','.xlsm','.xls'}:
            x=pd.ExcelFile(path)
            if sheet_name is None:
                sheet_name=x.sheet_names[0]
            if sheet_name not in x.sheet_names: raise ValueError(f"Tabellenblatt '{sheet_name}' nicht gefunden.")
            df=pd.read_excel(path, sheet_name=sheet_name)
        else: raise ValueError("Bitte eine CSV- oder Excel-Datei mit Zeitreihen auswählen.")
        df=df.dropna(how='all').reset_index(drop=True)
        if df.empty: raise ValueError("Die ausgewählte Zeitreihe ist leer.")
        # Häufige Bezeichnungen werden auf die internen Spaltennamen abgebildet.
        aliases={
          'Stunde':['stunde','hour','stundenindex','t','zeit'],
          'Bedarf':['bedarf','wärmebedarf','waermebedarf','qbedarf','last','lastgang','heat demand','demand','leistung'],
          'T_aussen':['taussen','außentemperatur','aussentemperatur','t außen','t außen [°c]','outdoor temperature'],
          'Solarstrahlung':['solar','solarstrahlung','globalstrahlung','einstrahlung','irradiance'],
          'PV_Erzeugung':['pv_erzeugung','pv erzeugung','pv_leistung','photovoltaikleistung'],
          'Solarthermie_Erzeugung':['solarthermie_erzeugung','solarthermie leistung','st_erzeugung','solar heat'],
          'T_Quelle_Geothermie':['tquellegeothermie','t geothermie','geothermie','quellentemperatur','tquelle','source temperature'],
          'T_Quelle_Wasser':['tquellewasser','grundwassertemperatur','t grundwasser','source water temperature'],
          'T_Ziel_Netz':['tzielnetz','t vl soll','vorlaufsoll','netzvorlauf','t vorlauf soll'],
          'T_Rueck_Netz':['truecknetz','t rl soll','rücklauf soll','ruecklauf soll','netzrücklauf','netzruecklauf']}
        def norm(x): return re.sub(r'[^a-z0-9]','',str(x).lower().replace('ä','ae').replace('ö','oe').replace('ü','ue').replace('ß','ss'))
        rename={}
        for col in df.columns:
            key=norm(col)
            # Individuelle Lastgänge wie Bedarf_Verbraucher1 als eigene Spalten erhalten.
            if 'verbraucher' in key and ('bedarf' in key or 'lastgang' in key):
                continue
            for target, names in sorted(aliases.items(),key=lambda item:max((len(norm(value)) for value in item[1]),default=0),reverse=True):
                normalized_names={norm(v) for v in names}
                if key in normalized_names or any(key.startswith(v) for v in normalized_names if len(v)>2):
                    rename[col]=target; break
        df=df.rename(columns=rename)
        # Zeitreihen werden über die Zeilenposition synchronisiert und in das Projekt übernommen.
        if self.inputs.empty or not len(self.inputs):
            self.inputs=pd.DataFrame(index=range(len(df)))
        n=max(len(self.inputs),len(df))
        self.inputs=self.inputs.reindex(range(n))
        df=df.reindex(range(n))
        for col in df.columns:
            if col in self.inputs.columns:
                self.inputs[col]=df[col].combine_first(self.inputs[col])
            else:
                self.inputs[col]=df[col]
        if 'Stunde' not in self.inputs.columns: self.inputs.insert(0,'Stunde',np.arange(1,len(self.inputs)+1))
        self.inputs=self.inputs.reset_index(drop=True)
        self.results=pd.DataFrame(); self.port_results=pd.DataFrame(); self.warnings=self.validate()
        return list(df.columns)
    def import_cop_curve(self, path, sheet_name=None):
        """Importiert nur ein COP-Kennfeld, niemals die Anlagenkonfiguration."""
        suffix=Path(path).suffix.lower()
        if suffix=='.csv': df=pd.read_csv(path, sep=None, engine='python', decimal=',')
        elif suffix in {'.xlsx','.xlsm','.xls'}:
            x=pd.ExcelFile(path); sheet_name=sheet_name or x.sheet_names[0]; df=pd.read_excel(path,sheet_name=sheet_name)
        else: raise ValueError('Bitte CSV- oder Excel-Kennfeld wählen.')
        rename={}
        for col in df.columns:
            k=re.sub(r'[^a-z0-9]','',str(col).lower().replace('ä','ae').replace('ü','ue').replace('ö','oe'))
            if k in {'tquelle','quellentemperatur','tsource','tquellec'}: rename[col]='T_Quelle'
            elif k in {'tvl','tvlsoll','senkentemperatur','tsink','tvlc'}: rename[col]='T_VL'
            elif k in {'cop','leistungszahl'}: rename[col]='COP'
        df=df.rename(columns=rename)
        if not {'T_Quelle','T_VL','COP'}.issubset(df.columns): raise ValueError('COP-Kennfeld braucht die Spalten T_Quelle, T_VL und COP.')
        self.cop_df=df[['T_Quelle','T_VL','COP']].apply(pd.to_numeric,errors='coerce').dropna()
        if self.cop_df.empty: raise ValueError('Keine gültigen COP-Stützpunkte gefunden.')
        self._prepare_cop(); self.results=pd.DataFrame()
    def save_project(self, path, positions=None):
        data={'format':'waermesimulation-python','version':1,'solar_scale_kw':self.solar_scale_kw,
              'site_latitude':self.site_latitude,'site_longitude':self.site_longitude,
              'components':[vars(c) for c in self.components],
              'rule_strategy':self.rule_strategy,
              'connections':[vars(c) for c in self.connections],
              'cop':self.cop_df.to_dict(orient='records'),
              'inputs':self.inputs.where(pd.notna(self.inputs),None).to_dict(orient='records'),
              'positions':positions or {k:list(v) for k,v in self.positions.items()}}
        with open(path,'w',encoding='utf-8') as f: json.dump(data,f,ensure_ascii=False,indent=2,default=str)
        self.path=path
    def load_project(self, path):
        with open(path,'r',encoding='utf-8') as f: data=json.load(f)
        if data.get('format')!='waermesimulation-python': raise ValueError('Keine gültige Python-Wärmesimulationsdatei.')
        component_rows=[]
        for raw in data.get('components',[]):
            row=dict(raw)
            # Older projects had separate but redundant season and runtime intervals.
            # Keep the runtime interval as the single canonical interval.
            if not row.get("runtime_start") and row.get("season_start"):
                row["runtime_start"] = row.get("season_start", "")
            if not row.get("runtime_end") and row.get("season_end"):
                row["runtime_end"] = row.get("season_end", "")
            row.pop("season_start", None); row.pop("season_end", None)
            component_rows.append(row)
        self.components=[Component(**x) for x in component_rows]
        self.connections=[Connection(**x) for x in data.get('connections',[])]
        self.cop_df=pd.DataFrame(data.get('cop',[]),columns=['T_Quelle','T_VL','COP'])
        self.inputs=pd.DataFrame(data.get('inputs',[]))
        self.solar_scale_kw=float(data.get('solar_scale_kw',1000.0));self.site_latitude=float(data.get('site_latitude',51.05));self.site_longitude=float(data.get('site_longitude',13.74));self._prepare_cop()
        self.results=pd.DataFrame(); self.port_results=pd.DataFrame(); self.connection_results=pd.DataFrame(); self.path=path
        self.positions=data.get('positions',{}); self.warnings=self.validate()
    def _components(self,df):
        out=[]
        for _,r in df.iterrows():
            cid=_s(r.get("ID"))
            if not cid or cid.lower()=="nan":continue
            try:prio=int(float(r.get("Prio",99))) if _s(r.get("Prio")) not in {"","-"} else 99
            except Exception:prio=99
            def opt(k):return None if _s(r.get(k)) in {"","-"} else _f(r.get(k))
            out.append(Component(cid,_s(r.get("Typ","Unbekannt")),_yes(r.get("Aktiv",1)),prio,
                _s(r.get("Node_in_1")),_s(r.get("Node_out_1")),_s(r.get("Node_in_2")),_s(r.get("Node_out_2")),
                _f(r.get("P_max_out")),_f(r.get("m_dot_nom")),_f(r.get("T_max_out"),60),_f(r.get("T_min_in")),
                opt("COP_a"),opt("COP_b"),opt("t_lift_max"),_f(r.get("V")),_f(r.get("T_init"),45),_f(r.get("k_loss"))))
        return out
    def _connections(self,df):
        out=[]
        for i,r in df.iterrows():
            a=_s(r.get("Node_from",r.get("Von_Komponente"))); b=_s(r.get("Node_to",r.get("Nach_Komponente")))
            p1=_s(r.get("Port_from",r.get("Von_Port")));p2=_s(r.get("Port_to",r.get("Nach_Port")))
            if not (a and b and p1 and p2):continue
            flag=r.get("Aktiv",None)
            if _s(flag)=="":flag=r.get("Komponente",1) # in the supplied file VBA used column F as active flag
            out.append(Connection(_s(r.get("ID",f"V{i+1}")),a,p1,b,p2,_yes(flag)))
        return out
    def _schema_positions(self,path):
        found={}
        ns={"xdr":"http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing","a":"http://schemas.openxmlformats.org/drawingml/2006/main"}
        try:
            with zipfile.ZipFile(path) as z:
                for fn in [n for n in z.namelist() if n.startswith("xl/drawings/drawing") and n.endswith(".xml")]:
                    root=ET.fromstring(z.read(fn))
                    for an in root.findall(".//xdr:twoCellAnchor",ns):
                        sp=an.find("xdr:sp",ns)
                        if sp is None:continue
                        nv=sp.find("xdr:nvSpPr/xdr:cNvPr",ns)
                        if nv is None:continue
                        name=nv.attrib.get("name","");label="".join((e.text or "") for e in sp.findall(".//a:t",ns)).strip()
                        if not label or name.lower().startswith("button") or name.startswith("conn_"):continue
                        fr=an.find("xdr:from",ns);to=an.find("xdr:to",ns)
                        def num(parent,key):
                            e=parent.find("xdr:"+key,ns);return float(e.text) if e is not None and e.text else 0.
                        found[name]=(num(fr,"col"),num(fr,"row"),label)
                    if found:break
        except Exception:pass
        return found
    def _reachable(self):
        """Return components belonging to an active thermal OR electrical network.

        Thermal consumers seed the heating circuit. A Netz component seeds the
        electrical bus, so PV, batteries, pumps and electrical loads are not
        accidentally dropped merely because they are not connected to a heat sink.
        """
        ids=[c.id for c in self.components]
        graph={c.id:set() for c in self.components}
        for x in self.connections:
            if not x.active:
                continue
            a=_base(x.from_component,ids); b=_base(x.to_component,ids)
            if a in graph and b in graph:
                graph[a].add(b); graph[b].add(a)
        if not any(x.active for x in self.connections):
            return set(ids)
        seeds=[c.id for c in self.components if c.aktiv and c.kind in {"Verbraucher","Stromverbraucher","Netz"}]
        seen=set(); stack=list(seeds)
        while stack:
            node=stack.pop()
            if node in seen or node not in graph:
                continue
            seen.add(node)
            stack.extend(graph[node]-seen)
        return seen
    def validate(self):
        warnings=[]; ids=[c.id for c in self.components]
        if len(self.inputs)!=8760:warnings.append(f"Eingabe enthält {len(self.inputs)} Stundenzeilen statt 8.760.")
        if _col(self.inputs,"Bedarf","Wärmebedarf","Lastgang") is None:
            warnings.append("Eingabespalte 'Bedarf' fehlt. Bitte eine CSV mit der Bedarfsspalte importieren.")
        # Temperaturspalten sind optional und werden bis zum Import mit Standardwerten belegt.
        reachable=self._reachable()
        for c in self.components:
            if c.aktiv and c.kind in {"WP","Gas","PtH","Verbraucher","Speicher","Waermetauscher","PV","Batterie","Stromverbraucher","Netz","Pumpe"} and c.id not in reachable:
                warnings.append(f"Aktive Komponente '{c.id}' ({c.kind}) ist nicht mit einem passenden Netz/Verbraucher verbunden und wird nicht eingesetzt.")
        if not any(c.aktiv and c.kind=="WP" for c in self.components):warnings.append("Keine aktive Wärmepumpe.")
        active_consumers=[c for c in self.components if c.aktiv and c.kind=="Verbraucher"]
        if len(active_consumers)>1 and not any(c.lastgang for c in active_consumers):
            warnings.append("Mehrere Verbraucher: Lastgänge müssen im Komponentendialog individuell zugewiesen werden.")
        for c in active_consumers:
            if c.lastgang and c.lastgang not in self.inputs.columns:
                warnings.append(f"Lastgang '{c.lastgang}' von {c.id} ist nicht in den importierten Zeitreihen vorhanden.")
        return warnings

    def simulation_issues(self):
        issues=[]
        if self.inputs.empty:
            issues.append("Zeitreihen fehlen: Über das Logo-Menü einen Lastgang importieren.")
        active=[component for component in self.components if component.aktiv]
        if not active:
            issues.append("Es sind keine aktiven Komponenten vorhanden.")
        consumers=[component for component in active if component.kind=="Verbraucher"]
        if not consumers:
            issues.append("Verbraucher fehlt: Im Modell einen aktiven Verbraucher hinzufügen.")
        if not any(component.kind=="Quelle" for component in active):
            issues.append("Wärmequelle fehlt: Im Modell eine aktive Quelle hinzufügen.")
        if not any(connection.active for connection in self.connections):
            issues.append("Verbindungen fehlen: Aktive Komponenten im Modell verbinden.")
        general_demand=_col(self.inputs,"Bedarf","Wärmebedarf","Lastgang") if not self.inputs.empty else None
        assigned=any(component.lastgang and component.lastgang in self.inputs.columns for component in consumers)
        for consumer in consumers:
            if consumer.p_max_out<=0:
                issues.append(f"Verbraucher '{consumer.id}': Max. Wärmeleistung muss größer als 0 kW sein.")
            if consumer.lastgang and consumer.lastgang not in self.inputs.columns:
                issues.append(f"Verbraucher '{consumer.id}': Die Lastgang-Spalte '{consumer.lastgang}' fehlt in den Zeitreihen.")
            elif not consumer.lastgang and (assigned or len(consumers)>1 or general_demand is None):
                issues.append(f"Verbraucher '{consumer.id}': Im Komponentendialog eine vorhandene Lastgang-Spalte auswählen.")
        for wp in (component for component in active if component.kind=="WP"):
            if not wp.manufacturer:
                issues.append(f"Wärmepumpe '{wp.id}': Hersteller im Komponentendialog auswählen.")
            if not wp.model:
                issues.append(f"Wärmepumpe '{wp.id}': Fabrikat/Modell im Komponentendialog auswählen.")
            if wp.manufacturer and wp.model and not get_model(wp.manufacturer,wp.model):
                issues.append(f"Wärmepumpe '{wp.id}': Für '{wp.manufacturer} / {wp.model}' ist kein Modell hinterlegt; bitte neu auswählen.")
            if not wp.source_type:
                issues.append(f"Wärmepumpe '{wp.id}': Quellkreis auswählen.")
            if wp.p_max_out<=0:
                issues.append(f"Wärmepumpe '{wp.id}': Max. Wärmeleistung muss größer als 0 kW sein.")
            if wp.t_max_out<=0:
                issues.append(f"Wärmepumpe '{wp.id}': Max. Vorlauftemperatur muss größer als 0 °C sein.")
            if wp.p_min_kw<0 or (wp.p_max_out>0 and wp.p_min_kw>wp.p_max_out):
                issues.append(f"Wärmepumpe '{wp.id}': Min. Heizleistung muss zwischen 0 und der maximalen Wärmeleistung liegen.")
        target_column=_col(self.inputs,"T_Ziel_Netz","Netzvorlauf Soll","Vorlauf Soll","Vorlauf Soll [°C]") if not self.inputs.empty else None
        if target_column:
            target_values=pd.to_numeric(self.inputs[target_column],errors="coerce").dropna()
            if not target_values.empty:
                target_max=float(target_values.max())
                for wp in (component for component in active if component.kind=="WP"):
                    if wp.t_max_out>target_max+0.1:
                        issues.append(f"Wärmepumpe '{wp.id}': Max. Vorlauf {wp.t_max_out:.1f} °C liegt über dem Jahresmaximum {target_max:.1f} °C im Lastgang. Diese Einstellung ist unphysisch.")
                for gas in (component for component in active if component.kind=="Gas"):
                    if gas.t_max_out>target_max+0.1:
                        pass
        source_columns=[_col(self.inputs,"T_Quelle_Geothermie","Geothermiequelle"),_col(self.inputs,"T_Quelle_Wasser","Wasserquelle")]
        source_columns=[column for column in source_columns if column]
        for source in (component for component in active if component.kind=="Quelle"):
            if "geothermie" in _n(source.id+" "+source.typ) or "sole" in _n(source.id+" "+source.typ):
                params=self.geothermal_storage_parameters(source)
                if params["calculated_probe_loss_kpa"]>source.ground_pressure_loss_per_probe_kpa:
                    issues.append(f"Geothermie '{source.id}': Druckverlust {params['calculated_probe_loss_kpa']:.1f} kPa je Sonde überschreitet den eingestellten Grenzwert {source.ground_pressure_loss_per_probe_kpa:.1f} kPa. Massenstrom oder Durchmesser anpassen.")
                if params["max_extraction_kw"]<=0:
                    issues.append(f"Geothermie '{source.id}': Entzugsgrenze ist 0 kW. Bohrungen, Tiefe, Durchmesser oder Massenstrom prüfen.")
                if not getattr(source,"ground_regeneration_enabled",True):
                    issues.append(f"Geothermie '{source.id}': Luftregeneration ist deaktiviert; das Feld wird saisonal nur über passive Nachströmung erwärmt.")
            elif "luft" in _n(source.id+" "+source.typ):
                outdoor=_col(self.inputs,"T_aussen","Außentemperatur")
                if outdoor:
                    temperatures=pd.to_numeric(self.inputs[outdoor],errors="coerce").dropna()
                    if not temperatures.empty and float(temperatures.max())>source.t_max_out:
                        issues.append(f"Luftquelle '{source.id}': Jahresmaximum {float(temperatures.max()):.1f} °C liegt über der eingestellten Quellgrenze {source.t_max_out:.1f} °C.")
        return list(dict.fromkeys(issues))

    def _arr(self,*names,default=0.):
        c=_col(self.inputs,*names)
        return pd.to_numeric(self.inputs[c],errors="coerce").fillna(default).to_numpy(float) if c else np.full(len(self.inputs),default)

    def recommend_heat_pumps(self, wp_id):
        if self.inputs.empty:
            raise ValueError("Für Empfehlungen zuerst einen Wärmebedarf-Zeitverlauf importieren.")
        consumers=[component for component in self.components if component.aktiv and component.kind=="Verbraucher"]
        assigned=[component.lastgang for component in consumers if component.lastgang in self.inputs.columns]
        if assigned:
            if len(assigned)!=len(consumers):
                raise ValueError("Bitte jedem aktiven Verbraucher einen vorhandenen Lastgang zuweisen.")
            demand=sum((pd.to_numeric(self.inputs[column],errors="coerce").fillna(0).clip(lower=0).to_numpy() for column in assigned),np.zeros(len(self.inputs)))
        elif len(consumers)==1 and _col(self.inputs,"Bedarf","Wärmebedarf"):
            demand=self._arr("Bedarf","Wärmebedarf")
        else:
            raise ValueError("Bitte einem Verbraucher einen Wärmebedarf-Lastgang zuweisen.")
        peak=max(0.0,float(np.max(demand)))
        if peak<=0:
            raise ValueError("Der Wärmebedarf-Lastgang enthält keine positive Leistung.")
        target=float(np.max(self._arr("T_Ziel_Netz",default=55)))
        timestamp_column=_col(self.inputs,"Datum","Zeit","Timestamp","DateTime")
        start=_parse_datetime(self.inputs.iloc[0].get(timestamp_column,"")) if timestamp_column else None
        start=start or pd.Timestamp("2025-01-01 00:00")
        outdoor=self._arr("T_aussen","Außentemperatur",default=10)
        for index in np.flatnonzero(demand>0):
            timestamp=_parse_datetime(self.inputs.iloc[index].get(timestamp_column,"")) if timestamp_column else None
            timestamp=timestamp or start+pd.Timedelta(hours=int(index))
            for consumer in consumers:
                if _in_component_window(timestamp,consumer):
                    target=max(target,self.consumer_supply_temperature(consumer,timestamp,float(outdoor[index])))
        ids=[component.id for component in self.components]
        byid={component.id:component for component in self.components}
        graph={component.id:set() for component in self.components}
        starts=[]
        for connection in self.connections:
            if not connection.active:continue
            left=_base(connection.from_component,ids);right=_base(connection.to_component,ids)
            if "SRC" in connection.from_port.upper() and left==wp_id:starts.append(right)
            if "SRC" in connection.to_port.upper() and right==wp_id:starts.append(left)
            if _medium(connection.from_port)=="EL" or _medium(connection.to_port)=="EL":continue
            if left in graph and right in graph:
                graph[left].add(right);graph[right].add(left)
        seen=set();stack=starts;source_components=[]
        while stack:
            node=stack.pop()
            if node in seen or node not in byid:continue
            seen.add(node);component=byid[node]
            if component.kind=="Quelle":
                if component.aktiv:source_components.append(component)
            elif component.kind in {"Knoten","Speicher","Pumpe"}:
                stack.extend(graph[node]-seen)
        if not source_components:
            raise ValueError("Keine aktive Quelle am Quellkreis der Wärmepumpe angeschlossen.")
        recommendations=[]
        for source in source_components:
            name=_n(source.id+" "+source.typ)
            if "solar" in name:continue
            if "luft" in name:
                source_kind="luft";source_temp=float(np.median(self._arr("T_aussen","Außentemperatur",default=10)))
            elif "geothermie" in name or "sole" in name:
                source_kind="ground";source_temp=float(source.ground_initial_temp_c)
            elif "wasser" in name:
                source_kind="ground";source_temp=float(np.median(self._arr("T_Quelle_Wasser",default=10)))
            else:continue
            source_limit=source.p_max_out if source.p_max_out>0 else math.inf
            if "geothermie" in name or "sole" in name:
                source_limit=min(source_limit,self.geothermal_storage_parameters(source)["max_extraction_kw"])
            for manufacturer in manufacturers():
                for model in models_for(manufacturer):
                    spec=get_model(manufacturer,model);model_kind=_n(spec["source_type"])
                    if (source_kind=="luft") != ("luft" in model_kind):continue
                    source_min,source_max=spec["source_bounds_c"]
                    sink_min,sink_max=spec["sink_bounds_c"]
                    if not source_min<=source_temp<=source_max:continue
                    outlet=max(sink_min,min(target,sink_max))
                    performance=performance_at(manufacturer,model,source_temp,outlet)
                    if not performance:continue
                    source_limited=source_limit/(1-1/performance["cop"])
                    available=min(performance["p_max_kw"],source_limited)
                    coverage=min(1.0,available/peak)
                    recommendations.append({"manufacturer":manufacturer,"model":model,"source":source.id,
                        "source_temp":source_temp,"source_limit":source_limit,"outlet":outlet,"target":target,
                        "power":available,"nominal_power":float(spec["p_max_ref_kw"]),"coverage":coverage,
                        "cop":performance["cop"],"spec":spec})
        recommendations.sort(key=lambda item:(-item["coverage"],max(0.0,target-item["outlet"]),abs(item["spec"]["p_max_ref_kw"]-peak)))
        return peak,recommendations

    def demand_columns(self):
        """Kandidaten für Verbraucher-Lastgänge, keine Umwelt-/Temperaturspalten."""
        out=[]
        for col in self.inputs.columns:
            k=_n(col)
            if col == "Bedarf" or k.startswith("bedarf") or k.startswith("lastgang") or k.startswith("waermebedarf"):
                out.append(str(col))
        return out

    def _prepare_cop(self):
        self._cop_lookup={};self._cop_x=[];self._cop_y=[]
        if self.cop_df.empty:return
        a,b,d=(_col(self.cop_df,n) for n in ("T_Quelle","T_VL","COP"))
        if not (a and b and d):return
        for _,r in self.cop_df[[a,b,d]].iterrows():
            try:
                x=float(r[a]);y=float(r[b]);z=float(r[d])
                if math.isfinite(x) and math.isfinite(y) and math.isfinite(z):self._cop_lookup[(x,y)]=z
            except (TypeError,ValueError):pass
        self._cop_x=sorted({x for x,y in self._cop_lookup});self._cop_y=sorted({y for x,y in self._cop_lookup})
    def cop(self,ts,tv,c=None):
        """COP-Kennfeld mit bilinearer Interpolation; schnelle, vorberechnete Lookup-Tabelle."""
        if self._cop_lookup:
            def bracket(v,arr):
                if len(arr)==1:return arr[0],arr[0]
                return max((z for z in arr if z<=v),default=arr[0]),min((z for z in arr if z>=v),default=arr[-1])
            x0,x1=bracket(ts,self._cop_x);y0,y1=bracket(tv,self._cop_y)
            def val(x,y):
                if (x,y) in self._cop_lookup:return self._cop_lookup[(x,y)]
                # Unvollständiges Kennfeld: nächsten vorhandenen Messpunkt verwenden.
                return min(self._cop_lookup.items(),key=lambda kv:(kv[0][0]-x)**2+(kv[0][1]-y)**2)[1]
            q00,q10,q01,q11=val(x0,y0),val(x1,y0),val(x0,y1),val(x1,y1)
            fx=0 if x0==x1 else (ts-x0)/(x1-x0);fy=0 if y0==y1 else (tv-y0)/(y1-y0)
            return max(1.05,(1-fx)*(1-fy)*q00+fx*(1-fy)*q10+(1-fx)*fy*q01+fx*fy*q11)
        if c and c.cop_a is not None:return max(1.05,c.cop_a-(c.cop_b or 0)*max(0,tv-ts))
        lift=max(5.,tv-ts);return max(1.1,min(6.,.48*(tv+273.15)/lift))
    @staticmethod
    def _storage_enthalpy(layers, t_min, layer_capacity):
        """Sensible heat above the reference temperature, in kWh."""
        arr = np.asarray(layers, dtype=float)
        return float(np.sum(np.maximum(0.0, arr - float(t_min))) * float(layer_capacity))

    @staticmethod
    def _apply_storage_delta(st, delta_kwh, ambient_c, k_loss_kw_per_k, t_max):
        """Apply hourly net heat to a vertically stratified water store.

        Layer index 0 is the bottom and index -1 is the top. Charging enters
        at the top; discharging removes heat from the top first. Buoyancy
        inversion is removed by mixing adjacent layers while conserving energy.
        Returns the heat loss in kWh for the one-hour step.
        """
        layers = st["layers"]
        t_min = float(st["tmin"])
        cap_layer = max(1e-12, float(st["layer_capacity"]))
        n_layers = len(layers)

        # The caller's delta includes charge, discharge and the loss that will
        # be calculated below. Apply charge/discharge first; losses are then
        # applied layer by layer, so the stored enthalpy remains consistent.
        applied = float(delta_kwh)
        if applied > 0.0:
            remaining = applied
            for j in range(n_layers - 1, -1, -1):
                room = max(0.0, float(t_max) - layers[j]) * cap_layer
                add = min(remaining, room)
                layers[j] += add / cap_layer
                remaining -= add
                if remaining <= 1e-9:
                    break
        elif applied < 0.0:
            remaining = -applied
            for j in range(n_layers - 1, -1, -1):
                available = max(0.0, layers[j] - t_min) * cap_layer
                take = min(remaining, available)
                layers[j] -= take / cap_layer
                remaining -= take
                if remaining <= 1e-9:
                    break

        # One-hour heat loss, distributed over the layers according to their
        # temperature above ambient. k_loss is in kW/K; for dt=1 h, kWh= kW.
        loss_kwh = 0.0
        if k_loss_kw_per_k > 0:
            for j in range(n_layers):
                driving = max(0.0, float(layers[j]) - float(ambient_c))
                requested = max(0.0, float(k_loss_kw_per_k)) * driving / n_layers
                removable = max(0.0, layers[j] - t_min) * cap_layer
                loss = min(requested, removable)
                layers[j] -= loss / cap_layer
                loss_kwh += loss

        # Natural convection: if a lower layer is hotter than the layer above,
        # mix the pair to the same temperature (energy conserving).
        for _ in range(n_layers):
            changed = False
            for j in range(n_layers - 1):
                if layers[j] > layers[j + 1] + 1e-9:
                    mean_t = 0.5 * (layers[j] + layers[j + 1])
                    layers[j] = mean_t
                    layers[j + 1] = mean_t
                    changed = True
            if not changed:
                break

        # Clamp numerical drift and calculate all aggregate state variables
        # from the actual layer profile rather than maintaining a second,
        # potentially inconsistent energy state.
        np.clip(layers, t_min, float(t_max), out=layers)
        st["energy"] = min(st["cap"], SimulationEngine._storage_enthalpy(
            layers, t_min, cap_layer))
        st["temp"] = float(layers[-1])
        st["avg_temp"] = float(np.mean(layers))
        st["bottom_temp"] = float(layers[0])
        st["layer_temps"] = layers.copy()
        return float(loss_kwh)

    def _strategy_priority(self, component, outdoor_c=None, month=None):
        """Absolute priority 1–5 only; no hidden seasonal +/- corrections."""
        try:return max(1,min(5,int(component.prio)))
        except Exception:return 5

    @staticmethod
    def _solar_position(hour_index, latitude, longitude):
        if isinstance(hour_index, (pd.Timestamp,)):
            day=int(hour_index.dayofyear)
            hour=float(hour_index.hour)+float(hour_index.minute)/60.0
        else:
            day=int(hour_index)//24+1
            hour=int(hour_index)%24
        decl=math.radians(23.44)*math.sin(math.radians(360.0*(284+day)/365.0))
        solar_hour=hour+float(longitude)/15.0-1.0
        ha=math.radians(15.0*(solar_hour-12.0))
        latr=math.radians(max(-90.0,min(90.0,float(latitude))))
        cosz=math.sin(latr)*math.sin(decl)+math.cos(latr)*math.cos(decl)*math.cos(ha)
        return day,hour,ha,max(0.0,cosz),latr,decl

    @classmethod
    def _solar_factor(cls, hour_index, outdoor_c, tilt_deg, azimuth_deg, latitude=51.05, longitude=13.74):
        """Plane-of-array / horizontal irradiance ratio from site and module angles."""
        _,_,ha,cosz,latr,decl=cls._solar_position(hour_index,latitude,longitude)
        if cosz<=0:return 0.0
        tilt=math.radians(max(0,min(90,tilt_deg)))
        az=math.radians(azimuth_deg-180.0)
        sinz=math.sqrt(max(0.0,1.0-cosz*cosz))
        cos_inc=cosz*math.cos(tilt)+sinz*math.sin(tilt)*math.cos(ha-az)
        return max(0.0,min(1.4,cos_inc/max(cosz,0.12)))

    @classmethod
    def _clear_sky_irradiance(cls, hour_index, latitude, longitude):
        """Haurwitz clear-sky GHI estimate in W/m²; weather/cloud cover is not modeled."""
        _,_,_,cosz,_,_=cls._solar_position(hour_index,latitude,longitude)
        if cosz<=0:return 0.0
        return 1098.0*cosz*math.exp(-0.059/max(cosz,0.01))

    @staticmethod
    def geothermal_storage_parameters(component):
        count=max(1,int(component.ground_borehole_count))
        depth=max(1.0,float(component.ground_depth_m))
        spacing=max(1.0,float(component.ground_borehole_spacing_m))
        arrangement=_n(component.ground_arrangement)
        if arrangement=="einzel":
            effective_radius=spacing/2.0
        elif arrangement=="reihe":
            area=max(spacing*spacing,count*spacing*spacing)
            effective_radius=math.sqrt(area/math.pi)
        else:
            columns=math.ceil(math.sqrt(count));rows=math.ceil(count/columns)
            area=columns*rows*spacing*spacing
            effective_radius=math.sqrt(area/math.pi)
        total_length=count*depth
        soil_volume=math.pi*max(0.75,effective_radius)**2*depth
        thermal_capacity_kwh_per_k=max(1.0,soil_volume*0.45)
        logarithm=max(1.0,math.log(max(1.5,effective_radius/0.075)))
        conductance_kw_per_k=2.0*math.pi*max(0.1,float(component.ground_lambda_w_mk))*total_length/logarithm/1000.0

        probe_type=_n(getattr(component,"ground_probe_type","Doppel-U-Sonde"))
        probe_factor={"usonde":1.0,"doppelusonde":1.9,"doppelusuonde":1.9}.get(probe_type,1.9)
        diameter_m=max(0.02,min(0.08,float(getattr(component,"ground_probe_diameter_mm",32.0))/1000.0))
        roughness_m=max(0.000001,min(0.001,float(getattr(component,"ground_probe_roughness_mm",0.01))/1000.0))
        glycol_pct=max(0.0,min(50.0,float(getattr(component,"ground_glykol_pct",25.0))))
        cp_kj_kgk=4.186*(1.0-glycol_pct/100.0)+2.9*(glycol_pct/100.0)
        rho=1000.0*(1.0-0.0005*glycol_pct)
        mass_flow_per_probe=max(0.05,float(getattr(component,"ground_mass_flow_per_probe_kg_s",0.30)))
        pressure_loss_kpa=max(1.0,float(getattr(component,"ground_pressure_loss_per_probe_kpa",30.0)))
        area_m2=math.pi*diameter_m**2/4.0
        velocity=mass_flow_per_probe/rho/area_m2
        reynolds=rho*velocity*diameter_m/max(1e-6,0.001*(1.0+0.001*glycol_pct))
        if reynolds>2300:
            friction=1.0/( -1.8*math.log10((roughness_m/diameter_m/3.7)**1.11+6.9/max(reynolds,1.0)) )**2
        else:
            friction=64.0/max(reynolds,1.0)
        hydraulic_loss_kpa=friction*(depth/diameter_m)*rho*velocity**2/2000.0*probe_factor
        max_allowed_mass_flow=mass_flow_per_probe
        if hydraulic_loss_kpa>pressure_loss_kpa:
            max_allowed_mass_flow=max(0.05,mass_flow_per_probe*math.sqrt(pressure_loss_kpa/max(hydraulic_loss_kpa,1e-9)))

        delta_t_allowed=max(2.0,min(8.0,component.ground_initial_temp_c-component.ground_min_temp_c))
        thermal_limit_kw=max_allowed_mass_flow*cp_kj_kgk*delta_t_allowed*count
        bore_limit_kw=max(0.0,float(component.ground_extraction_w_m))*total_length/1000.0
        max_extraction_kw=max(0.0,min(bore_limit_kw,thermal_limit_kw,source_limit_kw if False else 1e9))
        return {"borehole_count":count,"total_length_m":total_length,"soil_volume_m3":soil_volume,
                "thermal_capacity_kwh_per_k":thermal_capacity_kwh_per_k,"conductance_kw_per_k":conductance_kw_per_k,
                "max_extraction_kw":max_extraction_kw,"effective_radius_m":effective_radius,
                "probe_type":probe_type,"probe_diameter_m":diameter_m,"probe_roughness_m":roughness_m,
                "glykol_pct":glycol_pct,"cp_kj_kgk":cp_kj_kgk,"rho_kg_m3":rho,
                "mass_flow_per_probe_kg_s":max_allowed_mass_flow,"field_mass_flow_kg_s":max_allowed_mass_flow*count,
                "pressure_loss_per_probe_kpa":pressure_loss_kpa,"pressure_loss_field_kpa":pressure_loss_kpa,
                "calculated_probe_loss_kpa":hydraulic_loss_kpa}

    @staticmethod
    def consumer_supply_temperature(component, timestamp, outdoor_c):
        if getattr(component,"temperature_curve_mode","fixed") == "outdoor":
            reference=float(getattr(component,"outdoor_reference_c",10.0))
            slope=float(getattr(component,"outdoor_supply_slope_c_per_k",1.5))
            minimum=float(getattr(component,"outdoor_min_supply_c",75.0))
            maximum=float(getattr(component,"outdoor_max_supply_c",90.0))
            return max(minimum,min(maximum,maximum-(float(outdoor_c)-reference)*slope))
        raw=getattr(component,"monthly_supply_temperatures","")
        try:
            values=[float(v.strip().replace(',', '.')) for v in str(raw).split(';') if v.strip()] if raw else []
        except (TypeError,ValueError):
            values=[]
        if len(values)==12:
            month=int(timestamp.month) if timestamp is not None else 1
            return max(0.0,values[max(1,min(12,month))-1])
        return float(component.t_max_out if component.t_max_out>0 else 75.0)

    @staticmethod
    def max_low_temperature_heat_for_mix(remaining_heat_kw, supply_points, wp_outlet_c, gas_outlet_c, return_c, target_c):
        """Maximum low-temperature WP heat mixable to target with hot boiler water."""
        remaining=max(0.0,float(remaining_heat_kw))
        if remaining<=0 or wp_outlet_c>=target_c or gas_outlet_c<=target_c:return remaining
        wp_delta=max(0.5,float(wp_outlet_c)-float(return_c))
        gas_delta=max(0.5,float(gas_outlet_c)-float(return_c))
        gas_term=(float(gas_outlet_c)-float(target_c))/gas_delta
        wp_term=(float(wp_outlet_c)-float(target_c))/wp_delta
        existing_margin=sum(max(0.0,float(q))*(float(temp)-float(target_c))/max(0.5,float(temp)-float(return_c)) for q,temp in supply_points)
        if gas_term<=wp_term:return remaining
        return max(0.0,min(remaining,(existing_margin+remaining*gas_term)/(gas_term-wp_term)))

    @staticmethod
    def mix_network_supply(supply_points, return_c, target_c):
        """Return network supply temperature and return-water bypass mass flow."""
        total_mass=sum(max(0.0,float(q))/max(0.5,float(temp)-float(return_c)) for q,temp in supply_points)
        total_heat=sum(max(0.0,float(q)) for q,_ in supply_points)
        if total_mass<=0 or total_heat<=0:
            return float(return_c),0.0
        mixed_temp=sum(max(0.0,float(q))/max(0.5,float(temp)-float(return_c))*float(temp)
                       for q,temp in supply_points)/total_mass
        if mixed_temp<=target_c or target_c<=return_c:
            return mixed_temp,0.0
        target_mass=total_heat/(float(target_c)-float(return_c))
        return float(target_c),max(0.0,target_mass-total_mass)

    def run(self,progress=None,cancel=None):
        if self.inputs.empty:raise ValueError("Bitte zuerst einen Lastgang oder Temperaturzeitreihen importieren.")
        n=len(self.inputs);ids=[c.id for c in self.components];byid={c.id:c for c in self.components}
        active_links=[]
        for link in self.connections:
            if not link.active: continue
            a0=_base(link.from_component,ids); b0=_base(link.to_component,ids)
            ca0=byid.get(a0); cb0=byid.get(b0)
            active_links.append(link)
        # Hydraulic connectivity graph excludes electrical-only wires. This lets a
        # WP charge a store through an inline pump instead of requiring a direct edge.
        thermal_graph={c.id:set() for c in self.components}
        def link_medium(link):
            a=_base(link.from_component,ids); b=_base(link.to_component,ids)
            ca=byid.get(a); cb=byid.get(b)
            pa=_medium(link.from_port); pb=_medium(link.to_port)
            # Knoten-Ports sind Sammelpunkte, keine Medienangabe. Das Medium muss
            # deshalb vom jeweils anderen Komponentenport übernommen werden.
            if ca and ca.kind=="Knoten" and str(link.from_port).upper().startswith("NODE_"):
                return pb or ("EL" if "EL" in str(link.to_port).upper() else None)
            if cb and cb.kind=="Knoten" and str(link.to_port).upper().startswith("NODE_"):
                return pa or ("EL" if "EL" in str(link.from_port).upper() else None)
            if pa and pb and pa!=pb and "EL" not in {pa,pb}:
                # Pump IN/OUT and legacy aliases inherit the hydraulic medium.
                return pa if pa in {"VL","RL"} else pb
            return pa or pb
        for link in active_links:
            medium=link_medium(link)
            if medium=="EL": continue
            a=_base(link.from_component,ids); b=_base(link.to_component,ids)
            if a in thermal_graph and b in thermal_graph:
                thermal_graph[a].add(b); thermal_graph[b].add(a)
        def thermally_connected(start, end):
            if start==end:return True
            seen=set(); stack=[start]
            while stack:
                node=stack.pop()
                if node==end:return True
                if node in seen:continue
                seen.add(node); stack.extend(thermal_graph.get(node,set())-seen)
            return False
        def connected_from_wp_side(wp_id, storage_id, side):
            side=side.upper()
            starts=[]
            for link in active_links:
                a=_base(link.from_component,ids);b=_base(link.to_component,ids)
                if a==wp_id and side in str(link.from_port).upper():starts.append(b)
                elif b==wp_id and side in str(link.to_port).upper():starts.append(a)
            seen=set();stack=starts
            while stack:
                node=stack.pop()
                if node==storage_id:return True
                if node in seen or node not in byid:continue
                seen.add(node)
                if byid[node].kind not in {"Knoten","Speicher","Pumpe"}:continue
                stack.extend(thermal_graph.get(node,set())-seen)
            return False
        def storage_serves_consumer(storage_id):
            if not consumers:return True
            seen=set();stack=[storage_id]
            while stack:
                node=stack.pop()
                if node in seen or node not in byid:continue
                if byid[node].kind=="Verbraucher":return True
                seen.add(node)
                if node!=storage_id and byid[node].kind not in {"Knoten","Speicher","Pumpe"}:continue
                stack.extend(thermal_graph.get(node,set())-seen)
            return False
        connected=self._reachable()
        equipment=[c for c in self.components if c.aktiv and c.kind!="Knoten" and c.id in connected]
        pump_comps=[c for c in equipment if c.kind=="Pumpe"]
        global_demand=self._arr("Bedarf","Wärmebedarf")
        consumers=[c for c in equipment if c.kind=="Verbraucher"]
        demand_columns=self.demand_columns()
        assigned={c.id:c.lastgang for c in consumers if c.lastgang and c.lastgang in self.inputs.columns}
        if assigned:
            demand_by_consumer={c.id:(np.maximum(0.,pd.to_numeric(self.inputs[assigned[c.id]],errors="coerce").fillna(0.).to_numpy(float)) if c.id in assigned else np.zeros(n)) for c in consumers}
            demand_a=np.sum(list(demand_by_consumer.values()),axis=0) if demand_by_consumer else np.zeros(n)
            for c in consumers:
                if c.id not in assigned:
                    self.warnings.append(f"Verbraucher '{c.id}' hat keinen Lastgang zugewiesen und erhält 0 kW Bedarf.")
        elif len(consumers)==1:
            # Rückwärtskompatibilität: ein Verbraucher darf den allgemeinen Bedarf nutzen.
            demand_by_consumer={consumers[0].id:global_demand}
            demand_a=global_demand
        elif len(consumers)>1:
            demand_by_consumer={c.id:np.zeros(n) for c in consumers}
            demand_a=np.zeros(n)
            self.warnings.append("Mehrere Verbraucher vorhanden, aber kein Lastgang zugewiesen. Bitte Lastgänge im Komponentendialog zuweisen.")
        else:
            demand_by_consumer={};demand_a=global_demand
        ta_a=self._arr("T_aussen","Außentemperatur",default=10)
        geo_a=self._arr("T_Quelle_Geothermie",default=10);water_a=self._arr("T_Quelle_Wasser",default=10)
        target_a=self._arr("T_Ziel_Netz",default=55);ret_a=self._arr("T_Rueck_Netz",default=35)
        simulation_start=_parse_datetime(self.inputs.iloc[0].get(_col(self.inputs,"Datum","Zeit","Timestamp","DateTime"),"")) or pd.Timestamp("2025-01-01 00:00")
        timestamp_column=_col(self.inputs,"Datum","Zeit","Timestamp","DateTime")
        solar_column=next((column for column in self.inputs.columns if _n(column) in {"solarstrahlung","globalstrahlung","ghi","einstrahlung","irradiance","solar"}),None)
        imported_solar=pd.to_numeric(self.inputs[solar_column],errors="coerce") if solar_column is not None else pd.Series(dtype=float)
        clear_sky=np.asarray([self._clear_sky_irradiance(simulation_start+pd.Timedelta(hours=i),self.site_latitude,self.site_longitude) for i in range(n)],dtype=float)
        if solar_column is not None and imported_solar.notna().any():
            sol_a=imported_solar.to_numpy(float)
            if len(sol_a) and np.nanmax(sol_a)<=1.5:sol_a=sol_a*1000.0
            missing=~np.isfinite(sol_a)
            sol_a[missing]=clear_sky[missing]
            irradiance_source="Importierte Globalstrahlung"
        else:
            sol_a=clear_sky
            irradiance_source="Clear-Sky-Schätzung am Kartenstandort"
        stores={}
        for c in equipment:
            if c.kind=="Speicher":
                tmin=c.t_min_in;cap=c.volume*1.163*max(0,c.t_max_out-tmin) if c.volume>0 else 20000.
                initial=c.volume*1.163*max(0,min(c.t_init,c.t_max_out)-tmin) if c.volume>0 else 0.
                layer_count=max(2, min(30, int(getattr(c, "storage_layers", 10) or 10)))
                initial_temp=min(c.t_init,c.t_max_out)
                # Initial profile is gently stratified: warmer at the top, cooler at the bottom,
                # with the volume-average remaining close to the configured initial temperature.
                spread=min(8.0, max(0.0, initial_temp-tmin)*0.25)
                layers=np.linspace(max(tmin, initial_temp-spread/2), min(c.t_max_out, initial_temp+spread/2), layer_count)
                layer_capacity = (c.volume*1.163/layer_count if c.volume>0 else 20000./layer_count)
                initial_energy = self._storage_enthalpy(layers, tmin, layer_capacity)
                stores[c.id]={"energy":min(initial_energy,cap),"temp":float(layers[-1]),"avg_temp":float(np.mean(layers)),
                              "bottom_temp":float(layers[0]),"layers":layers,"cap":cap,"tmin":tmin,
                              "layer_count":layer_count,"layer_capacity":layer_capacity,"layer_temps":layers.copy()}
        ground_components={c.id:c for c in equipment if c.kind=="Quelle" and ("geothermie" in _n(c.id+" "+c.typ) or "sole" in _n(c.id+" "+c.typ))}
        ground_states={}
        for component_id,component in ground_components.items():
            params=self.geothermal_storage_parameters(component)
            initial_temp=min(component.ground_max_temp_c,max(component.ground_min_temp_c,component.ground_initial_temp_c))
            ground_states[component_id]={**params,"temp":initial_temp,"initial_temp":initial_temp,"regen_kw":0.0,"extraction_kw":0.0,"soil_recharge_kw":0.0}
        air_sources=[c for c in equipment if c.kind=="Quelle" and "luft" in _n(c.id+" "+c.typ)]
        # Elektrische Speicher starten mit ihrem eingestellten Ladezustand.
        batteries={c.id:{"capacity":max(0.0,c.capacity_kwh),"priority":max(1,min(5,int(c.prio))),"p_limit":max(0.0,c.p_max_out),
                         "soc":max(0.0,min(100.0,c.soc_init_pct))/100.0*max(0.0,c.capacity_kwh),
                         "eta_c":max(0.01,min(1.0,c.eta_charge)),
                         "eta_d":max(0.01,min(1.0,c.eta_discharge))}
             for c in sorted((c for c in equipment if c.kind=="Batterie"),key=lambda c:(c.prio,c.id))}
        electric_consumers=sorted([c for c in equipment if c.kind=="Stromverbraucher"],key=lambda c:(c.prio,c.id))
        pv_components=sorted([c for c in equipment if c.kind=="PV"],key=lambda c:(c.prio,c.id))
        # Das Stromnetz ist eine unbegrenzte Quelle/Senke. Es wird nur als verfügbar
        # betrachtet, wenn mindestens eine aktive Netz-Komponente im Schema existiert.
        grid_available=any(c.kind=="Netz" and c.aktiv for c in equipment)
        grid_power_limit=sum(c.p_max_out for c in equipment if c.kind=="Netz" and c.aktiv and c.p_max_out>0)
        if grid_available and grid_power_limit<=0:grid_power_limit=math.inf
        rows=[];port_rows=[];connection_rows=[]
        for i in range(n):
            if cancel is not None and cancel.is_set():break
            timestamp=_parse_datetime(self.inputs.iloc[i].get(timestamp_column,"")) if timestamp_column else None
            timestamp=timestamp or simulation_start+pd.Timedelta(hours=i)
            demand=max(0.,demand_a[i]); original=demand; target=target_a[i]; ret=ret_a[i]
            # Laufzeitfreigaben sind je Maschine separat und wirken vor der Dispatch-Logik.
            available_ids={c.id for c in equipment if _in_component_window(timestamp,c)}
            available_consumer_targets=[self.consumer_supply_temperature(c,timestamp,float(ta_a[i]))
                                       for c in consumers if c.id in available_ids and demand_by_consumer.get(c.id,np.zeros(n))[i]>0]
            if available_consumer_targets:
                target=max(target,float(max(available_consumer_targets)))
            for _st in stores.values():
                _st["energy_before_layers"]=_st["energy"]
                _st["energy_before_hour"]=_st["energy"]
            for component_id,state in ground_states.items():
                component=ground_components[component_id]
                previous_temp=state["temp"]
                boundary_temp=float(geo_a[i])
                recharge_kw=state["conductance_kw_per_k"]*(boundary_temp-previous_temp)
                state["temp"]=min(component.ground_max_temp_c,max(component.ground_min_temp_c,
                    previous_temp+recharge_kw/max(state["thermal_capacity_kwh_per_k"],1e-9)))
                actual_soil_recharge=(state["temp"]-previous_temp)*state["thermal_capacity_kwh_per_k"]
                before_regeneration=state["temp"]
                regen_kw=0.0
                if getattr(component,"ground_regeneration_enabled",True) and air_sources and ta_a[i]>state["temp"]+1.0 and component.ground_regen_max_kw>0:
                    available_air=sum(max(0.0,source.p_max_out) for source in air_sources if source.id in available_ids)
                    field_max_flow=state["field_mass_flow_kg_s"]
                    cp_kj=state["cp_kj_kgk"]
                    air_temperature_limit=max(0.0,float(ta_a[i])-state["temp"])*field_max_flow*cp_kj
                    regen_limit=min(component.ground_regen_max_kw,available_air,air_temperature_limit)
                    regen_kw=min(regen_limit,state["conductance_kw_per_k"]*max(0.0,float(ta_a[i])-state["temp"]))
                    state["temp"]=min(component.ground_max_temp_c,max(component.ground_min_temp_c,
                        state["temp"]+regen_kw/max(state["thermal_capacity_kwh_per_k"],1e-9)))
                actual_regeneration=(state["temp"]-before_regeneration)*state["thermal_capacity_kwh_per_k"]
                state["regen_kw"]=actual_regeneration;state["extraction_kw"]=0.0;state["soil_recharge_kw"]=actual_soil_recharge
            # Hydraulische Pumpenleistung: Δp[kPa] * Vdot[m³/s] / η = kW.
            # Bis zur vollständigen Netz-Hydraulik wird der eingestellte Nennmassenstrom verwendet.
            # Nominal flow is a fallback until the hydraulic network solver is added.
            # Electrical pump power uses Δp[kPa] * Vdot[m³/s] / eta.
            pump_el=0.0
            pump_vdot=0.0
            for pc in pump_comps:
                nominal_m=max(0.0,pc.m_dot_nom)
                nominal_vdot=nominal_m*3.6
                pump_vdot += nominal_vdot
                pump_el += max(0.0,pc.dp_nom_kpa)*(nominal_vdot/3600.0)/max(0.05,min(1.0,pc.eta_pump))
            pv_kw=0.0
            for pvc in pv_components:
                if pvc.id not in available_ids or not _in_component_window(timestamp,pvc):continue
                configured=max(0.0,pvc.p_max_out)
                if pvc.lastgang and pvc.lastgang in self.inputs.columns:
                    available=max(0.0,_f(self.inputs.iloc[i][pvc.lastgang]))
                elif "PV_Erzeugung" in self.inputs.columns:
                    available=max(0.0,_f(self.inputs.iloc[i]["PV_Erzeugung"]))
                else:
                    plane_irradiance=max(0.0,float(sol_a[i]))*self._solar_factor(timestamp,float(ta_a[i]),pvc.tilt_deg,pvc.azimuth_deg,self.site_latitude,self.site_longitude)
                    available=configured*plane_irradiance/1000.0*0.90*max(0.0,1.0-0.004*max(0.0,float(ta_a[i])-25.0))
                pv_kw+=min(configured,available) if configured>0 else available
            el_consumer_kw=0.0
            for ec in electric_consumers:
                if ec.id not in available_ids:continue
                if ec.lastgang and ec.lastgang in self.inputs.columns:
                    value=pd.to_numeric(pd.Series([self.inputs.iloc[i][ec.lastgang]]),errors="coerce").fillna(0.0).iloc[0]
                    el_consumer_kw+=max(0.0,float(value))
                else:el_consumer_kw+=max(0.0,ec.p_max_out)
            wp=gas=pth=wpel=delivered=storage_out=0.;cops=[];supply_t=[];supply_qt=[]
            heat_exchanger_detail={}
            wp_cycle_fraction=np.nan
            wp_detail={};gas_detail={};pth_detail={};source_extraction={};source_temps={};storage_discharge={};storage_charge={};storage_loss={};wp_source_map={};wp_pi_values=[];wp_operation={};wp_cycle_details={};wp_cycles=[]
            def source_temperature(source):
                normalized=_n(source.id+" "+source.typ)
                if "luft" in normalized:return float(ta_a[i])
                if source.id in ground_states:return float(ground_states[source.id]["temp"])
                if "wasser" in normalized:return float(water_a[i])
                if "solar" in normalized:return min(float(source.t_max_out),float(ta_a[i])+0.05*max(0.0,float(sol_a[i])))
                if "geothermie" in normalized or "sole" in normalized:return float(geo_a[i])
                return float(source.t_max_out)
            for src in equipment:
                if src.kind=="Quelle":
                    source_temps[src.id]=source_temperature(src)
            # Quellen bestimmen den verfügbaren Quelltemperaturbereich. Quellenleistung ist durch P_max_out begrenzt.
            month = (pd.Timestamp(2025, 1, 1) + pd.Timedelta(hours=int(i))).month
            wp_comps=sorted([c for c in equipment if c.kind=="WP" and c.id in available_ids],key=lambda c:(self._strategy_priority(c, float(ta_a[i]), month),c.id))
            gas_comps=sorted([c for c in equipment if c.kind=="Gas" and c.id in available_ids],key=lambda c:(self._strategy_priority(c, float(ta_a[i]), month),c.id))
            pth_comps=sorted([c for c in equipment if c.kind=="PtH" and c.id in available_ids],key=lambda c:(c.prio,c.id))
            storage_comps=sorted([c for c in equipment if c.kind=="Speicher" and c.id in available_ids],key=lambda c:(c.prio,c.id))
            storage_discharge_comps=[c for c in storage_comps if storage_serves_consumer(c.id)]
            # Solarthermie deckt zuerst Wärme, sofern kein importierter Erzeugungs-Lastgang Vorrang hat.
            solar_thermal_kw = 0.0
            solar_thermal_components = [c for c in equipment if c.kind=="Quelle" and "solar" in _n(c.id+" "+c.typ)]
            for stc in solar_thermal_components:
                if stc.id not in available_ids or not _in_component_window(timestamp,stc): continue
                source_temp=source_temperature(stc)
                if stc.source_temp_min is not None and source_temp < float(stc.source_temp_min): continue
                if stc.source_temp_max is not None and source_temp > float(stc.source_temp_max): continue
                if stc.lastgang and stc.lastgang in self.inputs.columns:
                    st_q=max(0.0,_f(self.inputs.iloc[i][stc.lastgang]))
                elif "Solarthermie_Erzeugung" in self.inputs.columns:
                    st_q=max(0.0,_f(self.inputs.iloc[i]["Solarthermie_Erzeugung"]))
                else:
                    plane_irradiance=max(0.0,float(sol_a[i]))*self._solar_factor(timestamp,float(ta_a[i]),stc.tilt_deg,stc.azimuth_deg,self.site_latitude,self.site_longitude)
                    nominal_kw=max(0.0,float(stc.p_max_out))
                    collector_efficiency=max(0.0,0.75-0.0035*max(0.0,float(stc.t_max_out)-float(ta_a[i]))-0.000012*plane_irradiance)
                    st_q=nominal_kw*(plane_irradiance/1000.0)*collector_efficiency
                st_q=min(st_q,stc.p_max_out if stc.p_max_out>0 else st_q,demand)
                solar_outlet=min(target,stc.t_max_out)
                gas_for_mix=[c for c in equipment if c.kind=="Gas" and c.id in available_ids and _in_component_window(timestamp,c)]
                if gas_for_mix and solar_outlet<target:
                    gas_outlet=max(c.t_max_out for c in gas_for_mix)
                    st_q=min(st_q,self.max_low_temperature_heat_for_mix(
                        demand,supply_qt,solar_outlet,gas_outlet,ret,target))
                if st_q>0:
                    solar_thermal_kw += st_q; demand-=st_q; delivered+=st_q; supply_t.append(solar_outlet); supply_qt.append((st_q,solar_outlet))
            # A hot, consumer-side buffer discharges before the heat pumps; source-side stores never enter this list.
            for sc in storage_discharge_comps:
                st=stores[sc.id]
                st["temp"]=float(st["layers"][-1])
                usable=max(0.0,st["energy"])
                out=min(demand,sc.p_max_out if sc.p_max_out>0 else demand,usable)
                if st["temp"]>=min(target,sc.t_max_out) and out>0:
                    if gas_comps and st["temp"]<target:
                        gas_outlet=max((c.t_max_out for c in gas_comps),default=target)
                        out=min(out,self.max_low_temperature_heat_for_mix(demand,supply_qt,st["temp"],gas_outlet,ret,target))
                    if out<=1e-9:continue
                    storage_out+=out
                    storage_discharge[sc.id]=storage_discharge.get(sc.id,0.0)+out
                    demand-=out;delivered+=out;st["energy"]-=out
                    supply_t.append(st["temp"]);supply_qt.append((out,st["temp"]))
            # Absolute Prioritäten 1–5 werden ohne saisonale Korrektur verwendet.
            # Quellen/Erzeuger sind separat über ihre individuellen Saisonfenster begrenzt.
            # Wärmepumpen; Auslegungstemperatur wird durch T_max_out und max. Temperaturhub begrenzt.
            for c in wp_comps:
                if demand<=0:break
                # Quelle nicht nur über eine direkte Leitung suchen: in Mehrquellensystemen
                # liegen Knoten, Speicher und Pumpen häufig zwischen Quelle und WP.
                # Für die Quellseite bevorzugt SRC-Ports; direkte ältere Schemata bleiben gültig.
                source_candidates=[]
                start_nodes=[]
                for link in active_links:
                    a=_base(link.from_component,ids); b=_base(link.to_component,ids)
                    if a==c.id and ("SRC" in _s(link.from_port).upper() or (b in byid and byid[b].kind=="Quelle")):
                        start_nodes.append(b)
                    elif b==c.id and ("SRC" in _s(link.to_port).upper() or (a in byid and byid[a].kind=="Quelle")):
                        start_nodes.append(a)
                # Wenn das Schema keine SRC-Portnamen verwendet, Rückwärtskompatibilität:
                if not start_nodes:
                    for link in active_links:
                        a=_base(link.from_component,ids); b=_base(link.to_component,ids)
                        if a==c.id: start_nodes.append(b)
                        elif b==c.id: start_nodes.append(a)
                seen_source_nodes=set(); source_stack=list(start_nodes)
                while source_stack:
                    node=source_stack.pop()
                    if node in seen_source_nodes or node not in byid: continue
                    seen_source_nodes.add(node)
                    nc=byid[node]
                    if nc.kind=="Quelle":
                        source_candidates.append(nc); continue
                    # Nur passive Hydraulik und Speicher durchqueren; nicht über andere
                    # Erzeuger oder Verbraucher in einen fremden Heizkreis springen.
                    if node!=c.id and nc.kind not in {"Knoten","Speicher","Pumpe"}: continue
                    source_stack.extend(thermal_graph.get(node,set())-seen_source_nodes)
                source_kind=_n(c.source_type)
                if "luft" in source_kind:
                    source_candidates=[]
                if source_candidates:
                    valid_sources=[]
                    for candidate in source_candidates:
                        nm0=_n(candidate.id+" "+candidate.typ)
                        if "solar" in nm0:
                            solar_source_kw=0.0
                            if candidate.lastgang and candidate.lastgang in self.inputs.columns:
                                solar_source_kw=max(0.0,_f(self.inputs.iloc[i][candidate.lastgang]))
                            elif "Solarthermie_Erzeugung" in self.inputs.columns:
                                solar_source_kw=max(0.0,_f(self.inputs.iloc[i]["Solarthermie_Erzeugung"]))
                            else:
                                solar_source_kw=max(0.0,float(sol_a[i]))*max(0.0,candidate.p_max_out)/1000.0
                            if solar_source_kw<=1e-9:continue
                        t0=source_temperature(candidate)
                        model_spec=get_model(c.manufacturer,c.model) if c.manufacturer and c.model else None
                        if model_spec:
                            source_min,source_max=model_spec["source_bounds_c"]
                            if t0<source_min-5.0 or t0>source_max+5.0:continue
                        if candidate.id not in available_ids: continue
                        if not _in_component_window(timestamp,candidate): continue
                        if candidate.source_temp_min is not None and t0 < float(candidate.source_temp_min): continue
                        if candidate.source_temp_max is not None and t0 > float(candidate.source_temp_max): continue
                        valid_sources.append(candidate)
                    source_candidates=valid_sources
                if source_candidates:
                    # Absolute Priorität (1 bis 5); bei gleicher Priorität entscheidet die ID.
                    # absolute Quellenpriorität (kleinere Zahl zuerst).
                    def source_rank(src):
                        return (max(1,min(5,int(src.prio))), src.id)
                    src=sorted(source_candidates,key=source_rank)[0]
                    source_id=src.id; name=_n(src.id+" "+src.typ); source_ok=True
                    src_temp=source_temperature(src)
                else:
                    if "luft" in source_kind:
                        src_temp=ta_a[i];source_ok=True;source_id="__direct_air__"
                    elif "wasser" in source_kind and "sole" not in source_kind:
                        src_temp=water_a[i];source_ok=True;source_id="__direct_water__"
                    elif "sole" in source_kind:
                        src_temp=geo_a[i];source_ok=True;source_id="__direct_geo__"
                    else:
                        src_temp=geo_a[i];source_ok=False;source_id=None
                if active_links and not source_ok: continue
                tout=min(target,c.t_max_out if c.t_max_out>0 else target)
                tout=min(target,tout)
                if c.t_lift_max and c.t_lift_max>0:tout=min(tout,src_temp+c.t_lift_max)
                performance=performance_at(c.manufacturer,c.model,src_temp,tout) if c.manufacturer and c.model else None
                if c.manufacturer and c.model and performance is None:
                    model_spec=get_model(c.manufacturer,c.model)
                    if model_spec:
                        source_min,source_max=model_spec["source_bounds_c"]
                        sink_min,sink_max=model_spec["sink_bounds_c"]
                        warning=(f"Wärmepumpe '{c.id}': Betriebspunkt Quelle {src_temp:.1f} °C / Senke {tout:.1f} °C außerhalb des Kennfelds "
                                 f"(Quelle {source_min:g}…{source_max:g} °C, Senke {sink_min:g}…{sink_max:g} °C); WP ausgesetzt.")
                    else:
                        warning=f"Wärmepumpe '{c.id}' hat kein Kennfeld für {c.manufacturer} {c.model}; WP ausgesetzt."
                    if warning not in self.warnings:self.warnings.append(warning)
                    continue
                cp=performance["cop"] if performance else self.cop(src_temp,tout,c)
                # Erforderliche Quellleistung begrenzt die nutzbare WP-Heizleistung.
                source_cap=math.inf
                if source_id and source_id in byid:
                    source_component=byid[source_id]
                    source_cap=source_component.p_max_out if source_component.p_max_out>0 else math.inf
                    if "solar" in _n(source_id):source_cap=min(source_cap,max(0.0,sol_a[i])*self.solar_scale_kw)
                if source_id in ground_states:
                    ground=ground_states[source_id];ground_component=ground_components[source_id]
                    available_heat=max(0.0,ground["temp"]-ground_component.ground_min_temp_c)*ground["thermal_capacity_kwh_per_k"]
                    field_available=ground["field_mass_flow_kg_s"]*ground["cp_kj_kgk"]*max(2.0,min(8.0,ground["temp"]-ground_component.ground_min_temp_c))
                    source_cap=min(source_cap,ground["max_extraction_kw"],available_heat,field_available)
                qmax=c.p_max_out if c.p_max_out>0 else demand
                if performance:qmax=min(qmax,performance["p_max_kw"])
                if math.isfinite(source_cap):qmax=min(qmax,source_cap/(1.0-1.0/max(cp,1.01)))
                demand_q=min(demand,qmax)
                if gas_comps and tout<target:
                    gas_outlet=max((c.t_max_out for c in gas_comps),default=target)
                    demand_q=min(demand_q,self.max_low_temperature_heat_for_mix(demand,supply_qt,tout,gas_outlet,ret,target))
                # Speicher laden, wenn die WP-Auslasstemperatur höher als die aktuelle Speichertemperatur ist.
                charge_targets=[];charge_room=0.0
                for sc in storage_comps:
                    st=stores[sc.id]
                    linked=connected_from_wp_side(c.id,sc.id,"SNK")
                    room=max(0.0,st["cap"]-st["energy"])
                    # Only charge when the WP can actually deliver a higher
                    # temperature than the current top layer and the hydraulic
                    # network links both components.
                    if linked and sc.id not in storage_discharge and room>1e-9 and tout>float(st["layers"][-1])+0.1:
                        charge_targets.append((sc,st,room));charge_room+=room
                # Use remaining WP capacity for storage charging (hourly time step).
                # This is a simple capacity-following controller, not an economic forecast.
                extra=min(max(0.0,qmax-demand_q),charge_room) if charge_targets else 0.0
                q=demand_q+extra
                if q<=0:continue
                wp+=q;wpel+=q/cp;cops.append(cp);demand-=demand_q;delivered+=demand_q;supply_t.append(tout)
                wp_detail[c.id]=(q,tout,cp,source_id,src_temp);wp_source_map[c.id]=(source_id,src_temp)
                if performance and demand_q>0:
                    wp_pi_values.append((performance["performance_index"],demand_q))
                    wp_operation[c.id]=(performance["performance_index"]*100.0,cp,demand_q)
                    minimum_output=performance["p_min_kw"]
                    cycle_fraction=min(1.0,demand_q/minimum_output) if minimum_output>0 else 1.0
                    wp_cycle_details[c.id]=(minimum_output,cycle_fraction)
                    wp_cycles.append((cycle_fraction,demand_q))
                if source_ok and source_id:
                    extracted=q*(1.0-1.0/cp)
                    source_extraction[source_id]=source_extraction.get(source_id,0.0)+extracted
                    if source_id in ground_states:
                        ground=ground_states[source_id]
                        ground["temp"]=max(ground_components[source_id].ground_min_temp_c,
                                           ground["temp"]-extracted/max(ground["thermal_capacity_kwh_per_k"],1e-9))
                        ground["extraction_kw"]+=extracted
                if demand_q>0:supply_qt.append((demand_q,tout))
                remaining_extra=extra
                for sc,st,room in charge_targets:
                    # Do not exceed the store's temperature limit; convert the
                    # remaining thermal headroom to an hourly charge-power limit.
                    layer_cap=max(1e-12,float(st["layer_capacity"]))
                    headroom_kwh=max(0.0, sum(max(0.0,sc.t_max_out-float(t))*layer_cap for t in st["layers"]))
                    add=min(room,headroom_kwh,remaining_extra)
                    if add>0:
                        st["energy"]+=add
                        storage_charge[sc.id]=storage_charge.get(sc.id,0.0)+add
                        remaining_extra-=add
                    if remaining_extra<=1e-9:break
            # Verluste werden als kWh je einstündigem Zeitschritt abgezogen.
            for c in storage_comps:
                st=stores[c.id]
                loss=max(0.0, c.k_loss*max(0.0, st["avg_temp"]-ta_a[i]))
                loss=min(loss, st["energy"])
                st["energy"]-=loss
                storage_loss[c.id]=loss
            # Gas deckt die verbleibende Last als Backup, wenn es aktiv und im Schema verbunden ist.
            for c in gas_comps:
                if demand<=0:break
                if not _in_component_window(timestamp,c): continue
                q=min(demand,c.p_max_out if c.p_max_out>0 else demand)
                if q>0:
                    tout=min(target,c.t_max_out if c.t_max_out>0 else target);gas+=q;demand-=q;delivered+=q;supply_t.append(tout);supply_qt.append((q,tout));gas_detail[c.id]=(q,tout)
            # PtH; Solar ist in der Eingabedatei eine kleine stündliche Einstrahlungsgröße, Faktor im Dashboard einstellbar.
            for c in pth_comps:
                if demand<=0:break
                q=min(demand,c.p_max_out if c.p_max_out>0 else demand)
                if q>0:
                    tout=min(target,c.t_max_out if c.t_max_out>0 else target);pth+=q;demand-=q;delivered+=q;supply_t.append(tout);supply_qt.append((q,tout));pth_detail[c.id]=(q,tout)
            # Schichtenmodell: Die Temperatur jeder Schicht ist der führende Zustand.
            # Die stündliche Nettoenergieänderung wird oben eingebracht bzw. oben entnommen.
            # Wärmeverluste werden separat berechnet und über alle Schichten verteilt.
            for sc in storage_comps:
                st = stores[sc.id]
                before = float(st.get("energy_before_layers", st["energy"]))
                after_process = float(st["energy"])
                # Charge/discharge energy change from the hydraulic dispatch.
                process_delta = after_process - before
                # The old dispatch has already subtracted the configured loss from energy.
                # Restore that amount here so the helper can apply it to the layer profile.
                loss_requested = max(0.0, float(storage_loss.get(sc.id, 0.0)))
                net_delta = process_delta + loss_requested
                actual_loss = self._apply_storage_delta(
                    st, net_delta, ta_a[i], sc.k_loss, sc.t_max_out
                )
                storage_loss[sc.id] = actual_loss
                st["energy_before_layers"] = st["energy"]
            # Wärmetauscher trennen Primär- und Sekundärkreise; seine Leistung wird
            # aus den bereits erzeugten Primärströmen übertragen und sekundär begrenzt.
            for exchanger in sorted([c for c in equipment if c.kind=="Waermetauscher" and c.id in available_ids],key=lambda c:(c.prio,c.id)):
                if demand<=0:continue
                efficiency=max(0.01,min(1.0,exchanger.eta_pump))
                primary_available=max(0.0,sum(q for q,t in supply_qt)-float(demand))
                primary_available=min(primary_available,max(0.0,exchanger.p_max_out))
                transferred=primary_available*efficiency
                secondary_outlet=min(target,max(0.0,exchanger.t_max_out if exchanger.t_max_out>0 else target))
                if transferred>0:
                    heat_exchanger_detail[exchanger.id]=(transferred,secondary_outlet)
                    demand-=min(demand,transferred)
                    delivered+=transferred
                    supply_t.append(secondary_outlet)
                    supply_qt.append((transferred,secondary_outlet))

            # Speicher nach Möglichkeit mit nicht benötigter Erzeugungsleistung laden, sofern Quelle wärmer ist.
            # (Die Erzeuger werden nicht über Bedarf hochgefahren; dies verhindert künstlichen Energieüberschuss.)
            storage_temp=max((v["temp"] for v in stores.values()),default=np.nan)
            stenergy=sum(v["energy"] for v in stores.values())
            network_temp,network_return_bypass=self.mix_network_supply(supply_qt,ret,target)
            network_temp=float(target) if delivered>0 else float(ret)
            network_temp=min(target,network_temp)
            # Gedeckte Leistung wird Verbrauchern entsprechend ihrem individuellen Bedarf zugeteilt.
            consumer_delivered={};remaining_delivered=delivered
            for consumer in consumers:
                need=max(0.,float(demand_by_consumer.get(consumer.id,np.zeros(n))[i]))
                take=min(need,remaining_delivered);consumer_delivered[consumer.id]=take;remaining_delivered-=take
            hour=int(_f(self.inputs.iloc[i].get(_col(self.inputs,"Stunde") or self.inputs.columns[0]),i+1))
            wp_source_total=sum(max(0.0, q*(1.0-1.0/max(cp,1.01))) for q,_,cp,_,_ in wp_detail.values())
            pi_weight=sum(weight for _,weight in wp_pi_values)
            pi_mean=(sum(value for value,_ in wp_pi_values)/len(wp_pi_values)*100.0) if wp_pi_values else np.nan
            pi_load_weighted=(sum(value*weight for value,weight in wp_pi_values)/pi_weight*100.0) if pi_weight else np.nan
            cycle_weight=sum(weight for _,weight in wp_cycles)
            wp_cycle_fraction=(sum(fraction*weight for fraction,weight in wp_cycles)/cycle_weight*100.0) if cycle_weight else np.nan
            source_air=sum(value for key,value in source_extraction.items() if key=="__direct_air__" or "luft" in _n(key))
            source_geo=sum(value for key,value in source_extraction.items() if key=="__direct_geo__" or "geothermie" in _n(key) or "sole" in _n(key))
            source_water=sum(value for key,value in source_extraction.items() if key=="__direct_water__" or ("wasser" in _n(key) and "solar" not in _n(key)))
            source_solar=solar_thermal_kw+sum(value for key,value in source_extraction.items() if "solar" in _n(key))
            storage_charge_total=sum(storage_charge.values())
            storage_discharge_total=sum(storage_discharge.values())
            storage_loss_total=sum(storage_loss.values())
            storage_energy_before=sum(v.get("energy_before_hour",v["energy"]) for v in stores.values())
            storage_energy_after=sum(v["energy"] for v in stores.values())
            storage_balance_error=(storage_energy_after-storage_energy_before) - (storage_charge_total-storage_discharge_total-storage_loss_total)
            wp_balance_error=wp-(wp_source_total+wpel)
            demand_balance_error=original-(delivered+max(0.0,demand))
            # Stündliche elektrische Bilanz: PV deckt zuerst Verbraucher, Überschüsse laden
            # Batterien; Defizite werden aus Batterien gedeckt, Rest ist Netzbezug.
            el_load_kw=max(0.0,wpel)+max(0.0,pth)+max(0.0,pump_el)+el_consumer_kw
            el_surplus=max(0.0,pv_kw-el_load_kw)
            el_deficit=max(0.0,el_load_kw-pv_kw)
            battery_charge_kw=0.0; battery_discharge_kw=0.0
            for bid,bst in batteries.items():
                if bid not in available_ids: continue
                room=max(0.0,bst["capacity"]-bst["soc"])
                charge_limit=bst["p_limit"] if bst["p_limit"]>0 else el_surplus
                charge_in=min(el_surplus,room/max(bst["eta_c"],0.01),charge_limit)
                if charge_in>0:
                    bst["soc"] += charge_in*bst["eta_c"]
                    battery_charge_kw += charge_in
                    el_surplus -= charge_in
                if el_surplus <= 1e-9 and el_deficit>0:
                    available_out=bst["soc"]*bst["eta_d"]
                    discharge_limit=bst["p_limit"] if bst["p_limit"]>0 else el_deficit
                    discharge=min(el_deficit,available_out,discharge_limit)
                    if discharge>0:
                        bst["soc"] -= discharge/max(bst["eta_d"],0.01)
                        battery_discharge_kw += discharge
                        el_deficit -= discharge
            grid_import_kw=min(max(0.0,el_deficit),grid_power_limit) if grid_available else 0.0
            grid_export_kw=min(max(0.0,el_surplus),grid_power_limit) if grid_available else 0.0
            electric_unserved_kw=max(0.0,el_deficit-grid_import_kw)
            pv_curtailed_kw=max(0.0,el_surplus-grid_export_kw)
            battery_capacity_total=sum(b["capacity"] for b in batteries.values())
            battery_soc_total=sum(b["soc"] for b in batteries.values())
            row={"Stunde":hour,"Bedarf_original":original,"Bedarf_gedeckt [kW]":delivered,"Bedarf_offen [kW]":max(0,demand),
                 "WP_P [kW]":wp,"WP_Quelle [kW]":wp_source_total,"Gas_P [kW]":gas,"PtH_P [kW]":pth,"Solarthermie_P [kW]":solar_thermal_kw,"WP_Strom [kW]":wpel,"PtH_Strom [kW]":pth,"Pumpen_Strom [kW]":pump_el,"Stromverbraucher [kW]":el_consumer_kw,"PV_Erzeugung [kW]":pv_kw,"Batterie_Ladung [kW]":battery_charge_kw,"Batterie_Entladung [kW]":battery_discharge_kw,"Batterie_Kapazitaet [kWh]":battery_capacity_total,"Batterie_Ladezustand [kWh]":battery_soc_total,"Batterie_SOC [%]":(100.0*battery_soc_total/battery_capacity_total if battery_capacity_total>0 else np.nan),"Netz_verfuegbar":bool(grid_available),"Netzbezug [kW]":grid_import_kw,"Netzeinspeisung [kW]":grid_export_kw,"Strombedarf_offen [kW]":electric_unserved_kw,"PV_Abregelung [kW]":pv_curtailed_kw,"Strombedarf_gesamt [kW]":el_load_kw,"Volumenstrom_Pumpen [m³/h]":pump_vdot,"COP [-]":float(np.mean(cops)) if cops else np.nan,
                 "WP_PI_Mittelwert Betrieb [%]":pi_mean,"WP_PI_Lastgang [%]":pi_load_weighted,"WP_PI_Gewicht [kW]":pi_weight,
                 "WP_Taktanteil [%]":wp_cycle_fraction,
                  "WP_Quelle_Luft [kW]":source_air,"WP_Quelle_Geo/Sole [kW]":source_geo,"WP_Quelle_Wasser [kW]":source_water,"WP_Quelle_Solarthermie [kW]":source_solar,
                 "Geothermie_Bodentemperatur [°C]":float(np.mean([state["temp"] for state in ground_states.values()])) if ground_states else np.nan,
                 "Geothermie_Speicherinhalt [kWh]":sum(max(0.0,state["temp"]-ground_components[ground_id].ground_min_temp_c)*state["thermal_capacity_kwh_per_k"] for ground_id,state in ground_states.items()),
                 "Geothermie_Bodennachfluss [kW]":sum(state["soil_recharge_kw"] for state in ground_states.values()),
                 "Geothermie_Regeneration_Luft [kW]":sum(state["regen_kw"] for state in ground_states.values()),
                 "Geothermie_Entzug [kW]":sum(state["extraction_kw"] for state in ground_states.values()),
                 "Bilanz_WP [kW]":wp_balance_error,"Bilanz_Bedarf [kW]":demand_balance_error,"Bilanz_Speicher [kWh]":storage_balance_error,
                 "Speicher_Ladung [kW]":storage_charge_total,"Speicher_Entladung [kW]":storage_discharge_total,"Speicher_Verluste [kWh]":storage_loss_total,
                 "Speicher_T [°C]":storage_temp,"Speicherinhalt [kWh]":stenergy,
                 "Speicher_T_oben [°C]":max((float(v["layers"][-1]) for v in stores.values()),default=np.nan),
                 "Speicher_T_unten [°C]":min((float(v["layers"][0]) for v in stores.values()),default=np.nan),
                 "Speicher_T_mittel [°C]":float(np.mean([np.mean(v["layers"]) for v in stores.values()])) if stores else np.nan,
                 "T_VL [°C]":network_temp if delivered else ret,"T_RL [°C]":ret,"Netz_Ruecklauf_Bypass [kg/s]":network_return_bypass if delivered else 0.0,
                "Datum":timestamp,"T_aussen [°C]":ta_a[i],"Solar":sol_a[i],"PV_Strahlung [W/m²]":sol_a[i],"PV_Strahlungsquelle":irradiance_source,
                "Standort_Breite [°]":self.site_latitude,"Standort_Länge [°]":self.site_longitude,
                "T_Quelle_Geothermie [°C]":geo_a[i],"T_Quelle_Wasser [°C]":water_a[i],"T_Ziel_Netz [°C]":target,"T_Rueck_Netz [°C]":ret}
            for wp_id,(wp_pi,wp_cop,wp_delivered) in wp_operation.items():
                row[f"{wp_id}_PI [%]"]=wp_pi
                row[f"{wp_id}_COP"] = wp_cop
                row[f"{wp_id}_Leistung [kW]"]=wp_delivered
                minimum_output,cycle_fraction=wp_cycle_details[wp_id]
                row[f"{wp_id}_P_min [kW]"]=minimum_output
                row[f"{wp_id}_Taktanteil [%]"]=cycle_fraction*100.0
            for ground_id,state in ground_states.items():
                row[f"{ground_id}_Bodentemperatur [°C]"]=state["temp"]
                row[f"{ground_id}_Speicherinhalt [kWh]"]=max(0.0,state["temp"]-ground_components[ground_id].ground_min_temp_c)*state["thermal_capacity_kwh_per_k"]
                row[f"{ground_id}_Bodennachfluss [kW]"]=state["soil_recharge_kw"]
                row[f"{ground_id}_Luftregeneration [kW]"]=state["regen_kw"]
                row[f"{ground_id}_Wärmeentzug [kW]"]=state["extraction_kw"]
            for _sid, _st in stores.items():
                for _layer_idx, _layer_temp in enumerate(_st["layers"], start=1):
                    row[f"{_sid}_T_Schicht_{_layer_idx:02d} [°C]"] = float(_layer_temp)
                row[f"{_sid}_T_oben [°C]"] = float(_st["layers"][-1])
                row[f"{_sid}_T_unten [°C]"] = float(_st["layers"][0])
                row[f"{_sid}_T_mittel [°C]"] = float(np.mean(_st["layers"]))
                row[f"{_sid}_Speicherinhalt [kWh]"] = float(_st["energy"])
            def flow_kg_s(q, delta_t):
                # Wasser-Näherung: Q[kW] = m[kg/s] * cp[kJ/(kg K)] * dT[K].
                dt=max(0.5,abs(float(delta_t)))
                return max(0.,float(q))/(4.186*dt)
            heating_dt=max(0.5,abs(float(target-ret)))
            for c in self.components:
                q=0.;t=np.nan;qr=0.;tr=np.nan
                if c.kind=="WP":
                    q,t,cp,src_id,src_temp_detail=wp_detail.get(c.id,(0.,np.nan,np.nan,None,geo_a[i]));qr=q-(q/cp if q>0 and np.isfinite(cp) else 0);tr=src_temp_detail
                elif c.kind=="Gas":q,t=gas_detail.get(c.id,(0.,c.t_max_out));qr=q;tr=ret
                elif c.kind=="PtH":q,t=pth_detail.get(c.id,(0.,c.t_max_out));qr=q;tr=ret
                elif c.kind=="Waermetauscher":
                    q,t=heat_exchanger_detail.get(c.id,(0.,c.t_max_out));qr=q/max(0.01,max(0.0,min(1.0,c.eta_pump)));tr=c.t_init
                elif c.kind=="Speicher":q=storage_discharge.get(c.id,0.0)+storage_charge.get(c.id,0.0);t=stores.get(c.id,{}).get("temp",np.nan);qr=q;tr=t
                elif c.kind=="Verbraucher":q=consumer_delivered.get(c.id,0.0);t=network_temp;qr=q;tr=ret
                elif c.kind=="Quelle":
                    q=source_extraction.get(c.id,0.0);t=source_temps.get(c.id,np.nan);qr=q;tr=t-5 if np.isfinite(t) else np.nan
                # VL/RL einer Wärmepumpe gehören zu unterschiedlichen Kreisen:
                # Senke/Kondensator: Heizleistung mit Netzspreizung (z. B. 55/35 °C).
                # Quelle/Verdampfer: Entzugsleistung mit vorläufig angenommener Quellspreizung von 5 K.
                # Bei Quelle Luft ist das ein hydraulischer Ersatzwert, kein Luftmassenstrom.
                if c.kind == "WP":
                    m_vl = flow_kg_s(q, heating_dt) if q > 0 else 0.0
                    m_rl = flow_kg_s(qr, 5.0) if qr > 0 else 0.0
                elif c.kind == "Quelle":
                    m_vl = flow_kg_s(q, 5.0) if q > 0 else 0.0
                    m_rl = flow_kg_s(qr, 5.0) if qr > 0 else 0.0
                else:
                    m_vl = flow_kg_s(q, heating_dt) if q > 0 else 0.0
                    m_rl = flow_kg_s(qr, heating_dt) if qr > 0 else 0.0
                row.update({f"{c.id}_VL_Q [kW]":q,f"{c.id}_VL_T [°C]":t,f"{c.id}_VL_m_dot [kg/s]":m_vl,
                            f"{c.id}_RL_Q [kW]":qr,f"{c.id}_RL_T [°C]":tr,f"{c.id}_RL_m_dot [kg/s]":m_rl})
            rows.append(row)
            # Port-/Knotenfluss wie im VBA: Ausgänge initialisieren, Verbindungen in bis zu fünf
            # Iterationen übertragen und mehrere eingehende Zustände temperaturgewichtet mischen.
            states={}
            def put(comp_id,port,q,t,m):
                comp=byid.get(comp_id)
                is_source_side=bool(comp and ((comp.kind=="WP" and "SRC" in str(port).upper()) or comp.kind=="Quelle"))
                dt_flow=5.0 if is_source_side else max(0.5,abs(float(target-ret)))
                m_calc=max(0.0,float(q))/(4.186*dt_flow) if q and float(q)>0 else 0.0
                states[(comp_id,port)]={"Q":max(0.0,float(q)),"T":float(t) if t is not None and np.isfinite(t) else np.nan,"m":m_calc}
            for c in equipment:
                outgoing=[x for x in active_links if _base(x.from_component,ids)==c.id]
                if c.kind=="Quelle":
                    qsrc=source_extraction.get(c.id,0.0);tsrc=source_temps.get(c.id,np.nan)
                    for link in outgoing:
                        if _medium(link.from_port)=="VL" and qsrc>0:put(c.id,link.from_port,qsrc,tsrc,c.m_dot_nom)
                elif c.kind=="WP" and c.id in wp_detail:
                    qwp,twpc,cp,src_id,src_t=wp_detail[c.id];qsrc=max(0.0,qwp-qwp/max(cp,1.01))
                    for link in outgoing:
                        port=link.from_port.upper()
                        if "SNK" in port and _medium(port)=="VL":put(c.id,link.from_port,qwp,twpc,c.m_dot_nom)
                        elif "SRC" in port and _medium(port)=="RL":put(c.id,link.from_port,qsrc,src_t-5,c.m_dot_nom)
                elif c.kind=="Speicher":
                    st=stores[c.id]
                    for link in outgoing:
                        port=link.from_port.upper()
                        if "RIGHT" in port and _medium(port)=="VL":put(c.id,link.from_port,delivered,network_temp,c.m_dot_nom)
                        elif "LEFT" in port and _medium(port)=="RL":put(c.id,link.from_port,delivered,ret,c.m_dot_nom)
                elif c.kind=="Verbraucher":
                    for link in outgoing:
                        if _medium(link.from_port)=="RL":put(c.id,link.from_port,delivered,ret,c.m_dot_nom)
                elif c.kind=="Gas" and c.id in gas_detail:
                    qg,tg=gas_detail[c.id]
                    for link in outgoing:
                        if _medium(link.from_port)=="VL":put(c.id,link.from_port,qg,tg,c.m_dot_nom)
                elif c.kind=="PtH" and c.id in pth_detail:
                    qp,tp=pth_detail[c.id]
                    for link in outgoing:
                        if _medium(link.from_port)=="VL":put(c.id,link.from_port,qp,tp,c.m_dot_nom)
                elif c.kind=="Pumpe":
                    # Inline-Pumpe: thermisch nahezu adiabatisch; Temperatur bleibt gleich.
                    # Die Durchflussrichtung folgt den gerichteten Verbindungen.
                    md=max(0.0,c.m_dot_nom)
                    for link in outgoing:
                        med=_medium(link.from_port) or "VL"
                        tport=target if med=="VL" else ret
                        qport=delivered if med=="VL" else delivered
                        put(c.id,link.from_port,qport,tport,md)
            for _iteration in range(5):
                incoming={}
                for link in active_links:
                    a=_base(link.from_component,ids);b=_base(link.to_component,ids);key=(a,link.from_port)
                    if key in states:incoming.setdefault((b,link.to_port),[]).append(states[key])
                changed=False
                for key,vals in incoming.items():
                    if len(vals)==1:mix=dict(vals[0])
                    else:
                        q=sum(v["Q"] for v in vals);m=sum(v["m"] for v in vals)
                        weights=[max(v["m"],0.0) for v in vals]
                        if sum(weights)>0 and all(np.isfinite(v["T"]) for v in vals):temp=sum(w*v["T"] for w,v in zip(weights,vals))/sum(weights)
                        else:temp=np.nan
                        mix={"Q":q,"T":temp,"m":m}
                    if states.get(key)!=mix:states[key]=mix;changed=True
                if not changed:break
            port_names={c.id:set() for c in self.components}
            for link in active_links:
                a=_base(link.from_component,ids);b=_base(link.to_component,ids)
                if a in port_names:port_names[a].add(link.from_port)
                if b in port_names:port_names[b].add(link.to_port)
            for c in self.components:
                names=sorted(port_names.get(c.id) or {"VL","RL"})
                for port in names:
                    v=states.get((c.id,port),{"Q":0.0,"T":np.nan,"m":0.0})
                    port_rows.append({"t":hour,"Komponente":c.id,"Port":port,"Q [kW]":v["Q"],"T [°C]":v["T"],"m [kg/s]":v["m"],"Vdot [m³/h]":v["m"]*3.6})
            # Druckverlust je aktivem thermischen Rohrabschnitt mit Wasserwerten bei mittlerer Temperatur.
            for link in active_links:
                if _medium(link.from_port)=="EL" or _medium(link.to_port)=="EL":
                    continue
                a=_base(link.from_component,ids);b=_base(link.to_component,ids)
                va=states.get((a,link.from_port),{});vb=states.get((b,link.to_port),{})
                ma=max(0.0,float(va.get("m",0.0) or 0.0));mb=max(0.0,float(vb.get("m",0.0) or 0.0))
                # Die Ports können im vereinfachten Solver noch unterschiedliche Schätzwerte liefern.
                mdot=(ma+mb)/2.0 if ma>0 and mb>0 else max(ma,mb)
                ta=va.get("T",np.nan);tb=vb.get("T",np.nan)
                valid_t=[float(x) for x in (ta,tb) if x is not None and np.isfinite(x)]
                tmean=float(np.mean(valid_t)) if valid_t else 20.0
                dp_pa,velocity,reynolds=pipe_pressure_loss(mdot,tmean,link.diameter_mm,link.roughness_mm,link.length_m)
                connection_rows.append({"t":hour,"Verbindung":link.id,"Von":link.from_component,"Port von":link.from_port,
                    "Nach":link.to_component,"Port nach":link.to_port,"Medium":"Wasser","Länge [m]":link.length_m,
                    "Innendurchmesser [mm]":link.diameter_mm,"Rauheit [mm]":link.roughness_mm,"T_mittel [°C]":tmean,
                    "m_dot [kg/s]":mdot,"Vdot [m³/h]":mdot*3.6,"v [m/s]":velocity,"Re [-]":reynolds,
                    "Druckverlust [Pa]":dp_pa,"Druckverlust [kPa]":dp_pa/1000.0})
            if progress and ((i+1)%24==0 or i+1==n):progress(i+1,n)
        self.results=pd.DataFrame(rows)
        self.port_results=pd.DataFrame(port_rows,columns=["t","Komponente","Port","Q [kW]","T [°C]","m [kg/s]","Vdot [m³/h]"])
        self.connection_results=pd.DataFrame(connection_rows,columns=["t","Verbindung","Von","Port von","Nach","Port nach","Medium","Länge [m]","Innendurchmesser [mm]","Rauheit [mm]","T_mittel [°C]","m_dot [kg/s]","Vdot [m³/h]","v [m/s]","Re [-]","Druckverlust [Pa]","Druckverlust [kPa]"])
        if not self.results.empty:
            mask=(self.results["Bedarf_gedeckt [kW]"]>0)&(self.results["T_VL [°C]"]+0.1<self.results["T_Ziel_Netz [°C]"])
            if mask.any():self.warnings.append(f"Erreichbare Vorlauftemperatur liegt in {int(mask.sum())} Stunden unter dem Netz-Sollwert.")
            if "Bilanz_WP [kW]" in self.results and self.results["Bilanz_WP [kW]"].abs().max()>1e-6:
                self.warnings.append("Wärmepumpen-Energiebilanz weist Abweichungen auf.")
            if "Bilanz_Speicher [kWh]" in self.results and self.results["Bilanz_Speicher [kWh]"].abs().max()>1e-5:
                self.warnings.append("Speicher-Energiebilanz weist Abweichungen auf; Schichtmodell prüfen.")
        return self.results
    def export(self,path):
        if self.results.empty:raise ValueError("Noch keine Ergebnisse vorhanden.")
        # Ergebnisse werden als CSV ausgegeben; Excel ist kein Projektformat.
        if str(path).lower().endswith('.csv'):
            self.results.to_csv(path,index=False,sep=';',decimal=',',encoding='utf-8-sig')
            if not self.connection_results.empty:
                cp=Path(path); self.connection_results.to_csv(cp.with_name(cp.stem+'_Rohrdruckverluste.csv'),index=False,sep=';',decimal=',',encoding='utf-8-sig')
                self.port_results.to_csv(cp.with_name(cp.stem+'_Portwerte.csv'),index=False,sep=';',decimal=',',encoding='utf-8-sig')
        else:
            base=Path(path); base.mkdir(parents=True,exist_ok=True)
            self.results.to_csv(base/'Ergebnisse.csv',index=False,sep=';',decimal=',',encoding='utf-8-sig')
            self.port_results.to_csv(base/'Portwerte.csv',index=False,sep=';',decimal=',',encoding='utf-8-sig')
            if not self.connection_results.empty:self.connection_results.to_csv(base/'Rohrdruckverluste.csv',index=False,sep=';',decimal=',',encoding='utf-8-sig')
            self.inputs.to_csv(base/'Zeitreihen.csv',index=False,sep=';',decimal=',',encoding='utf-8-sig')

class SimulationTab:
    def __init__(self,parent):
        self.configure_theme(parent)
        self.parent=parent;self.engine=SimulationEngine();self.cancel=threading.Event();self.pos={};self.selected=None;self.selected_connection=None;self.port_first=None;self.drag=None
        parent.rowconfigure(0,weight=0);parent.rowconfigure(1,weight=1);parent.columnconfigure(0,weight=0);parent.columnconfigure(1,weight=1)

        sidebar=tk.Frame(parent,bg="#080d16",width=190,highlightthickness=1,highlightbackground="#1d2a38")
        sidebar.grid(row=0,column=0,rowspan=2,sticky="ns")
        sidebar.grid_propagate(False)
        brand=tk.Frame(sidebar,bg="#080d16",height=82);brand.pack(fill="x",padx=14,pady=(12,18));brand.pack_propagate(False)
        logo_button=tk.Button(brand,text="COPernikus\n8760",bg="#080d16",fg="#eef5f7",activebackground="#080d16",activeforeground="#d99a55",bd=0,relief="flat",cursor="hand2",font=("Segoe UI",15,"bold"),justify="left",anchor="w")
        logo_button.pack(fill="x")
        tk.Label(brand,text="ENERGY SYSTEM SIMULATION",bg="#080d16",fg="#71818e",font=("Segoe UI",7,"bold")).pack(anchor="w",pady=(4,0))

        nav_items=[
            ("Dashboard","dashboard",0),("Modell","schema",1),("Komponenten","components",2),
            ("Simulation","simulation",3),("Ergebnisse","results",4),("Regelung","strategy",5),("Verbindungen","settings",6)
        ]
        self.nav_buttons={}

        main=tk.Frame(parent,bg=COPERNIKUS_COLORS["bg"]);main.grid(row=0,column=1,rowspan=2,sticky="nsew")
        main.rowconfigure(1,weight=0);main.rowconfigure(2,weight=1);main.rowconfigure(3,weight=0);main.columnconfigure(0,weight=1)

        header=tk.Frame(main,bg="#0b121d",height=72,highlightthickness=1,highlightbackground="#1d2a38")
        header.grid(row=0,column=0,sticky="ew")
        header.grid_propagate(False)
        tk.Label(header,text="Projektarbeitsfläche",bg="#0b121d",fg="#edf4f6",font=("Segoe UI",12,"bold")).pack(side="left",padx=(18,8),pady=14)

        bar=ttk.Frame(main,padding=(10,6));bar.grid(row=1,column=0,sticky="new")
        bar.configure(style="Header.TFrame")
        ttk.Button(bar,text="Simulation starten",style="Accent.TButton",command=self.run).pack(side="left",padx=(4,8))
        ttk.Button(bar,text="Modell prüfen",command=self.show_validation_report).pack(side="left",padx=2)
        ttk.Button(bar,text="Abbrechen",command=lambda:self.cancel.set()).pack(side="left",padx=2)
        self.file_label=ttk.Label(bar,text="Neues Python-Projekt");self.file_label.pack(side="left",padx=8)
        self.progress=ttk.Progressbar(bar,length=150,maximum=100);self.progress.pack(side="right",padx=4)
        self.nb=ttk.Notebook(main);self.nb.grid(row=2,column=0,sticky="nsew",padx=10,pady=(4,8))
        self.dash=ttk.Frame(self.nb);self.schema=ttk.Frame(self.nb);self.comptab=ttk.Frame(self.nb);self.conntab=ttk.Frame(self.nb);self.restab=ttk.Frame(self.nb);self.porttab=ttk.Frame(self.nb);self.strategy_tab=ttk.Frame(self.nb)
        for f,t in [(self.dash,"Dashboard"),(self.schema,"Schema"),(self.comptab,"Komponenten"),(self.conntab,"Verbindungen"),(self.strategy_tab,"Regelung"),(self.restab,"Ergebnisse"),(self.porttab,"Portwerte")]:self.nb.add(f,text=t)
        self._build_dashboard();self._build_schema();self._build_tables();self._build_port_table();self._build_strategy_tab()
        self.status=ttk.Label(main,text="  Komponenten im Schema anlegen und bei Bedarf Zeitreihen importieren.",padding=7,anchor="w");self.status.grid(row=3,column=0,sticky="ew")

        frame_by_key={"dashboard":self.dash,"schema":self.schema,"components":self.comptab,"simulation":self.dash,"results":self.restab,"strategy":self.strategy_tab,"settings":self.conntab}
        def select_nav(key):
            for nav_key,button in self.nav_buttons.items():
                active=nav_key==key
                button.configure(bg="#1a2633" if active else "#080d16",fg="#d99a55" if active else "#9aa8b3",highlightthickness=1 if active else 0,highlightbackground="#d99a55")
            self.nb.select(frame_by_key[key])

        icons={"dashboard":"▦","schema":"⌘","components":"◫","simulation":"▷","results":"◈","strategy":"≋","settings":"⌁"}
        nav_container=tk.Frame(sidebar,bg="#080d16");nav_container.pack(fill="x")
        self.nav_buttons={}
        for label,key,_index in nav_items:
            button=tk.Button(nav_container,text=f"  {icons[key]}   {label}",anchor="w",bd=0,relief="flat",cursor="hand2",bg="#080d16",fg="#9aa8b3",activebackground="#1a2633",activeforeground="#d99a55",font=("Segoe UI",10),padx=12,pady=9,command=lambda k=key:select_nav(k))
            button.pack(fill="x",padx=8,pady=2);self.nav_buttons[key]=button
        tk.Label(sidebar,text="SYSTEM",bg="#080d16",fg="#52616d",font=("Segoe UI",7,"bold")).pack(anchor="w",padx=20,pady=(18,4))
        tk.Label(sidebar,text="●  Modell gültig",bg="#080d16",fg="#74a18a",font=("Segoe UI",8)).pack(anchor="w",padx=20,pady=5)
        tk.Label(sidebar,text="8760 h",bg="#080d16",fg="#91a1ad",font=("Segoe UI",8)).pack(anchor="w",padx=20,pady=2)
        project_menu=tk.Menu(brand,tearoff=0,bg="#111a26",fg="#e8eff4",activebackground="#d99a55",activeforeground="#0b121d",borderwidth=0)
        project_menu.add_command(label="Neues Projekt",command=self.new_project)
        project_menu.add_command(label="Projekt öffnen…",command=self.open_project)
        project_menu.add_command(label="Projekt speichern…",command=self.save_project)
        project_menu.add_separator()
        project_menu.add_command(label="Lastgang / Temperaturen importieren…",command=self.import_timeseries)
        project_menu.add_command(label="Ergebnisse exportieren…",command=self.export)
        def open_project_menu(event=None):
            project_menu.tk_popup(logo_button.winfo_rootx(),logo_button.winfo_rooty()+logo_button.winfo_height())
        logo_button.configure(command=open_project_menu)
        select_nav("dashboard")

    def configure_toplevel(self, window):
        c=COPERNIKUS_COLORS
        window.configure(bg=c["bg"])
        style=ttk.Style(window)
        style.configure("Dialog.TFrame", background=c["bg"])
        style.configure("Dialog.TLabel", background=c["bg"], foreground=c["text"])
        style.configure("Dialog.TButton", background=c["panel_alt"], foreground=c["text"], bordercolor=c["line"], padding=(10,6))
        style.map("Dialog.TButton", background=[("active",c["copper"]),("pressed",c["amber"])], foreground=[("active","#ffffff")])

    def configure_theme(self,parent):
        c=COPERNIKUS_COLORS
        style=ttk.Style(parent)
        try: style.theme_use("clam")
        except Exception: pass
        style.configure(".", background=c["bg"], foreground=c["text"], fieldbackground=c["panel"], bordercolor=c["line"], lightcolor=c["panel"], darkcolor=c["bg"])
        style.configure("TFrame", background=c["bg"])
        style.configure("Header.TFrame", background="#0b121d")
        style.configure("TLabel", background=c["bg"], foreground=c["text"])
        style.configure("TLabelframe", background=c["bg"], foreground=c["text"], bordercolor=c["line"])
        style.configure("TLabelframe.Label", background=c["bg"], foreground=c["amber"])
        style.configure("TButton", background=c["panel_alt"], foreground=c["text"], bordercolor=c["line"], padding=(10,6))
        style.configure("Accent.TButton", background=c["copper"], foreground="#fffaf3", bordercolor=c["amber"], padding=(14,8), font=("Segoe UI",10,"bold"))
        style.map("Accent.TButton", background=[("active",c["amber"]),("pressed",c["copper"])], foreground=[("active","#ffffff")])
        style.map("TButton", background=[("active",c["copper"]),("pressed",c["amber"])], foreground=[("active","#ffffff")])
        style.configure("TNotebook", background=c["bg"], borderwidth=0)
        style.layout("TNotebook.Tab", [])
        style.layout("Hidden.TNotebook.Tab", [])
        style.configure("TNotebook.Tab", background=c["panel"], foreground=c["muted"], padding=(12,7), bordercolor=c["line"])
        style.map("TNotebook.Tab", background=[("selected",c["panel_alt"]),("active",c["line"])], foreground=[("selected",c["amber"]),("active","#ffffff")])
        style.configure("Treeview", background=c["field"], foreground=c["text"], fieldbackground=c["field"], bordercolor=c["line"], rowheight=24)
        style.configure("Treeview.Heading", background=c["panel_alt"], foreground=c["amber"], bordercolor=c["line"], relief="flat", padding=(6,4))
        style.map("Treeview", background=[("selected",c["copper"])], foreground=[("selected","#ffffff")])
        style.configure("TEntry", fieldbackground=c["field"], foreground=c["text"], insertcolor=c["text"], bordercolor=c["line"])
        style.configure("TCombobox", fieldbackground=c["field"], foreground=c["text"], background=c["panel_alt"], arrowcolor=c["text"], bordercolor=c["line"])
        style.map("TCombobox", fieldbackground=[("readonly",c["field"])], foreground=[("readonly",c["text"])], selectbackground=[("readonly",c["field"])], selectforeground=[("readonly",c["text"])])
        parent.option_add("*TCombobox*Listbox.background", c["field"])
        parent.option_add("*TCombobox*Listbox.foreground", c["text"])
        parent.option_add("*TCombobox*Listbox.selectBackground", c["copper"])
        parent.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        style.configure("Horizontal.TScrollbar", background=c["panel_alt"], troughcolor=c["bg"], arrowcolor=c["muted"], bordercolor=c["line"])
        style.configure("Vertical.TScrollbar", background=c["panel_alt"], troughcolor=c["bg"], arrowcolor=c["muted"], bordercolor=c["line"])
        style.map("Horizontal.TScrollbar", background=[("active",c["line"])])
        style.map("Vertical.TScrollbar", background=[("active",c["line"])])
        style.configure("TProgressbar", background=c["amber"], troughcolor=c["panel"], bordercolor=c["line"])

    def _build_dashboard(self):
        ctl=tk.Frame(self.dash,bg=COPERNIKUS_COLORS["bg"]);ctl.pack(fill="x",padx=8,pady=(2,6))
        tk.Label(ctl,text="Projektzeiträume",bg=COPERNIKUS_COLORS["bg"],fg=COPERNIKUS_COLORS["muted"],font=("Segoe UI",9,"bold")).pack(side="left",padx=(4,10))
        tk.Label(ctl,text="Startstunde",bg=COPERNIKUS_COLORS["bg"],fg=COPERNIKUS_COLORS["text"],font=("Segoe UI",9)).pack(side="left")
        self.start=tk.StringVar(value="1");ttk.Entry(ctl,textvariable=self.start,width=8).pack(side="left",padx=3)
        tk.Label(ctl,text="Zeitraum [h]",bg=COPERNIKUS_COLORS["bg"],fg=COPERNIKUS_COLORS["text"],font=("Segoe UI",9)).pack(side="left",padx=(8,0));self.hours=tk.StringVar(value="8760");ttk.Entry(ctl,textvariable=self.hours,width=8).pack(side="left",padx=3)
        self.site_text=tk.StringVar(value=f"PV-Standort: {self.engine.site_latitude:.3f}° N, {self.engine.site_longitude:.3f}° E")
        ttk.Label(ctl,textvariable=self.site_text).pack(side="left",padx=(8,2))
        ttk.Button(ctl,text="Standort auf Karte…",command=self.choose_pv_site).pack(side="left",padx=3)
        ttk.Button(ctl,text="Plots aktualisieren",command=self.plot).pack(side="left",padx=6)
        kpi_frame=tk.Frame(self.dash,bg=COPERNIKUS_COLORS["bg"]);kpi_frame.pack(fill="x",padx=8,pady=(2,8))
        self.kpi_values={}
        kpis=[("wärmebedarf","Wärmebedarf","– kWh","#d99a55"),("energieversorgung","Wärmeversorgung","– kWh","#69a9c5"),("erneuerbar","Erneuerbarer Anteil","– %","#74a18a"),("leistung","Gesamtleistung","– kW","#d99a55"),("co2","CO₂-Emissionen","– t/a","#69a9c5")]
        for index,(key,title,value,color) in enumerate(kpis):
            card=tk.Frame(kpi_frame,bg=COPERNIKUS_COLORS["panel"],highlightthickness=1,highlightbackground=COPERNIKUS_COLORS["line"])
            card.pack(side="left",expand=True,fill="both",padx=(0 if index==0 else 5,0 if index==4 else 5))
            tk.Frame(card,bg=color,width=3).pack(side="left",fill="y",padx=(0,10))
            content=tk.Frame(card,bg=COPERNIKUS_COLORS["panel"]);content.pack(side="left",fill="both",expand=True,pady=8)
            tk.Label(content,text=title,bg=COPERNIKUS_COLORS["panel"],fg=COPERNIKUS_COLORS["muted"],font=("Segoe UI",8,"bold")).pack(anchor="w")
            value_label=tk.Label(content,text=value,bg=COPERNIKUS_COLORS["panel"],fg=COPERNIKUS_COLORS["text"],font=("Segoe UI",14,"bold"));value_label.pack(anchor="w",pady=(2,0))
            self.kpi_values[key]=value_label
        chart_area=ttk.Frame(self.dash);chart_area.pack(fill="both",expand=True,padx=8)
        viewport=tk.Canvas(chart_area,bg=COPERNIKUS_COLORS["bg"],highlightthickness=0)
        scrollbar=ttk.Scrollbar(chart_area,orient="vertical",command=viewport.yview)
        viewport.configure(yscrollcommand=scrollbar.set)
        viewport.pack(side="left",fill="both",expand=True);scrollbar.pack(side="right",fill="y")
        chart_frame=ttk.Frame(viewport);chart_window=viewport.create_window((0,0),window=chart_frame,anchor="nw")
        self.fig=Figure(figsize=(13,18),dpi=90,constrained_layout=True);self.axes=self.fig.subplots(5,2)
        self.fc=FigureCanvasTkAgg(self.fig,master=chart_frame);self.fc.get_tk_widget().pack(fill="both",expand=True)
        chart_frame.bind("<Configure>",lambda event:viewport.configure(scrollregion=viewport.bbox("all")))
        viewport.bind("<Configure>",lambda event:viewport.itemconfigure(chart_window,width=event.width))
        def scroll_charts(event):
            viewport.yview_scroll(-max(1,abs(event.delta)//120) if event.delta>0 else max(1,abs(event.delta)//120),"units")
            return "break"
        self.fc.get_tk_widget().bind("<MouseWheel>",scroll_charts,add="+")
        tb=NavigationToolbar2Tk(self.fc,self.dash,pack_toolbar=False);tb.update();tb.pack(side="bottom",fill="x")
    def choose_pv_site(self):
        win=tk.Toplevel(self.parent);win.title("PV-Standort auswählen");self.configure_toplevel(win)
        win.geometry("900x640");win.transient(self.parent)
        latitude_var=tk.StringVar(value=f"{self.engine.site_latitude:.5f}")
        longitude_var=tk.StringVar(value=f"{self.engine.site_longitude:.5f}")
        status=tk.StringVar(value="GeoBasiskarte wird geladen …")
        ttk.Label(win,textvariable=status).pack(anchor="w",padx=10,pady=6)
        map_widget=TkinterMapView(win,width=880,height=530,corner_radius=0)
        map_widget.pack(fill="both",expand=True,padx=10)
        def request_tile(_server,zoom,x,y):
            response=requests.get(geobasis_tile_url(zoom,x,y),headers={"User-Agent":map_widget.user_agent},timeout=8)
            response.raise_for_status()
            return io.BytesIO(response.content)
        map_widget.request_image_from_server=request_tile
        geobasis_tiles="https://sgx.geodatenzentrum.de/wmts_basemapde/tile/1.0.0/de_basemapde_web_raster_farbe/default/GLOBAL_WEBMERCATOR/{z}/{y}/{x}.png"
        map_widget.set_tile_server(geobasis_tiles,max_zoom=18)
        map_widget.set_position(self.engine.site_latitude,self.engine.site_longitude)
        map_widget.set_zoom(9)
        map_widget.set_marker(self.engine.site_latitude,self.engine.site_longitude,text="PV-Standort")
        def select_location(position):
            latitude,longitude=position
            latitude_var.set(f"{latitude:.5f}");longitude_var.set(f"{longitude:.5f}")
            map_widget.delete_all_marker()
            map_widget.set_marker(latitude,longitude,text="PV-Standort")
        map_widget.add_left_click_map_command(select_location)
        def check_connection():
            try:
                response=requests.get(geobasis_tile_url(9,275,171),timeout=8)
                response.raise_for_status()
                message="© GeoBasis-DE / BKG · CC BY 4.0"
            except requests.RequestException:
                message="GeoBasiskarte nicht erreichbar. Koordinaten können unten manuell eingegeben werden."
            try:win.after(0,lambda:status.set(message))
            except (RuntimeError,tk.TclError):pass
        threading.Thread(target=check_connection,daemon=True).start()
        footer=ttk.Frame(win,padding=8);footer.pack(fill="x")
        ttk.Label(footer,text="Breite °").pack(side="left")
        ttk.Entry(footer,textvariable=latitude_var,width=11).pack(side="left",padx=4)
        ttk.Label(footer,text="Länge °").pack(side="left")
        ttk.Entry(footer,textvariable=longitude_var,width=11).pack(side="left",padx=4)
        def save_location():
            try:
                latitude=float(latitude_var.get().strip().replace(",","."));longitude=float(longitude_var.get().strip().replace(",","."))
                if not math.isfinite(latitude) or not math.isfinite(longitude) or not -90<=latitude<=90 or not -180<=longitude<=180:raise ValueError
            except (TypeError,ValueError):
                messagebox.showerror("PV-Standort","Breite muss zwischen -90 und 90°, Länge zwischen -180 und 180° liegen.",parent=win);return
            self.engine.site_latitude=latitude
            self.engine.site_longitude=longitude
            self.engine.results=pd.DataFrame();self.engine.port_results=pd.DataFrame();self.engine.connection_results=pd.DataFrame()
            self.site_text.set(f"PV-Standort: {self.engine.site_latitude:.3f}° N, {self.engine.site_longitude:.3f}° E")
            win.destroy()
        ttk.Button(footer,text="Standort übernehmen",command=save_location).pack(side="right",padx=(6,0))
        ttk.Button(footer,text="Abbrechen",command=win.destroy).pack(side="right")
    def _build_schema(self):
        side=ttk.Frame(self.schema,padding=5);side.pack(side="left",fill="y")
        ttk.Label(side,text="Komponententyp").pack(anchor="w");self.new_type=tk.StringVar(value="WP")
        ttk.Combobox(side,textvariable=self.new_type,state="readonly",values=["Quelle Luft","Quelle Geothermie","Quelle Solarthermie","WP","Speicher","Wärmetauscher","Verbraucher","Pumpe","Gas","PtH","PV-Anlage","Batteriespeicher","Stromverbraucher","Netz","Knoten"],width=20).pack(anchor="w",pady=3)
        ttk.Button(side,text="Komponente hinzufügen",command=self.add_component).pack(fill="x",pady=3)
        ttk.Button(side,text="Ausgewählte löschen",command=self.delete_component).pack(fill="x",pady=3)
        ttk.Button(side,text="Verbindung einzeln löschen",command=self.delete_connection).pack(fill="x",pady=3)
        ttk.Button(side,text="Verbindungen löschen",command=self.clear_connections).pack(fill="x",pady=3)
        ttk.Label(side,text="Komponenten ziehen und Ports anklicken, um zu verbinden.\nWP/Speicher: vier Anschlüsse; Pumpe: ein Eingang und ein Ausgang; Quelle/Verbraucher: genau ein VL und ein RL.",wraplength=190,justify="left").pack(anchor="w",pady=8)
        canvas_frame=ttk.Frame(self.schema);canvas_frame.pack(side="left",fill="both",expand=True)
        self.cv=tk.Canvas(canvas_frame,bg="#17202a",highlightthickness=1,highlightbackground="#354453",xscrollincrement=25,yscrollincrement=25)
        self.hscroll=ttk.Scrollbar(canvas_frame,orient="horizontal",command=self.cv.xview)
        self.vscroll=ttk.Scrollbar(canvas_frame,orient="vertical",command=self.cv.yview)
        self.cv.configure(xscrollcommand=self.hscroll.set,yscrollcommand=self.vscroll.set,bg="#17202a")
        self.cv.grid(row=0,column=0,sticky="nsew");self.vscroll.grid(row=0,column=1,sticky="ns");self.hscroll.grid(row=1,column=0,sticky="ew")
        canvas_frame.rowconfigure(0,weight=1);canvas_frame.columnconfigure(0,weight=1)
        self.cv.bind("<Button-1>",self.click);self.cv.bind("<Double-Button-1>",self.edit_component_from_schema)
        self.cv.bind("<Delete>",self.delete_connection)
        self.cv.bind("<B1-Motion>",self.motion);self.cv.bind("<ButtonRelease-1>",lambda e:setattr(self,"drag",None))
        self.cv.bind("<ButtonPress-2>",self._pan_start);self.cv.bind("<B2-Motion>",self._pan_move)
        self.cv.bind("<Shift-ButtonPress-1>",self._pan_start);self.cv.bind("<Shift-B1-Motion>",self._pan_move)
        self.cv.bind("<Configure>",lambda e:self.draw())
    def _build_tables(self):
        self.ct=ttk.Treeview(self.comptab,columns=("ID","Typ","Aktiv","Prio","P_max_out","m_dot_nom","T_max_out","T_min_in","Groesse","T_init","k_loss","Schichten","dp_nom_kpa","eta_pump","Lastgang","SOC"),show="headings")
        headings={"Groesse":"Größe [m³/kWh]","P_max_out":"P_max [kW]","m_dot_nom":"m_dot [kg/s]","T_max_out":"T_max [°C]","T_min_in":"T_min [°C]","T_init":"T_init [°C]","k_loss":"Verlust [kW/K]","Schichten":"Schichten","dp_nom_kpa":"Δp [kPa]","eta_pump":"η Pumpe","SOC":"Batterie SOC [%]"}
        for c in self.ct["columns"]:
            self.ct.heading(c,text=headings.get(c,c))
            self.ct.column(c,width=100,stretch=False)
        self.ct.column("ID",width=150);self.ct.column("Groesse",width=115)
        self.ct.pack(fill="both",expand=True,padx=5,pady=5);self.ct.bind("<Double-1>",lambda e:self.edit_component())
        ttk.Button(self.comptab,text="Ausgewählte Komponente bearbeiten",command=self.edit_component).pack(anchor="w",padx=5,pady=4)
        ttk.Button(self.comptab,text="Fahrkurve anzeigen",command=self.show_selected_consumer_curve).pack(anchor="w",padx=5,pady=(0,4))
        self.vt=ttk.Treeview(self.conntab,columns=("ID","Von","Port von","Nach","Port nach","Aktiv","Länge [m]","D innen [mm]","Rauheit [mm]"),show="headings")
        for c,w in zip(self.vt["columns"],[65,145,105,145,105,55,85,95,90]):self.vt.heading(c,text=c);self.vt.column(c,width=w,stretch=False)
        self.vt.pack(fill="both",expand=True,padx=5,pady=5)
        self.vt.bind("<Double-1>",lambda e:self.edit_connection())
        b=ttk.Frame(self.conntab);b.pack(fill="x",padx=5,pady=4);ttk.Button(b,text="Rohrparameter bearbeiten…",command=self.edit_connection).pack(side="left");ttk.Button(b,text="Verbindung löschen",command=self.delete_connection).pack(side="left",padx=5);ttk.Button(b,text="Aktiv/Inaktiv",command=self.toggle_connection).pack(side="left",padx=5)
        ttk.Label(self.conntab,text="Druckverlust nach Darcy-Weisbach; Wasser als Medium. Länge, Innendurchmesser und absolute Rauheit je Verbindung einstellen. Startwerte sind Annahmen.").pack(anchor="w",padx=6,pady=3)
        self.summary=ttk.Label(self.restab,text="Noch keine Ergebnisse",anchor="w");self.summary.pack(fill="x",padx=5,pady=5)
        self.rt=ttk.Treeview(self.restab,show="headings");self.rt.pack(fill="both",expand=True,padx=5,pady=5)
    def _build_port_table(self):
        bar=ttk.Frame(self.porttab,padding=5);bar.pack(fill="x")
        ttk.Label(bar,text="Stunde t:").pack(side="left");self.port_hour=tk.StringVar(value="1");ttk.Entry(bar,textvariable=self.port_hour,width=9).pack(side="left",padx=4)
        ttk.Button(bar,text="Portwerte anzeigen",command=self.fill_ports).pack(side="left",padx=4)
        ttk.Label(bar,text="Spalten: Stunde, Komponente, Port, Q, T, m und Volumenstrom").pack(side="left",padx=10)
        self.pt=ttk.Treeview(self.porttab,columns=("t","Komponente","Port","Q [kW]","T [°C]","m [kg/s]","Vdot [m³/h]"),show="headings")
        for c,w in zip(self.pt["columns"],[70,180,90,105,105,105,120]):self.pt.heading(c,text=c);self.pt.column(c,width=w,stretch=False)
        self.pt.pack(fill="both",expand=True,padx=5,pady=5)
    def fill_ports(self):
        if self.engine.port_results.empty:return
        try:t=int(float(self.port_hour.get()))
        except Exception:t=1
        df=self.engine.port_results[self.engine.port_results["t"]==t]
        self.pt.delete(*self.pt.get_children())
        for _,r in df.iterrows():self.pt.insert("","end",values=(r["t"],r["Komponente"],r["Port"],"" if pd.isna(r["Q [kW]"]) else round(float(r["Q [kW]"],),3),"" if pd.isna(r["T [°C]"]) else round(float(r["T [°C]"]),3),"" if pd.isna(r["m [kg/s]"]) else round(float(r["m [kg/s]"]),3),round(float(r.get("Vdot [m³/h]",0) or 0),3)))
    def new_project(self):
        if self.engine.components or len(self.engine.inputs):
            if not messagebox.askyesno("Neues Projekt","Aktuelles Projekt verwerfen und neu beginnen?"): return
        self.engine.new_project(); self.pos={}; self.selected=None; self.port_first=None
        self.site_text.set(f"PV-Standort: {self.engine.site_latitude:.3f}° N, {self.engine.site_longitude:.3f}° E")
        self._populate(); self.draw(); self.plot(); self.file_label.configure(text="Neues Python-Projekt")
        self.status.configure(text="Leeres Projekt. Komponenten anlegen und optional Zeitreihen importieren.")
    def import_timeseries(self):
        p=filedialog.askopenfilename(title="Nur Zeitreihen importieren",initialdir=str(INPUT_DIR),filetypes=[("Zeitreihen","*.csv *.xlsx *.xlsm *.xls"),("CSV","*.csv"),("Excel-Zeitreihe","*.xlsx *.xlsm *.xls")])
        if not p:return
        try:
            sheet=None
            if Path(p).suffix.lower() in {'.xlsx','.xlsm','.xls'}:
                xl=pd.ExcelFile(p)
                if len(xl.sheet_names)>1:
                    sheet=simpledialog.askstring("Zeitreihenblatt auswählen","Blattname (es werden ausschließlich Daten dieses Blatts importiert):\n"+", ".join(xl.sheet_names),initialvalue=xl.sheet_names[0],parent=self.parent)
                    if not sheet:return
                else: sheet=xl.sheet_names[0]
            cols=self.engine.import_timeseries(p,sheet)
            self.file_label.configure(text=f"Zeitreihen: {Path(p).name}")
            self.status.configure(text=f"{len(self.engine.inputs)} Zeitpunkte importiert; Anlagenkonfiguration blieb unverändert.")
            self.plot()
            messagebox.showinfo("Zeitreihen importiert","Importierte Spalten: "+", ".join(map(str,cols)))
        except Exception as e:messagebox.showerror("Zeitreihenimport fehlgeschlagen",str(e))
    def import_cop(self):
        p=filedialog.askopenfilename(title="Nur COP-Kennfeld importieren",initialdir=str(INPUT_DIR),filetypes=[("Kennfeld","*.csv *.xlsx *.xlsm *.xls")])
        if not p:return
        try:
            sheet=None
            if Path(p).suffix.lower() in {'.xlsx','.xlsm','.xls'}:
                xl=pd.ExcelFile(p)
                if len(xl.sheet_names)>1:
                    sheet=simpledialog.askstring("COP-Blatt auswählen","Blattname: "+", ".join(xl.sheet_names),initialvalue=xl.sheet_names[0],parent=self.parent)
                    if not sheet:return
                else:sheet=xl.sheet_names[0]
            self.engine.import_cop_curve(p,sheet)
            self.status.configure(text=f"COP-Kennfeld geladen: {len(self.engine.cop_df)} Stützpunkte.")
            messagebox.showinfo("COP-Kennfeld",f"{len(self.engine.cop_df)} COP-Stützpunkte übernommen.")
        except Exception as e:messagebox.showerror("COP-Import fehlgeschlagen",str(e))
    def save_project(self):
        p=filedialog.asksaveasfilename(title="Python-Projekt speichern",initialdir=str(OUTPUT_DIR),defaultextension=".wsp.json",initialfile="Waermesimulation.wsp.json",filetypes=[("Wärmesimulation-Projekt","*.wsp.json"),("JSON","*.json")])
        if not p:return
        try:
            self.engine.save_project(p,self.pos);self.file_label.configure(text=Path(p).name);self.status.configure(text=f"Python-Projekt gespeichert: {Path(p).name}")
        except Exception as e:messagebox.showerror("Speichern fehlgeschlagen",str(e))
    def open_project(self):
        p=filedialog.askopenfilename(title="Python-Projekt öffnen",initialdir=str(INPUT_DIR),filetypes=[("Wärmesimulation-Projekt","*.wsp.json *.json"),("JSON","*.json")])
        if not p:return
        try:
            self.engine.load_project(p)
            self.site_text.set(f"PV-Standort: {self.engine.site_latitude:.3f}° N, {self.engine.site_longitude:.3f}° E")
            self.pos={k:tuple(v) for k,v in self.engine.positions.items()}
            self._populate()
            ids=[c.id for c in self.engine.components]
            for i,c in enumerate(self.engine.components): self.pos.setdefault(c.id,(60+(i%5)*145,65+(i//5)*105))
            self.draw();self.plot();self.file_label.configure(text=Path(p).name)
            self.status.configure(text=f"Python-Projekt geladen: {len(self.engine.inputs)} Zeitpunkte, {len(self.engine.components)} Komponenten, {len(self.engine.connections)} Verbindungen.")
        except Exception as e:messagebox.showerror("Projekt konnte nicht geöffnet werden",str(e))
    def _populate(self):
        self.ct.delete(*self.ct.get_children())
        for c in self.engine.components:
            size = (f"{c.volume:g} m³" if c.kind=="Speicher" else
                    f"{c.capacity_kwh:g} kWh" if c.kind=="Batterie" else
                    f"{c.p_max_out:g} kWp" if c.kind=="PV" else
                    f"{c.p_max_out:g} kW" if c.kind in {"Quelle","WP","Gas","PtH","Verbraucher","Stromverbraucher"} else "—")
            self.ct.insert("","end",iid=c.id,values=(c.id,c.typ,"Ja" if c.aktiv else "Nein",c.prio,c.p_max_out,c.m_dot_nom,c.t_max_out,c.t_min_in,size,c.t_init,c.k_loss,c.storage_layers,c.dp_nom_kpa,c.eta_pump,c.lastgang,c.soc_init_pct if c.kind=="Batterie" else "—"))
        self.vt.delete(*self.vt.get_children())
        for c in self.engine.connections:self.vt.insert("","end",iid=c.id,values=(c.id,c.from_component,c.from_port,c.to_component,c.to_port,"Ja" if c.active else "Nein",c.length_m,c.diameter_mm,c.roughness_mm))
        self._refresh_strategy_tree()
    def _positions(self):
        self.pos={};ids=[c.id for c in self.engine.components]
        for name,(col,row,label) in self.engine.positions.items():
            base=_base(label,ids)
            if base in ids:self.pos[name]=(60+col*105,50+row*75)
        for i,c in enumerate(self.engine.components):
            if not any(_base(k,ids)==c.id for k in self.pos):self.pos[c.id]=(60+(i%5)*145,65+(i//5)*105)
    def draw(self):
        """Zeichnet Komponenten mit kleinen VL/RL-Portlabels und rechtwinklig gerouteten Leitungen."""
        if not hasattr(self, "cv"):
            return
        self.cv.delete("all")
        ids = [c.id for c in self.engine.components]
        # Weltkoordinaten bleiben groß genug, damit die Anlage per Scrollbar/Pan
        # verschoben und über den sichtbaren Rand hinaus erweitert werden kann.
        max_x=max([p[0] for p in self.pos.values()] or [500]); max_y=max([p[1] for p in self.pos.values()] or [400])
        width=max(1800, max_x+350, self.cv.winfo_width())
        height=max(1200, max_y+300, self.cv.winfo_height())
        self.cv.configure(scrollregion=(0,0,width,height))
        self._arrowheads = []

        # Hintergrundraster
        for x in range(15, width, 25):
            self.cv.create_line(x, 0, x, height, fill="#354453", width=1, tags=("grid",))
        for y in range(15, height, 25):
            self.cv.create_line(0, y, width, y, fill="#354453", width=1, tags=("grid",))

        def position(name):
            if name in self.pos:
                return self.pos[name]
            base = _base(name, ids)
            return next((p for k, p in self.pos.items() if _base(k, ids) == base), None)

        def side_for(port, default):
            p = _s(port).upper()
            if p in {"EL", "EL_IN", "EL_OUT", "STROM", "STROM_IN", "STROM_OUT"}: return "C"
            if p.startswith(("BRANCH_", "B_", "BOTTOM_")): return "B"
            if p in {"IN", "INLET", "EIN", "EINGANG"} or p.startswith(("SRC_", "LEFT_")):
                return "L"
            if p in {"OUT", "OUTLET", "AUS", "AUSGANG"} or p.startswith(("SNK_", "RIGHT_")):
                return "R"
            return default

        def port_xy(name, port, role):
            pos = position(name)
            if pos is None:
                return None
            x, y = pos
            base = _base(name, ids)
            component = next((cc for cc in self.engine.components if cc.id == base), None)
            side = side_for(port, "R" if role == "from" else "L")
            if component and component.kind == "Knoten":
                # Alle Medien enden exakt im Sammelpunkt des Knotens.
                return (x + 50, y + 25)
            if _medium(port) == "EL":
                return (x + 50, y - 12)
            # Quelle und Verbraucher besitzen genau zwei Ports insgesamt: einen VL und einen RL.
            # Quelle: beide Ports rechts; Verbraucher: beide Ports links.
            if component and component.kind == "Quelle": side = "R"
            if component and component.kind == "Verbraucher": side = "L"
            if component and component.kind in {"Gas", "PtH"}: side = "R"
            if component and component.kind == "Pumpe":
                return (x if side == "L" else x + 100, y + 23)
            medium = _medium(port) or "VL"
            py = y + (13 if medium == "VL" else 34)
            return (x if side == "L" else x + 100, py)

        # Leitungen zuerst zeichnen, damit sie unter den Komponenten liegen.
        active = []
        for conn in self.engine.connections:
            if not conn.active: continue
            ca0=next((cc for cc in self.engine.components if cc.id==_base(conn.from_component,ids)),None)
            cb0=next((cc for cc in self.engine.components if cc.id==_base(conn.to_component,ids)),None)
            active.append(conn)
        self._routed_segments = []
        for idx, conn in enumerate(active):
            a = port_xy(conn.from_component, conn.from_port, "from")
            b = port_xy(conn.to_component, conn.to_port, "to")
            if not a or not b:
                continue
            x1, y1 = a
            x2, y2 = b
            medium = _medium(conn.from_port) or _medium(conn.to_port) or "VL"
            # NODE_* ist ein Sammelport: seine Farbe folgt dem VL/RL/EL-Port am Gegenende.
            ca=next((cc for cc in self.engine.components if cc.id==_base(conn.from_component,ids)),None)
            cb=next((cc for cc in self.engine.components if cc.id==_base(conn.to_component,ids)),None)
            if ca and ca.kind=="Knoten" and str(conn.from_port).upper().startswith("NODE_"):
                medium=_medium(conn.to_port) or ("EL" if "EL" in str(conn.to_port).upper() else medium)
            elif cb and cb.kind=="Knoten" and str(conn.to_port).upper().startswith("NODE_"):
                medium=_medium(conn.from_port) or ("EL" if "EL" in str(conn.from_port).upper() else medium)
            elif _medium(conn.from_port) is None and _medium(conn.to_port) is not None: medium=_medium(conn.to_port)
            elif _medium(conn.to_port) is None and _medium(conn.from_port) is not None: medium=_medium(conn.from_port)
            # Quellkreis einer WP in leicht helleren Tönen, damit das niedrigere
            # Temperaturniveau erkennbar bleibt.
            endpoint_kinds={_base(conn.from_component,ids):next((cc.kind for cc in self.engine.components if cc.id==_base(conn.from_component,ids)),""),
                            _base(conn.to_component,ids):next((cc.kind for cc in self.engine.components if cc.id==_base(conn.to_component,ids)),"")}
            is_source_side=any(("SRC" in str(p).upper()) for p in (conn.from_port,conn.to_port)) or ("Quelle" in endpoint_kinds.values() and "WP" in endpoint_kinds.values())
            line_color = {"VL": "#ff9a5c" if is_source_side else "#ff6b35", "RL": "#66c7d9" if is_source_side else "#3ca6d8", "EL": "#f0c95a"}.get(medium, "#91a1ad")
            # Automatisches orthogonales Routing: kurze Wege, wenige Knicke und
            # Strafkosten für Kollisionen/Kreuzungen. Leitungen von rechts nach links
            # werden nicht mehr pauschal außen herum geführt.
            side1 = side_for(conn.from_port, "R")
            side2 = side_for(conn.to_port, "L")
            source_id = _base(conn.from_component, ids)
            target_id = _base(conn.to_component, ids)
            port_start=(x1,y1);port_end=(x2,y2)
            def outside_port(point,component,port,role):
                if component and component.kind=="Knoten":return point
                side=side_for(port,"R" if role=="from" else "L")
                if component and component.kind in {"Quelle","Gas","PtH"}:side="R"
                elif component and component.kind=="Verbraucher":side="L"
                dx,dy={"L":(-18,0),"R":(18,0),"B":(0,18),"C":(0,-18)}.get(side,(0,0))
                return point[0]+dx,point[1]+dy
            x1,y1=outside_port(port_start,ca,conn.from_port,"from")
            x2,y2=outside_port(port_end,cb,conn.to_port,"to")
            pad = 10
            obstacles = []
            for comp_id, (ox, oy) in self.pos.items():
                base_id = _base(comp_id, ids)
                comp = next((cc for cc in self.engine.components if cc.id == base_id), None)
                if comp is None:
                    continue
                if comp.kind=="Knoten":
                    if base_id not in {source_id,target_id}:obstacles.append((ox+35,ox+65,oy+10,oy+40))
                else:
                    obstacles.append((ox-pad, ox+100+pad, oy-pad, oy+55+pad))

            def clean_points(raw):
                pts=[]
                for px, py in raw:
                    if not pts or (abs(px-pts[-1][0]) > 0.5 or abs(py-pts[-1][1]) > 0.5):
                        pts.append((px, py))
                # kollineare Zwischenpunkte entfernen
                out=[]
                for q in pts:
                    if len(out)>=2:
                        a0,a1=out[-2],out[-1]
                        if (abs(a0[0]-a1[0])<0.5 and abs(a1[0]-q[0])<0.5) or (abs(a0[1]-a1[1])<0.5 and abs(a1[1]-q[1])<0.5):
                            out[-1]=q
                            continue
                    out.append(q)
                return out

            def segments(pts):
                return list(zip(pts[:-1], pts[1:]))

            def blocked(seg, rect):
                (ax,ay),(bx,by)=seg; lx,rx,ty,byy=rect
                if abs(ax-bx)<0.5:
                    return lx < ax < rx and max(min(ay,by),ty) < min(max(ay,by),byy)
                if abs(ay-by)<0.5:
                    return ty < ay < byy and max(min(ax,bx),lx) < min(max(ax,bx),rx)
                return True

            def route_score(pts):
                segs=segments(pts); length=sum(abs(b[0]-a[0])+abs(b[1]-a[1]) for a,b in segs)
                bends=max(0,len(pts)-2); score=length + bends*34
                for seg in segs:
                    for rect in obstacles:
                        if blocked(seg,rect): score += 100000
                    (ax,ay),(bx,by)=seg
                    for old in routed_segments:
                        (cx,cy),(dx,dy),old_medium=old
                        # echte Kreuzungen vermeiden, parallel verlaufende Leitungen
                        # möglichst bündeln statt mit großem Abstand zu vervielfachen.
                        if abs(ax-bx)<0.5 and abs(cy-dy)<0.5:
                            if min(ay,by) < cy < max(ay,by) and min(cx,dx) < max(cx,dx) and min(cx,dx) < ax < max(cx,dx): score += 2200
                            if abs(ax-cx)<7 and max(min(ay,by),min(cy,dy)) < min(max(ay,by),max(cy,dy)): score += 500
                        elif abs(ay-by)<0.5 and abs(cx-dx)<0.5:
                            if min(ax,bx) < cx < max(ax,bx) and min(cy,dy) < max(cy,dy) and min(cy,dy) < ay < max(cy,dy): score += 2200
                            if abs(ay-cy)<7 and max(min(ax,bx),min(cx,dx)) < min(max(ax,bx),max(cx,dx)): score += 500
                        elif abs(ay-by)<0.5 and abs(cy-dy)<0.5 and abs(ay-cy)<3:
                            if max(min(ax,bx),min(cx,dx)) < min(max(ax,bx),max(cx,dx)): score += 600
                        elif abs(ax-bx)<0.5 and abs(cx-dx)<0.5 and abs(ax-cx)<3:
                            if max(min(ay,by),min(cy,dy)) < min(max(ay,by),max(cy,dy)): score += 600
                return score

            # Kandidaten mit 1–3 Knicken. Zusätzliche Korridore werden nur verwendet,
            # wenn der direkte kurze Weg durch Symbole führen würde.
            routed_segments = getattr(self, "_routed_segments", [])
            candidates = [
                [(x1,y1),(x2,y1),(x2,y2)],
                [(x1,y1),(x1,y2),(x2,y2)],
                [(x1,y1),((x1+x2)/2,y1),((x1+x2)/2,y2),(x2,y2)],
                [(x1,y1),(x1,(y1+y2)/2),(x2,(y1+y2)/2),(x2,y2)],
            ]
            # Für rückwärts gerichtete/enge Verbindungen alternative kurze Korridore.
            for delta in (18, 30, 46, 64, 86):
                for yy in (min(y1,y2)-delta, max(y1,y2)+delta):
                    candidates.append([(x1,y1),(x1,yy),(x2,yy),(x2,y2)])
                for xx in (min(x1,x2)-delta, max(x1,x2)+delta):
                    candidates.append([(x1,y1),(xx,y1),(xx,y2),(x2,y2)])
            if obstacles:
                for yy in (min(rect[2] for rect in obstacles)-18,max(rect[3] for rect in obstacles)+18):
                    candidates.append([(x1,y1),(x1,yy),(x2,yy),(x2,y2)])
                for xx in (min(rect[0] for rect in obstacles)-18,max(rect[1] for rect in obstacles)+18):
                    candidates.append([(x1,y1),(xx,y1),(xx,y2),(x2,y2)])
            candidates=[clean_points(c) for c in candidates]
            points=clean_points([port_start]+min(candidates,key=route_score)+[port_end])
            for seg in segments(points):
                routed_segments.append((seg[0],seg[1],medium))
            self._routed_segments = routed_segments
            flat_points=[v for pt in points for v in pt]
            self.cv.create_line(
                *flat_points, fill=line_color, width=2 if medium != "EL" else 2.5,
                arrow=tk.NONE, joinstyle="round",
                tags=("edge", conn.id, "electric" if medium == "EL" else medium)
            )
            if medium != "EL" and len(points) > 1:
                (sx, sy), (ex, ey) = points[-2], points[-1]
                segment_length = math.hypot(ex - sx, ey - sy)
                if segment_length > 20:
                    self._arrowheads.append((sx, sy, ex, ey, line_color, conn.id))

        # Polysun-inspirierte P&ID-Symbole: technische Silhouetten statt Standardkästen.
        colors = {
            "WP": "#263746", "Speicher": "#263746", "Verbraucher": "#2b3a42",
            "Gas": "#3a3028", "Quelle": "#243744", "PtH": "#3a3028",
            "Pumpe": "#263746", "Knoten": "#263746", "PV": "#27404a",
            "Batterie": "#263b36", "Stromverbraucher": "#3a3028", "Netz": "#33351f"
        }
        self.port_items = {}
        for name, (x, y) in self.pos.items():
            base = _base(name, ids)
            c = next((cc for cc in self.engine.components if cc.id == base), None)
            if not c:
                continue
            kind = c.kind
            outline = "#d99a55" if name == self.selected else "#91a1ad"
            ink = "#eef5f7"
            fill = colors.get(kind, "#f8fafc")
            tag = ("comp", name)

            if kind == "Pumpe":
                # Inline-Umwälzpumpe: exakt ein Ein- und ein Ausgang.
                self.cv.create_line(x, y+23, x+100, y+23, fill="#91a1ad", width=3, tags=tag)
                self.cv.create_oval(x+31, y+4, x+69, y+42, fill="#eef2ff", outline=outline, width=2, tags=tag)
                self.cv.create_polygon(x+41, y+13, x+41, y+33, x+60, y+23, fill="#2563eb", outline="#1d4ed8", tags=tag)
                self.cv.create_text(x+50, y-8, text=c.id, anchor="s", font=("Segoe UI", 8, "bold"), fill=ink, tags=tag)
                self.cv.create_text(x+50, y+49, text=f"{c.dp_nom_kpa:g} kPa · η {c.eta_pump:g}", anchor="n", font=("Segoe UI", 7), fill="#d7e2ea", tags=tag)

            elif kind == "Speicher":
                # Vertikaler Speicher mit gewölbten Enden und thermischer Schichtung.
                self.cv.create_rectangle(x+24, y+3, x+76, y+43, fill="#e8f2fb", outline=outline, width=2, tags=tag)
                self.cv.create_arc(x+24, y-3, x+76, y+10, start=0, extent=180, style="arc", outline=outline, width=2, tags=tag)
                self.cv.create_arc(x+24, y+36, x+76, y+49, start=180, extent=180, style="arc", outline=outline, width=2, tags=tag)
                # rote obere und blaue untere Speicherzone
                self.cv.create_rectangle(x+27, y+7, x+73, y+22, fill="#d94a43", outline="", tags=tag)
                self.cv.create_rectangle(x+27, y+22, x+73, y+39, fill="#3988cf", outline="", tags=tag)
                self.cv.create_line(x+27, y+22, x+73, y+22, fill="#ffffff", width=1, tags=tag)
                self.cv.create_text(x+50, y+16, text=c.id, anchor="center", font=("Segoe UI", 7, "bold"), fill="#ffffff", tags=tag)
                self.cv.create_text(x+50, y+31, text=f"{c.volume:g} m³", anchor="center", font=("Segoe UI", 7), fill="#ffffff", tags=tag)
                self.cv.create_line(x+35, y+46, x+31, y+51, fill=outline, width=2, tags=tag)
                self.cv.create_line(x+65, y+46, x+69, y+51, fill=outline, width=2, tags=tag)

            elif kind == "WP":
                # Wärmepumpen-Aggregat mit Geräteschrank, Verdichter und getrennten Kreisen.
                self.cv.create_rectangle(x+9, y+2, x+91, y+44, fill="#f1f5f9", outline=outline, width=2, tags=tag)
                self.cv.create_rectangle(x+13, y+6, x+87, y+14, fill="#cf3f3f", outline="", tags=tag)
                self.cv.create_rectangle(x+13, y+32, x+87, y+40, fill="#347fc1", outline="", tags=tag)
                self.cv.create_oval(x+20, y+15, x+42, y+32, fill="#ffffff", outline="#d7e2ea", width=1, tags=tag)
                self.cv.create_polygon(x+26, y+18, x+26, y+29, x+37, y+23.5, fill="#334155", outline="#334155", tags=tag)
                # Wärmetauscher-/Kältekreis als stilisierte Rohrschlange
                self.cv.create_line(x+49, y+17, x+57, y+17, x+57, y+22, x+65, y+22, x+65, y+17, x+73, y+17,
                                    fill="#91a1ad", width=1.5, tags=tag)
                self.cv.create_text(x+61, y+28, text="WP", font=("Segoe UI", 7, "bold"), fill=ink, tags=tag)
                self.cv.create_text(x+50, y-7, text=c.id, anchor="s", font=("Segoe UI", 8, "bold"), fill=ink, tags=tag)

            elif kind == "Verbraucher":
                # Verbraucher als Heizflächen-/Gebäudekreis-Symbol.
                self.cv.create_line(x+8, y+23, x+92, y+23, fill="#91a1ad", width=2, tags=tag)
                self.cv.create_rectangle(x+22, y+7, x+78, y+39, fill="#fff7ed", outline=outline, width=1.5, tags=tag)
                for xx in (x+29, x+38, x+47, x+56, x+65, x+74):
                    self.cv.create_line(xx, y+10, xx, y+36, fill="#d97706", width=2, tags=tag)
                self.cv.create_line(x+27, y+14, x+73, y+14, fill="#f0b35a", width=1, tags=tag)
                self.cv.create_line(x+27, y+32, x+73, y+32, fill="#f0b35a", width=1, tags=tag)
                self.cv.create_text(x+50, y-7, text=c.id, anchor="s", font=("Segoe UI", 8, "bold"), fill=ink, tags=tag)

            elif kind == "Knoten":
                # Neutraler Sammelpunkt; nach Anschluss übernimmt der Punkt die Leitungsfarbe.
                attached=[]
                for link in self.engine.connections:
                    if not link.active:
                        continue
                    if _base(link.from_component, ids) == base:
                        media=(_medium(link.from_port),_medium(link.to_port))
                    elif _base(link.to_component, ids) == base:
                        media=(_medium(link.to_port),_medium(link.from_port))
                    else:
                        continue
                    # Alte elektrische Verbindungen an thermischen Knoten ignorieren.
                    other_port = link.to_port if _base(link.from_component,ids)==base else link.from_port
                    other_medium = _medium(other_port)
                    if other_medium in {"VL","RL","EL"}: attached.append(other_medium)
                if "EL" in attached and not ("VL" in attached or "RL" in attached):
                    self.cv.create_oval(x+43,y+18,x+57,y+32,fill="#e5b800",outline="#d7e2ea",width=1.5,tags=tag)
                elif "VL" in attached and "RL" in attached:
                    self.cv.create_arc(x+43,y+18,x+57,y+32,start=90,extent=180,style=tk.PIESLICE,fill="#d62828",outline="#d7e2ea",width=1.5,tags=tag)
                    self.cv.create_arc(x+43,y+18,x+57,y+32,start=270,extent=180,style=tk.PIESLICE,fill="#2474c7",outline="#d7e2ea",width=1.5,tags=tag)
                else:
                    node_color = "#d62828" if "VL" in attached else ("#2474c7" if "RL" in attached else "#aab4c0")
                    self.cv.create_oval(x+43,y+18,x+57,y+32,fill=node_color,outline=outline,width=2,tags=tag)
                self.cv.create_text(x+50,y-5,text=c.id,anchor="s",font=("Segoe UI",8,"bold"),fill=ink,tags=tag)
            elif kind == "PV":
                # Photovoltaikmodul mit Zellraster.
                self.cv.create_polygon(x+18,y+10,x+77,y+10,x+87,y+34,x+28,y+34,fill="#173b69",outline=outline,width=1.5,tags=tag)
                for xx in (x+32,x+45,x+58,x+71):
                    self.cv.create_line(xx,y+11,xx+10,y+33,fill="#a9d6ff",width=1,tags=tag)
                for yy in (y+18,y+26):
                    self.cv.create_line(x+22,yy,x+82,yy,fill="#a9d6ff",width=1,tags=tag)
                self.cv.create_text(x+50,y-7,text=c.id,anchor="s",font=("Segoe UI",8,"bold"),fill=ink,tags=tag)
                self.cv.create_text(x+50,y+43,text="PV",anchor="n",font=("Segoe UI",7),fill=ink,tags=tag)

            elif kind == "Batterie":
                self.cv.create_rectangle(x+22,y+7,x+78,y+39,fill="#ecfdf5",outline=outline,width=2,tags=tag)
                self.cv.create_rectangle(x+40,y+3,x+60,y+7,fill="#91a1ad",outline=outline,tags=tag)
                self.cv.create_line(x+50,y+13,x+50,y+22,fill="#15803d",width=3,tags=tag)
                self.cv.create_line(x+44,y+17,x+56,y+17,fill="#15803d",width=2,tags=tag)
                self.cv.create_line(x+50,y+25,x+50,y+33,fill="#15803d",width=3,tags=tag)
                self.cv.create_text(x+50,y-7,text=c.id,anchor="s",font=("Segoe UI",8,"bold"),fill=ink,tags=tag)
                self.cv.create_text(x+50,y+45,text=f"{c.capacity_kwh:g} kWh",anchor="n",font=("Segoe UI",7),fill="#166534",tags=tag)

            elif kind == "Stromverbraucher":
                self.cv.create_rectangle(x+22,y+7,x+78,y+39,fill="#fff7ed",outline=outline,width=1.5,tags=tag)
                self.cv.create_line(x+32,y+23,x+44,y+23,fill="#d97706",width=2,tags=tag)
                self.cv.create_line(x+44,y+15,x+44,y+31,fill="#d97706",width=2,tags=tag)
                self.cv.create_line(x+52,y+15,x+52,y+31,fill="#d97706",width=2,tags=tag)
                self.cv.create_line(x+60,y+15,x+60,y+31,fill="#d97706",width=2,tags=tag)
                self.cv.create_text(x+50,y-7,text=c.id,anchor="s",font=("Segoe UI",8,"bold"),fill=ink,tags=tag)

            elif kind == "Quelle":
                # Wärmequelle: Erdwärmesonde als Standard, ID bleibt separat beschriftet.
                self.cv.create_line(x+50, y+2, x+50, y+42, fill="#91a1ad", width=3, tags=tag)
                self.cv.create_line(x+39, y+7, x+39, y+37, fill="#2f86c9", width=2, tags=tag)
                self.cv.create_line(x+61, y+7, x+61, y+37, fill="#cf4545", width=2, tags=tag)
                self.cv.create_line(x+39, y+7, x+50, y+7, x+50, y+37, x+61, y+37, fill="#91a1ad", width=1.5, tags=tag)
                self.cv.create_text(x+50, y-7, text=c.id, anchor="s", font=("Segoe UI", 8, "bold"), fill=ink, tags=tag)
                self.cv.create_text(x+50, y+48, text="Quelle", anchor="n", font=("Segoe UI", 7), fill="#d7e2ea", tags=tag)

            elif kind == "Waermetauscher":
                self.cv.create_rectangle(x+18,y+5,x+82,y+41,fill="#263746",outline=outline,width=2,tags=tag)
                self.cv.create_line(x+5,y+13,x+95,y+13,fill="#ff9a5c",width=3,tags=tag)
                self.cv.create_line(x+5,y+33,x+95,y+33,fill="#66c7d9",width=3,tags=tag)
                for xx in (x+28,x+38,x+48,x+58,x+68):
                    self.cv.create_line(xx,y+13,xx,y+33,fill="#d99a55",width=1,tags=tag)
                self.cv.create_text(x+50,y-7,text=c.id,anchor="s",font=("Segoe UI",8,"bold"),fill=ink,tags=tag)
                self.cv.create_text(x+50,y+48,text=f"{c.eta_pump*100:.0f} %",anchor="n",font=("Segoe UI",7),fill="#d7e2ea",tags=tag)

            elif kind == "Gas":
                # Wärmeerzeuger mit Brennerflamme und Abgasstutzen.
                self.cv.create_rectangle(x+18, y+5, x+82, y+41, fill="#f1f5f9", outline=outline, width=2, tags=tag)
                self.cv.create_rectangle(x+24, y+10, x+76, y+35, fill="#fee2e2", outline="#dc2626", width=1, tags=tag)
                self.cv.create_polygon(x+50, y+13, x+42, y+26, x+49, y+31, x+57, y+23, fill="#ef4444", outline="#b91c1c", tags=tag)
                self.cv.create_line(x+68, y+5, x+68, y-1, fill=outline, width=2, tags=tag)
                self.cv.create_text(x+50, y-8, text=c.id, anchor="s", font=("Segoe UI", 8, "bold"), fill=ink, tags=tag)

            elif kind == "PtH":
                # Elektrischer Inline-Heizstab mit Widerstandssymbol.
                self.cv.create_line(x+5, y+23, x+95, y+23, fill="#91a1ad", width=3, tags=tag)
                self.cv.create_rectangle(x+23, y+9, x+77, y+37, fill="#fff7ed", outline=outline, width=1.5, tags=tag)
                self.cv.create_line(x+29, y+23, x+36, y+15, x+44, y+31, x+52, y+15, x+60, y+31, x+68, y+15, x+72, y+23,
                                    fill="#d97706", width=2, tags=tag)
                self.cv.create_text(x+50, y-7, text=c.id, anchor="s", font=("Segoe UI", 8, "bold"), fill=ink, tags=tag)

            else:
                self.cv.create_rectangle(x+18, y+7, x+82, y+39, fill=fill, outline=outline, width=1.5, tags=tag)
                self.cv.create_text(x+50, y+23, text=f"{c.id} / {kind}", font=("Segoe UI", 7), fill=ink, tags=tag)

            # Anschlussanzahl und Bezeichnungen sind komponentenspezifisch.
            # Pumpe: exakt ein Eingang (IN) und ein Ausgang (OUT), keine VL/RL-Doppelports.
            if kind == "Pumpe":
                port_specs = [("L", "IN", y+23), ("R", "OUT", y+23), ("C", "EL_IN", y-12)]
            elif kind == "WP":
                port_specs = [("L", "VL", y+13), ("L", "RL", y+34), ("R", "VL", y+13), ("R", "RL", y+34), ("C", "EL_IN", y-12)]
            elif kind == "Speicher":
                port_specs = [("L", "VL", y+13), ("L", "RL", y+34), ("R", "VL", y+13), ("R", "RL", y+34)]
            elif kind == "Quelle":
                # Quelle: genau ein Vorlauf und ein Rücklauf, beide rechts am Symbol.
                port_specs = [("R", "VL", y+13), ("R", "RL", y+34)]
            elif kind == "Verbraucher":
                # Verbraucher: genau ein Vorlauf und ein Rücklauf, beide links am Symbol.
                port_specs = [("L", "VL", y+13), ("L", "RL", y+34)]
            elif kind in {"Gas", "PtH"}:
                port_specs = [("R", "VL", y+13), ("R", "RL", y+34)]
                if kind == "PtH": port_specs.append(("C", "EL_IN", y-12))
            elif kind == "PV":
                port_specs = [("C", "EL_OUT", y-12)]
            elif kind == "Batterie":
                port_specs = [("C", "EL", y-12)]
            elif kind == "Stromverbraucher":
                port_specs = [("C", "EL_IN", y-12)]
            elif kind == "Netz":
                port_specs = [("C", "EL_NETZ", y-12)]
            elif kind == "Knoten":
                # Sammelknoten kann hydraulisch/thermisch UND elektrisch genutzt werden.
                # Ein gemeinsamer anklickbarer Mittelpunkt ist bewusst ein Mehrfachport.
                port_specs = [("N", "NODE_VL", y+25), ("N", "NODE_RL", y+25), ("N", "NODE_EL", y+25)]
            else:
                port_specs = [("L", "VL", y+13), ("L", "RL", y+34), ("R", "VL", y+13), ("R", "RL", y+34)]
            for side, medium, yy in port_specs:
                if side == "C":
                    xx=x+50
                    dot_color="#e5b800"
                elif side == "N":
                    xx=x+50
                    dot_color={"NODE_VL":"#d62828","NODE_RL":"#2474c7","NODE_EL":"#e5b800"}.get(medium,"#aab4c0")
                elif side == "B":
                    xx=x+43 if medium=="VL" else x+57
                    dot_color={"VL":"#d62828","RL":"#2474c7"}.get(medium,"#111827")
                else:
                    xx=x if side=="L" else x+100
                    dot_color={"VL":"#d62828","RL":"#2474c7"}.get(medium,"#111827")
                item=self.cv.create_oval(xx-13,yy-13,xx+13,yy+13,fill="",outline="",tags=("port",name,side,medium)) if side == "N" else self.cv.create_oval(xx-4,yy-4,xx+4,yy+4,fill=dot_color,outline="white",tags=("port",name,side,medium))
                self.port_items[item]=(name,side,medium)
                if side == "C":
                    self.cv.create_text(xx+7,yy,text="Strom",anchor="w",font=("Segoe UI",6),fill="#9a7b00",tags=("port_label",name,side,medium))
                elif side != "N":
                    label = medium
                    if side=="L":
                        self.cv.create_text(x-5,yy,text=label,anchor="e",font=("Segoe UI",6),fill=dot_color,tags=("port_label",name,side,medium))
                    elif side=="R":
                        self.cv.create_text(x+105,yy,text=label,anchor="w",font=("Segoe UI",6),fill=dot_color,tags=("port_label",name,side,medium))
            for sx, sy, ex, ey, color, connection_id in self._arrowheads:
                segment_length = math.hypot(ex - sx, ey - sy)
                ux, uy = (ex - sx) / segment_length, (ey - sy) / segment_length
                tip_x, tip_y = ex - ux * 6, ey - uy * 6
                base_x, base_y = tip_x - ux * 10, tip_y - uy * 10
                normal_x, normal_y = -uy * 4, ux * 4
                self.cv.create_polygon(
                    tip_x, tip_y,
                    base_x + normal_x, base_y + normal_y,
                    base_x - normal_x, base_y - normal_y,
                    fill=color, outline=color,
                    tags=("edge_arrow", connection_id),
                )
    def _choose_node_medium(self,name,x_root,y_root):
        menu=tk.Menu(self.cv,tearoff=0)
        for label,medium in (("Wärme Vorlauf (rot)","VL"),("Wärme Rücklauf (blau)","RL"),("Elektrisch (gelb)","EL")):
            menu.add_command(label=label,command=lambda m=medium,n=name:self._set_first_node_port(n,m))
        menu.tk_popup(x_root,y_root)
    def _set_first_node_port(self,name,medium):
        port=self._port(name,"N",medium)
        self.port_first=(name,port)
        self.status.configure(text=f"Knotenport {name}.{port} gewählt; Zielport anklicken.")
        self.draw()

    def _pan_start(self,e):
        self.cv.scan_mark(e.x,e.y)
        return "break"
    def _pan_move(self,e):
        self.cv.scan_dragto(e.x,e.y,gain=1)
        return "break"
    def click(self,e):
        # Portkreise haben Vorrang vor Komponenten-Symbolen und Leitungen; dadurch
        # bleiben insbesondere Pumpen-IN/OUT zuverlässig anklickbar.
        cx,cy=self.cv.canvasx(e.x),self.cv.canvasy(e.y)
        items=self.cv.find_overlapping(cx-7,cy-7,cx+7,cy+7)
        if not items:return
        port_hits=[it for it in reversed(items) if (self.cv.gettags(it) and self.cv.gettags(it)[0]=="port")]
        for it in (port_hits or list(reversed(items))):
            tags=self.cv.gettags(it)
            if tags and tags[0]=="port":
                _,name,side,medium=tags[:4]
                if side == "N" and self.port_first:
                    first_name, first_port = self.port_first
                    medium = _medium(first_port) or "VL"
                elif side == "N":
                    # Bei Start an einem Sammelknoten Medium explizit auswählen,
                    # da VL/RL/EL geometrisch denselben Knotenpunkt teilen.
                    self._choose_node_medium(name, e.x_root, e.y_root)
                    return
                port=self._port(name,side,medium)
                if not self.port_first:self.port_first=(name,port);self.status.configure(text=f"Port {name}.{port} gewählt; Zielport anklicken.");self.cv.itemconfigure(it,fill="#ef4444")
                else:
                    n1,p1=self.port_first;self.port_first=None
                    if n1!=name:self._connect(n1,p1,name,port)
                    self.draw()
                return
            if tags and tags[0]=="comp":self.selected=tags[1];self.drag=(tags[1],cx,cy);self.draw();return
            if tags and tags[0] in {"edge", "edge_arrow"}:
                self.selected_connection=tags[1]
                if self.vt.exists(self.selected_connection):
                    self.vt.selection_set(self.selected_connection)
                    self.vt.focus(self.selected_connection)
                self.status.configure(text=f"Verbindung {self.selected_connection} ausgewählt; mit Entf oder dem Löschen-Button entfernen.")
                self.cv.focus_set()
                return
    def edit_component_from_schema(self, e):
        """Doppelklick auf ein Symbol im Schema öffnet dieselbe Bearbeitung wie im Komponenten-Tab."""
        cx,cy=self.cv.canvasx(e.x),self.cv.canvasy(e.y)
        items=self.cv.find_overlapping(cx-4,cy-4,cx+4,cy+4)
        for it in reversed(items):
            tags=self.cv.gettags(it)
            if tags and tags[0]=="comp":
                self.selected=tags[1]
                self.draw()
                self.edit_component_by_id(_base(self.selected,[c.id for c in self.engine.components]))
                return "break"
        return None

    def motion(self,e):
        if not self.drag:return
        ex,ey=self.cv.canvasx(e.x),self.cv.canvasy(e.y)
        name,px,py=self.drag;x,y=self.pos[name];self.pos[name]=(max(5,x+ex-px),max(5,y+ey-py));self.drag=(name,ex,ey);self.draw()
    def _port(self,name,side,medium):
        ids=[c.id for c in self.engine.components];c=next((c for c in self.engine.components if c.id==_base(name,ids)),None)
        if _medium(medium) == "EL":
            if c and c.kind == "Knoten": return "NODE_EL"
            if c and c.kind == "PV": return "EL_OUT"
            if c and c.kind == "Batterie": return "EL"
            if c and c.kind == "Netz": return "EL_NETZ"
            return "EL_IN"
        if c and c.kind=="Knoten":
            node_medium = medium if medium in {"VL", "RL", "EL"} else "VL"
            return f"NODE_{node_medium}"
        if c and c.kind=="Pumpe":
            return "IN" if side=="L" else "OUT"
        if c and c.kind in {"Quelle", "Verbraucher", "Gas", "PtH"}:
            return medium
        if c and c.kind=="WP":return ("SRC_" if side=="L" else "SNK_")+medium
        if c and c.kind=="Speicher":return ("LEFT_" if side=="L" else "RIGHT_")+medium
        return ("LEFT_" if side=="L" else "RIGHT_")+medium
    def _connect(self,n1,p1,n2,p2):
        ids=[c.id for c in self.engine.components]
        if _base(n1,ids)==_base(n2,ids):messagebox.showwarning("Verbindung","Komponente kann nicht mit sich selbst verbunden werden.");return
        by_id={c.id:c for c in self.engine.components}
        for c in self.engine.connections:
            # Elektrische Anschlusspunkte sind Knoten einer Sammelschiene und dürfen
            # mehrere Leitungen tragen; thermische Einzelports bleiben 1:1 belegt.
            occupied = [
                (c.from_component, c.from_port), (c.to_component, c.to_port)
            ]
            candidates = [(n1, p1), (n2, p2)]
            for cn, cp in candidates:
                if _medium(cp) == "EL":
                    continue
                base_cn = _base(cn, ids)
                node_component = next((cc for cc in self.engine.components if cc.id == base_cn), None)
                if node_component and node_component.kind == "Knoten":
                    continue
                if (cn, cp) in occupied:
                    messagebox.showwarning("Verbindung","Ein thermischer Port ist bereits belegt.");return
        nums=[int(re.sub(r"\D","",c.id) or 0) for c in self.engine.connections];cid=f"V{max(nums+[0])+1}"
        self.engine.connections.append(Connection(cid,n1,p1,n2,p2,True));self._populate();self.status.configure(text=f"Verbindung {cid} angelegt.")
    def add_component(self):
        mapping={"Quelle Luft":("Quelle","Quelle_Luft"),"Quelle Geothermie":("Quelle","Quelle_Geothermie"),"Quelle Solarthermie":("Quelle","Quelle_Solarthermie"),"WP":("WP","WP"),"Speicher":("Speicher","Speicher"),"Wärmetauscher":("Waermetauscher","WT"),"Verbraucher":("Verbraucher","Verbraucher"),"Pumpe":("Pumpe","Pumpe"),"Gas":("Gas","Gas"),"PtH":("PtH","PtH"),"PV-Anlage":("PV","PV"),"Batteriespeicher":("Batterie","Batterie"),"Stromverbraucher":("Stromverbraucher","Stromverbraucher"),"Netz":("Netz","Netz"),"Knoten":("Knoten","Knoten")}
        typ,prefix=mapping.get(self.new_type.get(),("WP","WP"));default=f"{prefix}{sum(c.id.startswith(prefix) for c in self.engine.components)+1}"
        cid=simpledialog.askstring("Komponente hinzufügen","ID:",initialvalue=default,parent=self.parent)
        if not cid:return
        if any(c.id==cid for c in self.engine.components):messagebox.showerror("Komponente","ID existiert bereits.");return
        default_power = 10.0 if typ == "PV" else 1.0 if typ == "Stromverbraucher" else 1000.0
        default_flow = 1.0 if typ == "Pumpe" else 10.0
        default_priority={"PV":1,"Netz":2}.get(typ,3)
        self.engine.components.append(Component(cid,typ,True,default_priority,p_max_out=default_power,m_dot_nom=default_flow,t_max_out=110 if typ=="Gas" else 60,volume=5 if typ=="Speicher" else 0,t_init=45,k_loss=.05 if typ=="Speicher" else 0,dp_nom_kpa=50,eta_pump=.50,capacity_kwh=20.0,soc_init_pct=50.0,eta_charge=.95,eta_discharge=.95))
        self.pos[cid]=(70+(len(self.engine.components)%5)*180,70+(len(self.engine.components)//5)*125);self._populate();self.draw()
    def delete_component(self):
        if not self.selected:return
        ids=[c.id for c in self.engine.components];base=_base(self.selected,ids)
        if not messagebox.askyesno("Komponente löschen",f"{base} und zugehörige Verbindungen löschen?"):return
        self.engine.components=[c for c in self.engine.components if c.id!=base]
        self.engine.connections=[c for c in self.engine.connections if _base(c.from_component,ids)!=base and _base(c.to_component,ids)!=base]
        self.pos={k:v for k,v in self.pos.items() if _base(k,ids)!=base};self.selected=None;self._populate();self.draw()
    def clear_connections(self):
        if messagebox.askyesno("Verbindungen löschen","Alle Verbindungen löschen?"):
            self.engine.connections=[];self._populate();self.draw()
    def edit_component(self):
        sel=self.ct.selection()
        if not sel:
            if self.selected:
                return self.edit_component_by_id(_base(self.selected,[c.id for c in self.engine.components]))
            return
        return self.edit_component_by_id(sel[0])

    def show_selected_consumer_curve(self):
        selected=self.ct.selection()
        if not selected:
            messagebox.showinfo("Fahrkurve","Bitte zuerst einen Verbraucher auswählen.",parent=self.parent);return
        component=next((c for c in self.engine.components if c.id==selected[0]),None)
        if not component or component.kind != "Verbraucher":
            messagebox.showinfo("Fahrkurve","Die ausgewählte Komponente ist kein Verbraucher.",parent=self.parent);return
        self.show_consumer_curve_preview(component,self.parent)

    def edit_component_by_id(self, component_id):
        c=next((x for x in self.engine.components if x.id==component_id),None)
        if not c:return

        # Gemeinsame Basisparameter plus ausschließlich die für den Typ sinnvollen Felder.
        kind=c.kind
        priority_kinds={"Quelle","WP","Gas","PtH","PV","Solarthermie","Netz","Batterie","Stromverbraucher"}
        fields=[("Typ","typ",c.typ),("Aktiv Ja/Nein","aktiv","Ja" if c.aktiv else "Nein")]
        if kind=="Waermetauscher":priority_kinds=set(priority_kinds)|{"Waermetauscher"}
        if kind in priority_kinds:
            fields.append(("Einsatzpriorität (1 = höchste)","prio",c.prio))
        if kind in {"Quelle","Verbraucher","WP","Gas","PtH","Solarthermie"}:
            fields += [("Max. Wärmeleistung [kW]","p_max_out",c.p_max_out),
                       ("Max. Vorlauftemperatur [°C]","t_max_out",c.t_max_out)]
        if kind in {"Quelle","Verbraucher","WP","Gas","PtH","Solarthermie"}:
            fields += [("Nenn-Massenstrom [kg/s]","m_dot_nom",c.m_dot_nom)]
        if kind in {"Quelle","Verbraucher"}:
            fields += [("Min. Eintrittstemperatur [°C]","t_min_in",c.t_min_in)]
        if kind=="WP":
            fields += [("Hersteller","manufacturer",c.manufacturer),
                       ("Fabrikat","model",c.model),
                       ("Quellkreis","source_type",c.source_type or "Sole/Wasser"),
                       ("Min. Heizleistung [kW]","p_min_kw",c.p_min_kw)]
        if kind=="Speicher":
            fields += [("Speichervolumen [m³]","volume",c.volume),
                       ("Anfangstemperatur [°C]","t_init",c.t_init),
                       ("Wärmeverlustkoeffizient [kW/K]","k_loss",c.k_loss),
                       ("Anzahl Temperaturschichten","storage_layers",c.storage_layers),
                       ("Max. Speichertemperatur [°C]","t_max_out",c.t_max_out)]
        if kind=="Waermetauscher":
            fields += [("Primär-Maximalleistung [kW]","p_max_out",c.p_max_out),
                       ("Wärmeübertragungswirkungsgrad [-]","eta_pump",c.eta_pump),
                       ("Primär-Vorlauftemperatur [°C]","t_init",c.t_init),
                       ("Sekundär-Vorlauftemperatur [°C]","t_max_out",c.t_max_out),
                       ("Primär-Massenstrom [kg/s]","m_dot_nom",c.m_dot_nom)]
        if kind=="Pumpe":
            fields += [("Nenn-Massenstrom [kg/s]","m_dot_nom",c.m_dot_nom),
                       ("Nenn-Druckerhöhung [kPa]","dp_nom_kpa",c.dp_nom_kpa),
                       ("Pumpenwirkungsgrad [-]","eta_pump",c.eta_pump)]
        if kind=="Batterie":
            fields += [("Nutzbare Batteriekapazität [kWh]","capacity_kwh",c.capacity_kwh),
                       ("Ladezustand zu Beginn [%]","soc_init_pct",c.soc_init_pct),
                       ("Ladewirkungsgrad [-]","eta_charge",c.eta_charge),
                       ("Entladewirkungsgrad [-]","eta_discharge",c.eta_discharge),
                       ("Max. Lade-/Entladeleistung [kW]","p_max_out",c.p_max_out)]
        if kind=="PV":
            fields += [("Installierte PV-Leistung [kWp]","p_max_out",c.p_max_out),
                       ("Modulneigung [°]","tilt_deg",c.tilt_deg),
                       ("Ausrichtung [°] (Süd=180, Ost=90, West=270)","azimuth_deg",c.azimuth_deg)]
        if kind=="Quelle" and "solarthermie" in _n(c.id+" "+c.typ):
            fields += [("Kollektorneigung [°]","tilt_deg",c.tilt_deg),
                       ("Ausrichtung [°] (Süd=180, Ost=90, West=270)","azimuth_deg",c.azimuth_deg)]
        if kind in {"Quelle","Verbraucher","Stromverbraucher","PV"} or (kind=="Quelle" and "solarthermie" in _n(c.id+" "+c.typ)):
            fields += [("Last-/Erzeugungs-CSV-Spalte","lastgang",c.lastgang or "")]
        if kind in {"Quelle","WP","Gas","PtH","PV","Speicher","Pumpe","Waermetauscher","Verbraucher"}:
            fields += [("Einsatz von (Monat/Tag; leer=immer)","runtime_start",c.runtime_start),
                       ("Einsatz bis (Monat/Tag; leer=unbegrenzt)","runtime_end",c.runtime_end),
                       ("Wartung von (Monat/Tag; leer=keine)","maintenance_start",c.maintenance_start),
                       ("Wartung bis (Monat/Tag; leer=keine)","maintenance_end",c.maintenance_end)]
        if kind=="Quelle":
            fields += [("Quellentemperatur min. [°C] (leer=keine Grenze)","source_temp_min","" if c.source_temp_min is None else c.source_temp_min),
                       ("Quellentemperatur max. [°C] (leer=keine Grenze)","source_temp_max","" if c.source_temp_max is None else c.source_temp_max)]
            if "geothermie" in _n(c.id+" "+c.typ) or "sole" in _n(c.id+" "+c.typ):
                fields += [("Boden-Wärmeleitwert [W/(m·K)]","ground_lambda_w_mk",c.ground_lambda_w_mk),
                           ("Bohrtiefe je Bohrung [m]","ground_depth_m",c.ground_depth_m),
                           ("Anzahl Bohrungen","ground_borehole_count",c.ground_borehole_count),
                           ("Bohrungsabstand [m]","ground_borehole_spacing_m",c.ground_borehole_spacing_m),
                           ("Anordnung","ground_arrangement",c.ground_arrangement),
                           ("Sondentyp","ground_probe_type",c.ground_probe_type),
                           ("Sondendurchmesser [mm]","ground_probe_diameter_mm",c.ground_probe_diameter_mm),
                           ("Rauheit Innenrohr [mm]","ground_probe_roughness_mm",c.ground_probe_roughness_mm),
                           ("Glykosol-Anteil [%]","ground_glykol_pct",c.ground_glykol_pct),
                           ("Massenstrom je Sonde [kg/s]","ground_mass_flow_per_probe_kg_s",c.ground_mass_flow_per_probe_kg_s),
                           ("Zulässiger Druckverlust je Sonde [kPa]","ground_pressure_loss_per_probe_kpa",c.ground_pressure_loss_per_probe_kpa),
                           ("Luftregeneration aktiv Ja/Nein","ground_regeneration_enabled","Ja" if c.ground_regeneration_enabled else "Nein"),
                           ("Spezifischer Entzug [W/m]","ground_extraction_w_m",c.ground_extraction_w_m),
                           ("Max. Luft-Regeneration [kW]","ground_regen_max_kw",c.ground_regen_max_kw),
                           ("Ungestörte Bodentemperatur [°C]","ground_initial_temp_c",c.ground_initial_temp_c)]

        win=tk.Toplevel(self.parent);win.title(f"Komponente bearbeiten – {c.id}");self.configure_toplevel(win)

        win.transient(self.parent);win.grab_set();vars={};widgets={}
        demand_options=[""]+list(self.engine.inputs.columns)
        for i,(label,key,val) in enumerate(fields):
            ttk.Label(win,text=label,style="Dialog.TLabel").grid(row=i,column=0,sticky="w",padx=8,pady=3)
            vars[key]=tk.StringVar(value=str(val))
            if key=="lastgang":
                widget=ttk.Combobox(win,textvariable=vars[key],values=demand_options,state="readonly",width=24)
            elif key=="manufacturer":
                widget=ttk.Combobox(win,textvariable=vars[key],values=("",)+manufacturers(),state="readonly",width=24)
            elif key=="model":
                model_values=models_for(c.manufacturer)
                widget=ttk.Combobox(win,textvariable=vars[key],values=model_values,state="readonly",width=30)
            elif key=="source_type":
                model_spec=get_model(c.manufacturer,c.model)
                source_choices=(model_spec["source_type"],) if model_spec else ("Luft/Wasser","Sole/Wasser","Wasser/Wasser")
                if model_spec:vars[key].set(model_spec["source_type"])
                widget=ttk.Combobox(win,textvariable=vars[key],values=source_choices,state="readonly",width=24)
            elif key=="ground_arrangement":
                widget=ttk.Combobox(win,textvariable=vars[key],values=("Einzel","Reihe","Raster"),state="readonly",width=24)
            elif key=="ground_probe_type":
                widget=ttk.Combobox(win,textvariable=vars[key],values=("U-Sonde","Doppel-U-Sonde","Koaxialsonde"),state="readonly",width=24)
            elif key=="ground_regeneration_enabled":
                widget=ttk.Combobox(win,textvariable=vars[key],values=("Ja","Nein"),state="readonly",width=24)
            elif key in {"runtime_start","runtime_end","maintenance_start","maintenance_end"}:
                # Zwei Dropdowns pro Datum: Monat und Tag; die Uhrzeit wird bewusst ignoriert.
                old_value=_s(val)
                md=_month_day(old_value)
                month_var=tk.StringVar(value=(f"{md[0]:02d}" if md else ""))
                day_var=tk.StringVar(value=(f"{md[1]:02d}" if md else ""))
                date_frame=ttk.Frame(win)
                month_names=["01 Januar","02 Februar","03 März","04 April","05 Mai","06 Juni","07 Juli","08 August","09 September","10 Oktober","11 November","12 Dezember"]
                month_box=ttk.Combobox(date_frame,textvariable=month_var,values=[""]+month_names,state="readonly",width=14)
                if md: month_var.set(month_names[md[0]-1])
                day_box=ttk.Combobox(date_frame,textvariable=day_var,values=[""]+[f"{d:02d}" for d in range(1,32)],state="readonly",width=4)
                month_box.pack(side="left",padx=(0,4)); day_box.pack(side="left")
                vars[key]=(month_var,day_var)
                def update_days(_event=None, box=month_box, dvar=day_var, dbox=day_box):
                    try:
                        mm=int(dvar.get()) if False else int(box.get()[:2])
                        import calendar
                        valid=calendar.monthrange(2000,mm)[1]
                        dbox.configure(values=[""]+[f"{d:02d}" for d in range(1,valid+1)])
                        if dvar.get() and int(dvar.get())>valid:dvar.set(str(valid))
                    except Exception: dbox.configure(values=[""]+[f"{d:02d}" for d in range(1,32)])
                month_box.bind("<<ComboboxSelected>>",update_days)
                widget=date_frame
            elif key=="prio":
                widget=ttk.Combobox(win,textvariable=vars[key],values=("1 – höchste","2 – hoch","3 – normal","4 – niedrig","5 – Reserve"),state="readonly",width=24)
                current=max(1,min(5,int(c.prio)))
                vars[key].set(("1 – höchste","2 – hoch","3 – normal","4 – niedrig","5 – Reserve")[current-1])
            elif key=="typ":
                widget=ttk.Entry(win,textvariable=vars[key],width=26)
            else:
                widget=ttk.Entry(win,textvariable=vars[key],width=26)
            widget.grid(row=i,column=1,sticky="ew",padx=8,pady=3)
            widgets[key]=widget
        if kind=="WP":
            def update_wp_models(_event=None):
                widgets["model"].configure(values=models_for(vars["manufacturer"].get()))
                vars["model"].set("")
            widgets["manufacturer"].bind("<<ComboboxSelected>>",update_wp_models)
            def seed_wp_model(_event=None):
                spec=get_model(vars["manufacturer"].get(),vars["model"].get())
                if spec:
                    vars["source_type"].set(spec["source_type"])
                    widgets["source_type"].configure(values=(spec["source_type"],))
                    vars["p_min_kw"].set(str(spec["p_min_ref_kw"]))
                    vars["p_max_out"].set(str(spec["p_max_ref_kw"]))
                    if "p_max_out" in widgets:widgets["p_max_out"].delete(0,"end");widgets["p_max_out"].insert(0,str(spec["p_max_ref_kw"]))
            widgets["model"].bind("<<ComboboxSelected>>",seed_wp_model)
        ttk.Label(win,text="Nur für diesen Komponententyp relevante Parameter werden angezeigt. "
                           "Speichervolumen gilt für Wärmespeicher, kWh-Kapazität ausschließlich für Batterien.",
                  wraplength=440,justify="left").grid(row=len(fields),column=0,columnspan=2,sticky="w",padx=8,pady=6)
        extra_rows=1
        if kind=="WP":
            completeness=tk.StringVar(value="")
            def refresh_wp_completeness(_event=None):
                missing=[]
                if not vars["manufacturer"].get().strip():missing.append("Hersteller")
                if not vars["model"].get().strip():missing.append("Fabrikat/Modell")
                if float(vars["p_max_out"].get().replace(',','.') or 0)<=0:missing.append("Max. Heizleistung")
                if not vars["source_type"].get().strip():missing.append("Quellkreis")
                completeness.set("Vollständig" if not missing else "Fehlt: "+", ".join(missing))
            ttk.Label(win,textvariable=completeness,foreground="#d99a55",wraplength=440,justify="left").grid(row=len(fields)+1,column=0,columnspan=2,sticky="w",padx=8,pady=4)
            extra_rows=2
            for key in ("manufacturer","model","source_type","p_max_out"):
                if key in widgets:
                    widgets[key].bind("<<ComboboxSelected>>",refresh_wp_completeness,add="+")
                    if isinstance(widgets[key],ttk.Entry):widgets[key].bind("<KeyRelease>",refresh_wp_completeness)
            refresh_wp_completeness()
        if kind=="WP" and c.manufacturer and c.model:
            spec=get_model(c.manufacturer,c.model)
            if spec:
                source_min,source_max=spec["source_bounds_c"]
                sink_min,sink_max=spec["sink_bounds_c"]
                ttk.Label(win,text=f"Kennfeld: Quelle {source_min:g}…{source_max:g} °C; Senke/Vorlauf {sink_min:g}…{sink_max:g} °C. "
                                   f"Außerhalb wird die WP ausgesetzt.",wraplength=440,justify="left").grid(row=len(fields)+1,column=0,columnspan=2,sticky="w",padx=8,pady=4)
                extra_rows=2
        def save():
            try:
                if kind=="WP":
                    missing=[]
                    if not vars["manufacturer"].get().strip():missing.append("Hersteller")
                    if not vars["model"].get().strip():missing.append("Fabrikat/Modell")
                    if not vars["source_type"].get().strip():missing.append("Quellkreis")
                    if float(vars["p_max_out"].get().replace(',','.') or 0)<=0:missing.append("Max. Heizleistung größer als 0 kW")
                    if missing:
                        messagebox.showwarning("Wärmepumpe unvollständig","Vor dem Speichern fehlen:\n\n• "+"\n• ".join(missing),parent=win);return
                for _,key,_ in fields:
                    if key in {"runtime_start","runtime_end","maintenance_start","maintenance_end"}:
                        month_var,day_var=vars[key]
                        month_text=month_var.get().strip()
                        day_text=day_var.get().strip()
                        if not month_text and not day_text:
                            v=""
                        elif not month_text or not day_text:
                            raise ValueError("Bitte bei Einsatz/Wartung Monat und Tag auswählen oder beide Felder leeren.")
                        else:
                            import calendar
                            mm=int(month_text[:2]); dd=int(day_text)
                            if dd>calendar.monthrange(2000,mm)[1]:raise ValueError("Der gewählte Tag ist für diesen Monat ungültig.")
                            v=f"{mm:02d}-{dd:02d}"
                    else:
                        v=vars[key].get().strip()
                    if key in {"typ","lastgang","runtime_start","runtime_end","maintenance_start","maintenance_end","manufacturer","model","source_type","ground_arrangement","ground_probe_type"}:setattr(c,key,v)
                    elif key in {"source_temp_min","source_temp_max"}:
                        setattr(c,key,None if not v else float(v.replace(",",".")))
                    elif key=="aktiv":setattr(c,key,v.lower() in {"ja","j","1","true","x"})
                    elif key=="prio":
                        setattr(c,key,int(v.split(" – ")[0]))
                    elif key=="storage_layers":
                        setattr(c,key,int(float(v or 10)))
                    elif key=="ground_borehole_count":
                        setattr(c,key,max(1,int(float(v or 1))))
                    elif key=="ground_regeneration_enabled":
                        setattr(c,key,v.lower() in {"ja","j","1","true","x"})
                    elif key in {"cop_a","cop_b","t_lift_max"}:
                        setattr(c,key,None if not v else float(v.replace(",",".")))
                    else:setattr(c,key,float(v.replace(",",".")) if v else 0.)
                if kind=="Batterie":
                    c.capacity_kwh=max(0.0,c.capacity_kwh)
                    c.soc_init_pct=max(0.0,min(100.0,c.soc_init_pct))
                    c.eta_charge=max(0.01,min(1.0,c.eta_charge))
                    c.eta_discharge=max(0.01,min(1.0,c.eta_discharge))
                if kind=="Speicher":
                    c.volume=max(0.0,c.volume)
                    c.storage_layers=max(2,min(30,c.storage_layers))
                    c.k_loss=max(0.0,c.k_loss)
                if kind=="Pumpe":
                    c.dp_nom_kpa=max(0.0,c.dp_nom_kpa)
                    c.eta_pump=max(0.01,min(1.0,c.eta_pump))
                if kind=="Waermetauscher":
                    c.eta_pump=max(0.01,min(1.0,c.eta_pump))
                    c.p_max_out=max(0.0,c.p_max_out)
                    c.t_max_out=max(0.0,c.t_max_out)
                if kind=="WP":
                    c.p_min_kw=max(0.0,min(c.p_min_kw,c.p_max_out))
                if kind=="Quelle" and "geothermie" in _n(c.id+" "+c.typ):
                    c.ground_lambda_w_mk=max(0.1,c.ground_lambda_w_mk)
                    c.ground_depth_m=max(1.0,c.ground_depth_m)
                    c.ground_borehole_spacing_m=max(1.0,c.ground_borehole_spacing_m)
                    c.ground_probe_diameter_mm=max(20.0,min(80.0,c.ground_probe_diameter_mm))
                    c.ground_probe_roughness_mm=max(0.001,min(1.0,c.ground_probe_roughness_mm))
                    c.ground_glykol_pct=max(0.0,min(50.0,c.ground_glykol_pct))
                    c.ground_mass_flow_per_probe_kg_s=max(0.05,c.ground_mass_flow_per_probe_kg_s)
                    c.ground_pressure_loss_per_probe_kpa=max(1.0,c.ground_pressure_loss_per_probe_kpa)
                    c.ground_extraction_w_m=max(0.0,c.ground_extraction_w_m)
                    c.ground_regen_max_kw=max(0.0,c.ground_regen_max_kw)
                    c.ground_max_temp_c=max(c.ground_min_temp_c+0.5,c.ground_max_temp_c)
                self.engine.results=pd.DataFrame();self.engine.port_results=pd.DataFrame();self.engine.connection_results=pd.DataFrame()
                win.destroy();self._populate();self.draw()
            except ValueError:
                field_name=locals().get("key","Unbekanntes Feld")
                label=next((label for label,key_name,_ in fields if key_name==field_name),field_name)
                messagebox.showerror("Eingabe nicht gespeichert",f"Im Feld '{label}' ist keine gültige Zahl eingetragen. Bitte Wert prüfen und erneut speichern.",parent=win)
        buttons=ttk.Frame(win);buttons.grid(row=len(fields)+extra_rows,column=0,columnspan=2,pady=7)
        if kind=="Quelle" and ("geothermie" in _n(c.id+" "+c.typ) or "sole" in _n(c.id+" "+c.typ)):
            def preview_probe_field():
                temp_component=Component(**{key:getattr(c,key) for key in c.__dataclass_fields__})
                try:
                    for key in ("ground_lambda_w_mk","ground_depth_m","ground_borehole_count","ground_borehole_spacing_m","ground_probe_diameter_mm","ground_probe_roughness_mm","ground_glykol_pct","ground_mass_flow_per_probe_kg_s","ground_pressure_loss_per_probe_kpa","ground_extraction_w_m"):
                        if key in vars:
                            raw=vars[key].get().replace(',','.')
                            setattr(temp_component,key,int(float(raw)) if key=="ground_borehole_count" else float(raw))
                    if "ground_arrangement" in vars:setattr(temp_component,"ground_arrangement",vars["ground_arrangement"].get())
                    if "ground_probe_type" in vars:setattr(temp_component,"ground_probe_type",vars["ground_probe_type"].get())
                    if "ground_regeneration_enabled" in vars:setattr(temp_component,"ground_regeneration_enabled",vars["ground_regeneration_enabled"].get().lower() in {"ja","j","1","true","x"})
                    params=self.geothermal_storage_parameters(temp_component)
                    text=(f"Sondentyp: {params['probe_type']}\n"
                          f"Anzahl Bohrungen: {params['borehole_count']} × {temp_component.ground_depth_m:.0f} m\n"
                          f"Massenstrom je Sonde: {params['mass_flow_per_probe_kg_s']:.2f} kg/s\n"
                          f"Massenstrom Feld: {params['field_mass_flow_kg_s']:.2f} kg/s\n"
                          f"Berechneter Druckverlust je Sonde: {params['calculated_probe_loss_kpa']:.1f} kPa\n"
                          f"Zulässiger Druckverlust je Sonde: {params['pressure_loss_per_probe_kpa']:.1f} kPa\n"
                          f"Thermische Entzugs-/Leistungsgrenze: {params['max_extraction_kw']:.0f} kW\n"
                          f"Glykosol: {params['glykol_pct']:.0f} %, cp ≈ {params['cp_kj_kgk']:.2f} kJ/(kg·K)\n"
                          f"Luftregeneration: {'aktiviert' if temp_component.ground_regeneration_enabled else 'deaktiviert'}")
                    messagebox.showinfo("Sondenfeld-Vorschau",text,parent=win)
                except (TypeError,ValueError):
                    messagebox.showerror("Sondenfeld-Vorschau","Bitte alle numerischen Sondenwerte als gültige Zahl eingeben.",parent=win)
            ttk.Button(buttons,text="Sondenfeld prüfen…",command=preview_probe_field).pack(side="left",padx=5)
        if kind=="WP":
            def choose_recommendation():
                try:peak,recommendations=self.engine.recommend_heat_pumps(c.id)
                except ValueError as error:
                    messagebox.showinfo("WP-Empfehlungen",str(error),parent=win);return
                if not recommendations:
                    messagebox.showinfo("WP-Empfehlungen","Für die angeschlossenen Quellen ist kein passendes Modell im Katalog hinterlegt.",parent=win);return
                win.grab_release()
                dialog=tk.Toplevel(win);dialog.title("Empfohlene Wärmepumpen");self.configure_toplevel(dialog);dialog.transient(win);dialog.geometry("1100x480");dialog.grab_set()
                ttk.Label(dialog,text=f"Spitzenbedarf: {peak:.0f} kW | Vorauswahl anhand verbundener Quellen und Netz-Solltemperatur",padding=10).pack(anchor="w")
                container=ttk.Frame(dialog,padding=(10,0));container.pack(fill="both",expand=True)
                columns=("modell","quelle","temperatur","vorlauf","nennleistung","nutzleistung","deckung","cop")
                table=ttk.Treeview(container,columns=columns,show="headings",selectmode="browse")
                for column,label,width in [("modell","Hersteller / Modell",250),("quelle","Quelle",150),("temperatur","Quelle °C",85),("vorlauf","WP / Netz °C",105),("nennleistung","Nennleistung kW",100),("nutzleistung","Nutzleistung kW*",100),("deckung","Spitze %*",85),("cop","COP*",70)]:
                    table.heading(column,text=label);table.column(column,width=width,stretch=column in {"modell","quelle"})
                scroll=ttk.Scrollbar(container,orient="vertical",command=table.yview);table.configure(yscrollcommand=scroll.set)
                table.pack(side="left",fill="both",expand=True);scroll.pack(side="right",fill="y")
                for index,item in enumerate(recommendations):
                    table.insert("","end",iid=str(index),values=(f"{item['manufacturer']} / {item['model']}",item["source"],f"{item['source_temp']:.1f}",f"{item['outlet']:.0f} / {item['target']:.0f}",f"{item['nominal_power']:.0f}",f"{item['power']:.0f}",f"{100*item['coverage']:.0f}",f"{item['cop']:.2f}"))
                ttk.Label(dialog,text="* Überschlägig am angegebenen Betriebspunkt, einschließlich Quellleistungsgrenze. Netztemperaturen über dem WP-Vorlauf benötigen Nachheizung. Keine Auslegung.",wraplength=1050,padding=10).pack(anchor="w")
                def close():
                    dialog.destroy()
                    if win.winfo_exists():win.grab_set()
                def select():
                    selection=table.selection()
                    if not selection:return
                    item=recommendations[int(selection[0])]
                    vars["manufacturer"].set(item["manufacturer"])
                    widgets["model"].configure(values=models_for(item["manufacturer"]))
                    vars["model"].set(item["model"]);seed_wp_model()
                    vars["t_max_out"].set(str(item["outlet"]))
                    refresh_wp_completeness();close()
                controls=ttk.Frame(dialog,padding=10);controls.pack(fill="x")
                ttk.Button(controls,text="Auswahl übernehmen",command=select).pack(side="right")
                ttk.Button(controls,text="Abbrechen",command=close).pack(side="right",padx=6)
                dialog.protocol("WM_DELETE_WINDOW",close)
            ttk.Button(buttons,text="WP empfehlen…",command=choose_recommendation).pack(side="left",padx=5)
            ttk.Button(buttons,text="Performance…",command=lambda:self.show_heat_pump_performance(c,vars["manufacturer"].get(),vars["model"].get(),win)).pack(side="left",padx=5)
        if kind=="Verbraucher":
            ttk.Button(buttons,text="Fahrkurve…",command=lambda:self.edit_consumer_curve(c,win)).pack(side="left",padx=5)
        ttk.Button(buttons,text="Speichern",command=save).pack(side="left",padx=5)
        ttk.Button(buttons,text="Abbrechen",command=win.destroy).pack(side="left",padx=5)

    def edit_consumer_curve(self, component, parent=None):
        parent=parent or self.parent
        win=tk.Toplevel(parent);win.title(f"Fahrkurve – {component.id}");self.configure_toplevel(win);win.transient(parent);win.grab_set();win.resizable(False,False)
        mode=tk.StringVar(value=getattr(component,"temperature_curve_mode","fixed") if getattr(component,"temperature_curve_mode","fixed") in {"fixed","outdoor"} else "fixed")
        initial=[float(component.t_max_out if component.t_max_out>0 else 75.0)]*12
        raw=getattr(component,"monthly_supply_temperatures","")
        try:
            parsed=[float(v.strip().replace(',','.')) for v in str(raw).split(';') if v.strip()] if raw else []
            if len(parsed)==12:initial=parsed
        except (TypeError,ValueError):pass
        frame=ttk.Frame(win,padding=10);frame.pack(fill="both",expand=True)
        ttk.Label(frame,text="Sollwert-Modell").grid(row=0,column=0,sticky="w",pady=(0,8))
        fixed_radio=ttk.Radiobutton(frame,text="Monat feste Werte",variable=mode,value="fixed")
        outdoor_radio=ttk.Radiobutton(frame,text="Außentemperaturabhängig",variable=mode,value="outdoor")
        fixed_radio.grid(row=0,column=1,sticky="w",padx=(8,12));outdoor_radio.grid(row=0,column=2,sticky="w")
        fixed_frame=ttk.Frame(frame);fixed_frame.grid(row=1,column=0,columnspan=4,sticky="ew",pady=4)
        month_vars=[]
        months=("Jan","Feb","Mär","Apr","Mai","Jun","Jul","Aug","Sep","Okt","Nov","Dez")
        for index,name in enumerate(months):
            row=index//4*2;col=index%4
            ttk.Label(fixed_frame,text=name,width=5).grid(row=row,column=col,sticky="w",padx=5,pady=(4,0))
            var=tk.StringVar(value=f"{initial[index]:g}");month_vars.append(var)
            ttk.Entry(fixed_frame,textvariable=var,width=8).grid(row=row+1,column=col,padx=5,pady=(0,5))
        outdoor_frame=ttk.Frame(frame);outdoor_frame.grid(row=2,column=0,columnspan=4,sticky="ew",pady=8)
        outdoor_values=(("Referenz-Außentemperatur [°C]","outdoor_reference_c",getattr(component,"outdoor_reference_c",10.0)),
                        ("Steigung [K pro K]","outdoor_supply_slope_c_per_k",getattr(component,"outdoor_supply_slope_c_per_k",1.5)),
                        ("Min. Netz-Vorlauftemperatur [°C]","outdoor_min_supply_c",getattr(component,"outdoor_min_supply_c",75.0)),
                        ("Max. Netz-Vorlauftemperatur [°C]","outdoor_max_supply_c",getattr(component,"outdoor_max_supply_c",90.0)))
        outdoor_vars={}
        for row,(label,key,value) in enumerate(outdoor_values):
            ttk.Label(outdoor_frame,text=label).grid(row=row,column=0,sticky="w",pady=3)
            var=tk.StringVar(value=f"{value:g}");outdoor_vars[key]=var
            ttk.Entry(outdoor_frame,textvariable=var,width=10).grid(row=row,column=1,sticky="w",padx=8,pady=3)
        def refresh(_event=None):
            fixed_state="normal" if mode.get()=="fixed" else "disabled"
            for widget in fixed_frame.grid_slaves():
                if isinstance(widget,ttk.Entry):widget.configure(state=fixed_state)
            outdoor_state="normal" if mode.get()=="outdoor" else "disabled"
            for widget in outdoor_frame.grid_slaves():
                if isinstance(widget,ttk.Entry):widget.configure(state=outdoor_state)
        fixed_radio.configure(command=refresh);outdoor_radio.configure(command=refresh);refresh()
        def save_curve():
            try:
                monthly=[float(v.get().replace(',','.')) for v in month_vars]
                if any(v<0 or v>200 for v in monthly):raise ValueError
                component.temperature_curve_mode=mode.get()
                component.monthly_supply_temperatures=';'.join(f'{v:g}' for v in monthly)
                component.outdoor_reference_c=float(outdoor_vars['outdoor_reference_c'].get().replace(',','.'))
                component.outdoor_supply_slope_c_per_k=float(outdoor_vars['outdoor_supply_slope_c_per_k'].get().replace(',','.'))
                component.outdoor_min_supply_c=float(outdoor_vars['outdoor_min_supply_c'].get().replace(',','.'))
                component.outdoor_max_supply_c=float(outdoor_vars['outdoor_max_supply_c'].get().replace(',','.'))
                if component.outdoor_min_supply_c>component.outdoor_max_supply_c or component.outdoor_supply_slope_c_per_k<0:raise ValueError
                win.destroy();self.engine.results=pd.DataFrame();self.status.configure(text=f"Fahrkurve für {component.id} gespeichert")
            except (TypeError,ValueError):messagebox.showerror("Fahrkurve","Bitte gültige Temperaturen eingeben.",parent=win)
        buttons=ttk.Frame(win,padding=(10,0,10,10));buttons.pack(fill="x")
        ttk.Button(buttons,text="Anzeigen",command=lambda:self.show_consumer_curve_preview(component,win)).pack(side="left")
        ttk.Button(buttons,text="Speichern",command=save_curve).pack(side="right",padx=(5,0));ttk.Button(buttons,text="Abbrechen",command=win.destroy).pack(side="right")

    def show_consumer_curve_preview(self, component, parent=None):
        parent=parent or self.parent
        win=tk.Toplevel(parent);win.title(f"Fahrkurve – {component.id}");self.configure_toplevel(win);win.transient(parent);win.geometry("720x420")
        fig=Figure(figsize=(7.2,4.0),dpi=90)
        ax=fig.subplots();canvas=FigureCanvasTkAgg(fig,master=win);canvas.get_tk_widget().pack(fill="both",expand=True)
        if getattr(component,"temperature_curve_mode","fixed") == "outdoor":
            temperatures=[];outdoor=list(range(-15,21,2))
            for value in outdoor:
                temperatures.append(self.consumer_supply_temperature(component,None,value))
            ax.plot(outdoor,temperatures,color="#d97706",lw=2)
            ax.set_xlabel("Außentemperatur [°C]");ax.set_ylabel("Netz-Vorlauftemperatur [°C]")
            ax.set_title("Außentemperaturabhängige Fahrkurve")
        else:
            values=[]
            raw=getattr(component,"monthly_supply_temperatures","")
            try:
                values=[float(v.strip().replace(',','.')) for v in str(raw).split(';') if v.strip()] if raw else []
            except (TypeError,ValueError):values=[]
            if len(values)!=12:values=[float(component.t_max_out if component.t_max_out>0 else 75.0)]*12
            ax.plot(range(1,13),values,color="#2563eb",marker="o",lw=2)
            ax.set_xticks(range(1,13));ax.set_xticklabels(["Jan","Feb","Mär","Apr","Mai","Jun","Jul","Aug","Sep","Okt","Nov","Dez"])
            ax.set_xlabel("Monat");ax.set_ylabel("Netz-Vorlauftemperatur [°C]");ax.set_title("Monatliche feste Fahrkurve")
        ax.grid(alpha=.25);canvas.draw()

    def show_heat_pump_performance(self, component, manufacturer=None, model=None, parent=None):
        parent=parent or self.parent
        manufacturer=manufacturer or component.manufacturer
        model=model or component.model
        if not manufacturer or not model:
            messagebox.showinfo("Performance","Bitte zuerst Hersteller und Fabrikat auswählen.",parent=parent)
            return
        surface=performance_surface(manufacturer,model)
        if surface is None:return
        previous_grab=parent.grab_current()
        if previous_grab:previous_grab.grab_release()
        win=tk.Toplevel(parent);win.title(f"Performance – {manufacturer} {model}");self.configure_toplevel(win);win.geometry("1180x820");win.transient(parent)
        def close_performance():
            win.destroy()
            if parent.winfo_exists():parent.grab_set()
        win.protocol("WM_DELETE_WINDOW",close_performance)
        fig=Figure(figsize=(12,8),dpi=90,constrained_layout=True)
        axes=[fig.add_subplot(2,2,index+1,projection="3d") for index in range(4)]
        source_grid,sink_grid=np.meshgrid(surface["source_c"],surface["sink_c"])
        plots=(("cop","COP [-]"),("p_min_kw","Min. Heizleistung [kW]"),("p_max_kw","Max. Heizleistung [kW]"),("performance_index","Performance-Index COP/Carnot [%]"))
        for axis,(key,title) in zip(axes,plots):
            values=np.asarray(surface[key],dtype=float)
            if key=="performance_index":values=values*100.0
            axis.plot_surface(source_grid,sink_grid,values,cmap="viridis",edgecolor="none",antialiased=True)
            axis.set_title(title);axis.set_xlabel("Quelltemperatur [°C]");axis.set_ylabel("Senkentemperatur [°C]");axis.set_zlabel(title)
        map_mean=float(np.nanmean(surface["performance_index"]))*100.0
        operating_pi="Noch kein Lastgang simuliert"
        pi_column=f"{component.id}_PI [%]"
        power_column=f"{component.id}_Leistung [kW]"
        if pi_column in self.engine.results and power_column in self.engine.results:
            active=self.engine.results[power_column].fillna(0)>0
            operating=self.engine.results.loc[active]
            if not operating.empty:
                total=float(operating[power_column].sum())
                if total>0:
                    weighted=float((operating[pi_column]*operating[power_column]).sum()/total)
                    operating_pi=f"Lastgang-PI der Wärmepumpe: {weighted:.1f}%"
        fig.suptitle(f"Kennfeld-Mittelwert PI: {map_mean:.1f}% | {operating_pi}\n{surface['data_status']} | Quelle: {surface['source_url']}")
        canvas=FigureCanvasTkAgg(fig,master=win);canvas.draw();canvas.get_tk_widget().pack(fill="both",expand=True)
        toolbar=NavigationToolbar2Tk(canvas,win,pack_toolbar=False);toolbar.update();toolbar.pack(side="bottom",fill="x")
    def _build_strategy_tab(self):
        box=ttk.Frame(self.strategy_tab,padding=12);box.pack(anchor="nw",fill="both",expand=True)
        ttk.Label(box,text="Regelstrategie – absolute Prioritäten und Zeitfenster",font=("Segoe UI",11,"bold")).pack(anchor="w",pady=(0,8))
        self.strategy_enabled=tk.BooleanVar(value=bool(self.engine.rule_strategy.get("enabled",True)))
        ttk.Checkbutton(box,text="Regelstrategie aktiv",variable=self.strategy_enabled).pack(anchor="w",pady=4)
        ttk.Label(box,text="Priorität 1 = höchste, 5 = Reserve. Jede Quelle und jeder Erzeuger hat ein gemeinsames Einsatzfenster mit Datum/Uhrzeit. Quellentemperaturgrenzen sperren die Quelle außerhalb des zulässigen Bereichs. Doppelklick öffnet die Komponente.",wraplength=1000,justify="left").pack(anchor="w",pady=(0,8))
        columns=("name","prio","run_start","run_end","tmin","tmax")
        self.strategy_tree=ttk.Treeview(box,columns=columns,show="headings",height=16)
        headings={"name":"Quelle / Erzeuger","prio":"Prio","run_start":"Einsatz von","run_end":"Einsatz bis","tmin":"T Quelle min °C","tmax":"T Quelle max °C"}
        widths={"name":220,"prio":60,"run_start":190,"run_end":190,"tmin":115,"tmax":115}
        for col in columns:
            self.strategy_tree.heading(col,text=headings[col]);self.strategy_tree.column(col,width=widths[col],anchor="w" if col=="name" else "center")
        self.strategy_tree.pack(fill="both",expand=True)
        self.strategy_tree.bind("<Double-1>",self._edit_strategy_priority)
        buttons=ttk.Frame(box);buttons.pack(anchor="w",pady=6)
        ttk.Button(buttons,text="Komponente bearbeiten",command=self._edit_selected_strategy_component).pack(side="left",padx=(0,6))
        ttk.Button(buttons,text="Regelstrategie speichern",command=self.save_strategy).pack(side="left")
        self._refresh_strategy_tree()

    def _edit_selected_strategy_component(self,event=None):
        sel=self.strategy_tree.selection()
        if not sel:return
        cid=sel[0]
        if cid.startswith("group_"):return
        self.edit_component_by_id(cid)
        self._refresh_strategy_tree()

    def _refresh_strategy_tree(self):
        if not hasattr(self,"strategy_tree"): return
        self.strategy_tree.delete(*self.strategy_tree.get_children())
        sources=[]; generators=[]
        for c in self.engine.components:
            if not c.aktiv: continue
            if c.kind=="Quelle": sources.append(c)
            elif c.kind in {"WP","Gas","PtH","PV"}: generators.append(c)
        for group,items in (("QUELLEN",sources),("ERZEUGER",generators)):
            if items:
                self.strategy_tree.insert("","end",iid=f"group_{group}",values=(group,"","","","",""),tags=("group",))
            for c in sorted(items,key=lambda q:(max(1,min(5,int(q.prio))),q.id)):
                vals=(c.id,max(1,min(5,int(c.prio))),c.runtime_start or "—",c.runtime_end or "—",("—" if c.source_temp_min is None else c.source_temp_min),("—" if c.source_temp_max is None else c.source_temp_max))
                self.strategy_tree.insert("","end",iid=c.id,values=vals)

    def _edit_strategy_priority(self,event=None):
        self._edit_selected_strategy_component(event)

    def save_strategy(self):
        self.engine.rule_strategy={**self.engine.rule_strategy,"enabled":self.strategy_enabled.get()}
        self.engine.results=pd.DataFrame()
        self._refresh_strategy_tree()
        self.status.configure(text="Regelstrategie gespeichert. Einsatzfenster und Quellentemperaturgrenzen werden je Komponente ausgewertet.")

    def edit_strategy(self):
        # Rückwärtskompatibler Aufruf: zum unteren Register wechseln.
        self.nb.select(self.strategy_tab)

    def edit_connection(self):
        sel=self.vt.selection()
        if not sel:
            messagebox.showinfo("Rohrparameter","Bitte zuerst eine Verbindung auswählen.");return
        c=next((x for x in self.engine.connections if x.id==sel[0]),None)
        if c is None:return
        win=tk.Toplevel(self.parent);win.title(f"Rohrparameter – {c.id}");self.configure_toplevel(win);win.transient(self.parent);win.grab_set()
        fields=[("Rohrlänge [m]","length_m",c.length_m),("Innendurchmesser [mm]","diameter_mm",c.diameter_mm),("Absolute Rauheit [mm]","roughness_mm",c.roughness_mm)]
        vars_={}
        ttk.Label(win,text="Nennweite (DN – Auswahl setzt typischen Innendurchmesser)").grid(row=0,column=0,sticky="w",padx=8,pady=5)
        dn_values={"Manuell":None,"DN 10":10.0,"DN 15":16.0,"DN 20":21.0,"DN 25":27.0,"DN 32":35.0,"DN 40":41.0,"DN 50":53.0,"DN 65":68.0,"DN 80":84.0,"DN 100":105.0,"DN 125":130.0,"DN 150":155.0,"DN 200":204.0}
        dn=tk.StringVar(value="Manuell");dn_combo=ttk.Combobox(win,textvariable=dn,values=list(dn_values),state="readonly",width=14);dn_combo.grid(row=0,column=1,padx=8,pady=5)
        for r,(label,key,value) in enumerate(fields,1):
            ttk.Label(win,text=label).grid(row=r,column=0,sticky="w",padx=8,pady=5)
            var=tk.StringVar(value=str(value));vars_[key]=var;ttk.Entry(win,textvariable=var,width=16).grid(row=r,column=1,padx=8,pady=5)
        def apply_dn(_event=None):
            val=dn_values.get(dn.get())
            if val is not None:vars_["diameter_mm"].set(str(val))
        dn_combo.bind("<<ComboboxSelected>>",apply_dn)
        ttk.Label(win,text="DN ist eine Nennweite; der tatsächliche Innendurchmesser hängt von Rohrwerkstoff und Wandstärke ab. Die Werte sind typische Näherungen.\nWasser: temperaturabhängige Dichte/Viskosität. Einzelverluste und Höhenunterschiede noch nicht enthalten.",wraplength=430,justify="left").grid(row=4,column=0,columnspan=2,sticky="w",padx=8,pady=5)
        def save():
            try:
                length=float(vars_["length_m"].get().replace(",","."));diam=float(vars_["diameter_mm"].get().replace(",","."));rough=float(vars_["roughness_mm"].get().replace(",","."))
                if length<0 or diam<=0 or rough<0:raise ValueError
                c.length_m=length;c.diameter_mm=diam;c.roughness_mm=rough
                self.engine.results=pd.DataFrame();self.engine.connection_results=pd.DataFrame()
                self._populate();win.destroy()
            except ValueError:messagebox.showerror("Rohrparameter","Länge und Rauheit müssen ≥ 0, der Innendurchmesser muss > 0 sein.",parent=win)
        ttk.Button(win,text="Speichern",command=save).grid(row=5,column=0,padx=8,pady=8);ttk.Button(win,text="Abbrechen",command=win.destroy).grid(row=5,column=1,padx=8,pady=8)

    def delete_connection(self, event=None):
        sel=self.vt.selection()
        cid=sel[0] if sel else self.selected_connection
        if not cid:return
        self.engine.connections=[c for c in self.engine.connections if c.id!=cid]
        self.selected_connection=None
        self._populate();self.draw()
    def toggle_connection(self):
        sel=self.vt.selection()
        if not sel:return
        for c in self.engine.connections:
            if c.id==sel[0]:c.active=not c.active
        self._populate();self.draw()

    def show_validation_report(self):
        issues=self.engine.simulation_issues()
        warnings=self.engine.validate() if not self.engine.inputs.empty else []
        win=tk.Toplevel(self.parent);win.title("Modellprüfung");self.configure_toplevel(win)
        win.geometry("860x480");win.minsize(600,300);win.transient(self.parent)
        heading="Simulation noch nicht startbereit" if issues else "Keine fehlenden Pflichtangaben gefunden"
        ttk.Label(win,text=heading,font=("Segoe UI",12,"bold"),padding=10).pack(anchor="w")
        table_frame=ttk.Frame(win,padding=(10,0));table_frame.pack(fill="both",expand=True)
        table=ttk.Treeview(table_frame,columns=("status","detail"),show="headings",selectmode="browse")
        table.heading("status",text="Art");table.heading("detail",text="Einstellung / Hinweis")
        table.column("status",width=110,stretch=False);table.column("detail",width=690,stretch=True)
        scroll=ttk.Scrollbar(table_frame,orient="vertical",command=table.yview)
        table.configure(yscrollcommand=scroll.set);table.pack(side="left",fill="both",expand=True);scroll.pack(side="right",fill="y")
        for issue in issues:table.insert("","end",values=("Fehlt",issue))
        for warning in warnings:table.insert("","end",values=("Hinweis",warning))
        if not self.engine.inputs.empty:
            demand_column=_col(self.engine.inputs,"Bedarf","Wärmebedarf","Lastgang")
            outdoor_column=_col(self.engine.inputs,"T_aussen","Außentemperatur")
            target_column=_col(self.engine.inputs,"T_Ziel_Netz","Netzvorlauf Soll","Vorlauf Soll")
            if demand_column:
                demand=pd.to_numeric(self.engine.inputs[demand_column],errors="coerce").fillna(0)
                outdoors=pd.to_numeric(self.engine.inputs[outdoor_column],errors="coerce") if outdoor_column else pd.Series([10]*len(demand))
                targets=pd.to_numeric(self.engine.inputs[target_column],errors="coerce") if target_column else pd.Series([55]*len(demand))
                month_names=("Jan","Feb","Mär","Apr","Mai","Jun","Jul","Aug","Sep","Okt","Nov","Dez")
                timestamp_column=_col(self.engine.inputs,"Datum","Zeit","Timestamp","DateTime")
                if timestamp_column:
                    timestamps=pd.to_datetime(self.engine.inputs[timestamp_column],errors="coerce")
                else:
                    timestamps=pd.Series(pd.date_range("2025-01-01",periods=len(demand),freq="h"))
                for month in range(1,13):
                    mask=timestamps.dt.month.eq(month)
                    if not mask.any():continue
                    demand_month=demand.loc[mask].mean() if demand.loc[mask].notna().any() else 0
                    outside=float(outdoors.loc[mask].mean()) if outdoors.loc[mask].notna().any() else 10
                    target=float(targets.loc[mask].mean()) if targets.loc[mask].notna().any() else 55
                    generators=[]
                    if any(c.kind=="Solarthermie" or "solarthermie" in _n(c.id+" "+c.typ) for c in self.engine.components if c.aktiv):generators.append("Solarthermie")
                    if any(c.kind=="WP" and c.aktiv for c in self.engine.components):generators.append("Wärmepumpe")
                    if any(c.kind=="Gas" and c.aktiv for c in self.engine.components):generators.append("Gaskessel")
                    probable=" / ".join(generators) if generators else "kein Erzeuger konfiguriert"
                    table.insert("","end",values=(month_names[month-1],f"Bedarf {demand_month:.0f} kW | Außen {outside:.1f} °C | Soll {target:.1f} °C | voraussichtlich {probable}"))
        if not issues and not warnings:table.insert("","end",values=("OK","Keine Hinweise zur Konfiguration."))
        buttons=ttk.Frame(win,padding=10);buttons.pack(fill="x")
        def refresh():
            win.destroy();self.show_validation_report()
        ttk.Button(buttons,text="Aktualisieren",command=refresh).pack(side="left")
        ttk.Button(buttons,text="Schließen",command=win.destroy).pack(side="right")

    def run(self):
        if self.engine.simulation_issues():
            self.show_validation_report();return
        self.cancel.clear();self.progress.configure(value=0);self.status.configure(text="Simulation läuft …")
        self.animation_window=tk.Toplevel(self.parent);self.animation_window.title("COPernikus berechnet");self.configure_toplevel(self.animation_window)
        self.animation_window.geometry("360x210");self.animation_window.resizable(False,False)
        self.animation_window.configure(bg="#090f1a");self.animation_window.transient(self.parent)
        tk.Label(self.animation_window,text="COPernikus 8760",bg="#090f1a",fg="#eef5f7",font=("Segoe UI",16,"bold")).pack(pady=(18,4))
        tk.Label(self.animation_window,text="Die Wärme wird gerade um die Sonne sortiert…",bg="#090f1a",fg="#d99a55",font=("Segoe UI",9)).pack(pady=(0,10))
        orbit=tk.Canvas(self.animation_window,width=280,height=70,bg="#090f1a",highlightthickness=0);orbit.pack()
        orbit.create_oval(112,17,168,53,outline="#69a9c5",width=2)
        orbit.create_oval(130,27,150,47,fill="#d99a55",outline="#f7d08d",width=2)
        dots=[]
        dots.append(orbit.create_oval(108,31,116,39,fill="#69a9c5",outline=""))
        dots.append(orbit.create_oval(164,31,172,39,fill="#d99a55",outline=""))
        angle=[0]
        def animate():
            if not hasattr(self,"animation_window") or not self.animation_window.winfo_exists():return
            angle[0]=(angle[0]+8)%360
            cx,cy=140,35;r=54
            import math
            x=cx+r*math.cos(math.radians(angle[0]));y=cy+r*math.sin(math.radians(angle[0]))*.55
            orbit.coords(dots[0],x-4,y-4,x+4,y+4)
            x2=cx-r*math.cos(math.radians(angle[0]));y2=cy-r*math.sin(math.radians(angle[0]))*.55
            orbit.coords(dots[1],x2-4,y2-4,x2+4,y2+4)
            orbit.after(60,animate)
        animate()
        def progress(done,total):self.parent.after(0,lambda:self.progress.configure(value=100*done/max(1,total)))
        def worker():
            try:r=self.engine.run(progress,self.cancel);self.parent.after(0,lambda:self.done(r,None))
            except Exception as e:
                technical=str(e).strip()
                message=f"Interner Berechnungsfehler ({type(e).__name__}): {technical}"
                details=traceback.format_exc()
                self.parent.after(0,lambda message=message,details=details:self.done(None,(message,details)))
        threading.Thread(target=worker,daemon=True).start()
    def done(self,r,error):
        if getattr(self,"animation_window",None) and self.animation_window.winfo_exists():
            self.animation_window.destroy();self.animation_window=None
        if error:
            messagebox.showerror("Simulation nicht ausführbar",error[0],parent=self.parent);return
        self.update_kpis(r)
        self.plot();self.fill_results();self.fill_ports();self.status.configure(text=f"Simulation beendet: {len(r)} Stunden berechnet.");self.nb.select(self.dash)
        if self.engine.warnings:messagebox.showwarning("Modellhinweise","\n".join("• "+w for w in self.engine.warnings[:10]))
    def update_kpis(self,df):
        if df is None or df.empty:return
        total_demand=float(df["Bedarf_original"].fillna(0).sum()) if "Bedarf_original" in df else 0.0
        supplied=float(df["Bedarf_gedeckt [kW]"].fillna(0).sum()) if "Bedarf_gedeckt [kW]" in df else 0.0
        renewable=0.0
        for col in ("WP_Quelle_Luft [kW]","WP_Quelle_Geo/Sole [kW]","WP_Quelle_Wasser [kW]","WP_Quelle_Solarthermie [kW]","Solarthermie_P [kW]"):
            if col in df:renewable+=float(df[col].fillna(0).sum())
        gas_total=float(df["Gas_P [kW]"].fillna(0).sum()) if "Gas_P [kW]" in df else 0.0
        renewable_share=100.0*renewable/max(1.0,renewable+gas_total)
        peak=float(df["Bedarf_original"].fillna(0).max()) if "Bedarf_original" in df else 0.0
        gas_mwh=float(df["Gas_P [kW]"].fillna(0).sum()/1000.0) if "Gas_P [kW]" in df else 0.0
        co2_t=gas_mwh*0.201
        self.kpi_values["wärmebedarf"].configure(text=f"{total_demand/1_000_000.0:,.2f} GWh")
        self.kpi_values["energieversorgung"].configure(text=f"{supplied/1_000_000.0:,.2f} GWh")
        self.kpi_values["erneuerbar"].configure(text=f"{renewable_share:.1f} %")
        self.kpi_values["leistung"].configure(text=f"{peak:,.0f} kW")
        self.kpi_values["co2"].configure(text=f"{co2_t:,.1f} t/a")

    def plot(self):
        for ax in self.axes.flat:
            ax.clear();ax.set_axis_on();ax.set_facecolor(COPERNIKUS_COLORS["panel"])
        df=self.engine.results
        if df.empty:
            for ax in self.axes.flat:ax.set_axis_off();ax.text(.5,.5,"Simulation ausführen",ha="center",va="center",transform=ax.transAxes)
            self.fc.draw_idle();return
        try:s=max(1,int(float(self.start.get())));h=max(1,int(float(self.hours.get())))
        except Exception:s,h=1,len(df)
        v=df.iloc[min(len(df),s-1):min(len(df),s-1+h)];x=v["Stunde"]
        ax=self.axes.flat[0];wp=v["WP_P [kW]"].fillna(0).to_numpy();gas=v["Gas_P [kW]"].fillna(0).to_numpy();pth=v["PtH_P [kW]"].fillna(0).to_numpy()
        ax.fill_between(x,0,wp,label="WP",alpha=.6);ax.fill_between(x,wp,wp+gas,label="Gas",alpha=.6);ax.fill_between(x,wp+gas,wp+gas+pth,label="PtH",alpha=.45);ax.plot(x,v["Bedarf_original"],color="#e8eff4",label="Bedarf",lw=1.1);ax.set_title("Leistung: Bedarf und Erzeugung");ax.set_ylabel("kW");ax.grid(alpha=.25);ax.legend(fontsize=8)
        ax=self.axes.flat[1];tot=[df["WP_P [kW]"].sum(),df["Gas_P [kW]"].sum(),df["PtH_P [kW]"].sum()]
        if sum(tot)>0:
            parts=[(name,val) for name,val in zip(["WP","Gas","PtH"],tot) if val>1e-9]
            ax.pie([v for _,v in parts],labels=[n for n,_ in parts],autopct="%1.1f%%",colors=["#d99a55","#69a9c5","#74a18a"],textprops={"fontsize":8,"color":"#e8eff4"},pctdistance=.65,labeldistance=1.08)
            ax.set_title("Erzeugungsanteile")
        else:ax.set_axis_off();ax.text(.5,.5,"Keine Erzeugung",ha="center",va="center",transform=ax.transAxes)
        ax=self.axes.flat[2]
        if "Speicher_T_oben [°C]" in v: ax.plot(x,v["Speicher_T_oben [°C]"],label="oben")
        if "Speicher_T_mittel [°C]" in v: ax.plot(x,v["Speicher_T_mittel [°C]"],label="Mittel")
        if "Speicher_T_unten [°C]" in v: ax.plot(x,v["Speicher_T_unten [°C]"],label="unten")
        if not any(k in v for k in ["Speicher_T_oben [°C]","Speicher_T_mittel [°C]","Speicher_T_unten [°C]"]): ax.plot(x,v["Speicher_T [°C]"],label="Speicher T")
        ax.set_title("Speichertemperaturen – Schichtenmodell");ax.set_ylabel("°C");ax.grid(alpha=.25);ax.legend(fontsize=8)
        ax=self.axes.flat[3];ax.plot(x,v["T_VL [°C]"],label="VL Ist");ax.plot(x,v["T_Ziel_Netz [°C]"],label="VL Soll/Fahrkurve");ax.plot(x,v["T_RL [°C]"],label="RL");ax.set_title("Netztemperaturen");ax.set_ylabel("°C");ax.grid(alpha=.25);ax.legend(fontsize=8)
        ax=self.axes.flat[4];ax.plot(x,v["T_aussen [°C]"],label="T außen");ax.plot(x,v["T_Quelle_Geothermie [°C]"],label="T Geo ungestört")
        if "Geothermie_Bodentemperatur [°C]" in v:ax.plot(x,v["Geothermie_Bodentemperatur [°C]"],label="T Bohrfeld")
        ax.set_title("Umwelt und Geothermie-Speicher");ax.set_ylabel("°C");ax.grid(alpha=.25);ax.legend(fontsize=8)
        ax=self.axes.flat[5];ax.plot(x,v["Bedarf_gedeckt [kW]"],label="gedeckt");ax.plot(x,v["Bedarf_offen [kW]"],label="offen");ax.set_title("Wärme-Bedarfsdeckung");ax.set_ylabel("kW");ax.grid(alpha=.25);ax.legend(fontsize=8)
        ax=self.axes.flat[6]
        for col,label in [("PV_Erzeugung [kW]","PV erzeugt"),("WP_Strom [kW]","WP-Strom"),("PtH_Strom [kW]","PtH"),("Pumpen_Strom [kW]","Pumpen"),("Stromverbraucher [kW]","weitere Verbraucher"),("Batterie_Ladung [kW]","Batterie laden"),("Batterie_Entladung [kW]","Batterie liefern"),("Netzbezug [kW]","Netzbezug"),("Netzeinspeisung [kW]","Einspeisung")]:
            if col in v: ax.plot(x,v[col],label=label,lw=1)
        ax.set_title("Elektrische Leistungsbilanz");ax.set_ylabel("kW");ax.grid(alpha=.25);ax.legend(fontsize=7)
        if "Netz_verfuegbar" in v and not bool(v["Netz_verfuegbar"].any()):
            ax.text(.99,.98,"Kein Netzbauteil: Restbedarf ungedeckt",ha="right",va="top",transform=ax.transAxes,fontsize=8,color="#dc2626")
        ax=self.axes.flat[7]
        if "Batterie_SOC [%]" in v and v["Batterie_SOC [%]"].notna().any():
            ax.plot(x,v["Batterie_SOC [%]"],label="Ladezustand",color="#15803d")
            ax.set_ylim(0,100);ax.set_ylabel("%")
        else:
            ax.text(.5,.5,"Keine Batterie aktiv",ha="center",va="center",transform=ax.transAxes)
        ax.set_title("Batteriespeicher – Ladezustand");ax.grid(alpha=.25);ax.legend(fontsize=8) if ax.lines else None
        annual=self.engine.results.copy()
        if "Datum" in annual:
            annual["Datum"] = pd.to_datetime(annual["Datum"],errors="coerce")
        else:
            annual["Datum"] = pd.date_range("2025-01-01",periods=len(annual),freq="h")
        annual=annual.dropna(subset=["Datum"]).set_index("Datum")
        ax=self.axes.flat[8]
        if not annual.empty:
            monthly=annual.resample("MS").sum(numeric_only=True)
            for col,label in [("Bedarf_original","Bedarf"),("WP_P [kW]","Wärmepumpen"),("Gas_P [kW]","Gas"),("Solarthermie_P [kW]","Solarthermie"),("Speicher_Ladung [kW]","Speicher laden"),("Speicher_Entladung [kW]","Speicher entladen")]:
                if col in monthly:ax.plot(monthly.index,monthly[col],marker="o",markersize=3,label=label)
            ax.set_title("Jahresverlauf – Monatswärme [kWh]");ax.set_ylabel("kWh/Monat");ax.grid(alpha=.25);ax.legend(fontsize=7)
            ax.tick_params(axis="x",labelrotation=30)
        else:
            ax.set_axis_off();ax.text(.5,.5,"Keine Datumswerte",ha="center",va="center",transform=ax.transAxes)
        ax=self.axes.flat[9]
        source_cols=[("WP_Quelle_Luft [kW]","Luft"),("WP_Quelle_Geo/Sole [kW]","Geo / Sole"),("WP_Quelle_Wasser [kW]","Wasser"),("WP_Quelle_Solarthermie [kW]","Solarthermie")]
        source_labels=[label for col,label in source_cols if col in self.engine.results and float(self.engine.results[col].fillna(0).sum())>1e-9]
        source_values=[max(0.0,float(self.engine.results[col].fillna(0).sum())) for col,label in source_cols if col in self.engine.results and float(self.engine.results[col].fillna(0).sum())>1e-9]
        if sum(source_values)>1e-9:
            ax.pie(source_values,labels=source_labels,autopct="%1.1f%%",colors=["#69a9c5","#74a18a","#d99a55","#b86f38"],textprops={"fontsize":8,"color":"#e8eff4"},pctdistance=.68,labeldistance=1.08)
            ax.set_title("Umweltquellen – Jahresanteile")
        else:
            ax.set_axis_off();ax.text(.5,.5,"Keine Umweltwärme erfasst",ha="center",va="center",transform=ax.transAxes)
        for ax in self.axes.flat:ax.set_xlabel("Stunde")
        self.axes.flat[8].set_xlabel("Monat")
        self.axes.flat[9].set_xlabel("")
        for ax in self.axes.flat:
            ax.set_facecolor(COPERNIKUS_COLORS["panel"])
            ax.title.set_color(COPERNIKUS_COLORS["text"])
            ax.xaxis.label.set_color(COPERNIKUS_COLORS["muted"])
            ax.yaxis.label.set_color(COPERNIKUS_COLORS["muted"])
            ax.tick_params(colors=COPERNIKUS_COLORS["muted"])
            for spine in ax.spines.values():spine.set_color(COPERNIKUS_COLORS["line"])
        self.fig.patch.set_facecolor(COPERNIKUS_COLORS["bg"])
        self.fig.suptitle("COPernikus 8760 – Technisches Dashboard",color=COPERNIKUS_COLORS["text"],fontsize=14,fontweight="bold")
        self.fc.draw_idle()
    def fill_results(self):
        df=self.engine.results
        if df.empty:return
        cols=[c for c in ["Stunde","Bedarf_original","Bedarf_gedeckt [kW]","Bedarf_offen [kW]","WP_P [kW]","Gas_P [kW]","PtH_P [kW]","WP_Strom [kW]","COP [-]","WP_PI_Mittelwert Betrieb [%]","WP_PI_Lastgang [%]","WP_Taktanteil [%]","Speicher_T [°C]","Speicherinhalt [kWh]","T_VL [°C]","T_RL [°C]"] if c in df]
        self.rt.delete(*self.rt.get_children());self.rt["columns"]=cols
        for c in cols:self.rt.heading(c,text=c);self.rt.column(c,width=130,stretch=False)
        for _,r in df.head(400).iterrows():self.rt.insert("","end",values=["" if pd.isna(r[c]) else round(float(r[c]),3) if isinstance(r[c],(float,int,np.floating,np.integer)) else r[c] for c in cols])
        pi_column="WP_PI_Lastgang [%]"
        pi_weights=df.loc[df[pi_column].notna(),"WP_PI_Gewicht [kW]"] if pi_column in df and "WP_PI_Gewicht [kW]" in df else pd.Series(dtype=float)
        pi_values=df.loc[df[pi_column].notna(),pi_column] if pi_column in df else pd.Series(dtype=float)
        pi_weighted=float(np.average(pi_values,weights=pi_weights)) if not pi_values.empty and pi_weights.sum()>0 else np.nan
        pi_summary=f" | WP-PI lastganggewichtet: {pi_weighted:.1f}%" if np.isfinite(pi_weighted) else ""
        pi_mean=float(df["WP_PI_Mittelwert Betrieb [%]"].mean()) if "WP_PI_Mittelwert Betrieb [%]" in df else np.nan
        pi_mean_summary=f" | WP-PI Mittelwert: {pi_mean:.1f}%" if np.isfinite(pi_mean) else ""
        self.summary.configure(text=f"Stunden: {len(df)} | Bedarf: {df['Bedarf_original'].sum():,.1f} kWh | gedeckt: {df['Bedarf_gedeckt [kW]'].sum():,.1f} kWh | offen: {df['Bedarf_offen [kW]'].sum():,.1f} kWh | WP-Strom: {df['WP_Strom [kW]'].sum():,.1f} kWh{pi_mean_summary}{pi_summary}".replace(",","."))
    def export(self):
        if self.engine.results.empty:messagebox.showinfo("Export","Bitte zuerst simulieren.");return
        p=filedialog.asksaveasfilename(initialdir=str(OUTPUT_DIR),defaultextension=".csv",initialfile="Simulation_Ergebnisse.csv",filetypes=[("CSV-Ergebnisse","*.csv")])
        if p:
            try:self.engine.export(p);self.engine.port_results.to_csv(str(Path(p).with_name(Path(p).stem+"_Portwerte.csv")),index=False,sep=";",decimal=",",encoding="utf-8-sig");messagebox.showinfo("Export",f"Ergebnisse gespeichert:\n{p}\nPortwerte werden separat als CSV gespeichert.")
            except Exception as e:messagebox.showerror("Export",str(e))

def create_simulation(parent):
    """Erzeugt den Simulations-Tab in einem bestehenden ttk.Frame."""
    return SimulationTab(parent)

if __name__=="__main__":
    root=tk.Tk();root.title("COPernikus 8760 – In medio vero omnium residet Sol")
    root.geometry("1600x950");root.minsize(1180,720);root.configure(bg=COPERNIKUS_COLORS["bg"])
    frame=ttk.Frame(root);frame.pack(fill="both",expand=True)
    create_simulation(frame)
    root.mainloop()
