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

## Hinweise

- Ein neu angelegter Gaskessel erhält 110 °C als voreingestellte maximale Vorlauftemperatur; vorhandene Projekte bleiben unverändert. Die reale Anlage muss dafür geeignet sein.
- Im Wärmepumpen-Dialog zeigt `WP empfehlen…` eine überschlägige Vorauswahl anhand des Lastgangs und angeschlossener Quellen. Herstellerdaten, Quellleistung und notwendige Nachheizung müssen für die Auslegung gesondert geprüft werden.
- Die Standortkarte verwendet die GeoBasiskarte des BKG und benötigt Netzwerkzugriff. Wenn die Karte nicht erreichbar ist, können Breiten- und Längengrad manuell eingegeben werden.

## Projektstruktur

- `apps/simulation/Simulation.py` - Simulation, UI und Jahresauswertung
- `apps/simulation/wp_catalog.py` - Hersteller-/Modellkennfelder
- `apps/simulation/input/` - Beispielprojekt und 8760-h-Zeitreihen
- `apps/simulation/output/` - erzeugte Ergebnisse
- `build/simulation/` - PyInstaller-Konfiguration
