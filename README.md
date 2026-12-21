# Waermesimulation

Eigenständige Python-Wärmesimulation für Wärmepumpe, Gaskessel, Speicher, Geothermie, Luft-/Wasserquellen, Solarthermie, PV und Netzanschluss.

## Start

```powershell
python -m pip install -r requirements.txt
python apps/simulation/Simulation.py
```

## Tests

```powershell
python -m unittest test_simulation_engine.py
```

## Projektstruktur

- `apps/simulation/Simulation.py` - Simulation, UI und Jahresauswertung
- `apps/simulation/wp_catalog.py` - Hersteller-/Modellkennfelder
- `apps/simulation/input/` - Beispielprojekt und 8760-h-Zeitreihen
- `apps/simulation/output/` - erzeugte Ergebnisse
- `build/simulation/` - PyInstaller-Konfiguration
