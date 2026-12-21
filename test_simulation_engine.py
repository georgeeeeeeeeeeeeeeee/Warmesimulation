"""Kleine Regressionstests für den Python-Simulationskern.
Ausführen im Projektordner: python -m unittest test_simulation_engine.py
"""
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
import numpy as np
import pandas as pd
from apps.simulation.Simulation import Component, Connection, SimulationEngine
from apps.simulation.wp_catalog import performance_at

class SimulationEngineTests(unittest.TestCase):
    def make_engine(self, n=24):
        e = SimulationEngine()
        e.inputs = pd.DataFrame({
            'Stunde': np.arange(1, n + 1),
            'Bedarf': np.full(n, 100.0),
            'T_aussen': np.full(n, 5.0),
            'Solarstrahlung': np.zeros(n),
            'T_Quelle_Geothermie': np.full(n, 10.0),
            'T_Ziel_Netz': np.full(n, 55.0),
            'T_Rueck_Netz': np.full(n, 35.0),
        })
        e.components = [
            Component('Quelle_Luft', 'Quelle', True, 1, p_max_out=1000, m_dot_nom=20, t_max_out=10),
            Component('WP1', 'WP', True, 1, p_max_out=1000, m_dot_nom=20, t_max_out=60),
            Component('Verbraucher', 'Verbraucher', True, 1, p_max_out=1000, m_dot_nom=20, t_max_out=60),
        ]
        e.connections = [
            Connection('V1', 'Quelle_Luft', 'VL', 'WP1', 'SRC_VL'),
            Connection('V2', 'WP1', 'SNK_VL', 'Verbraucher', 'VL'),
        ]
        return e

    def test_heat_pump_supplies_demand(self):
        e = self.make_engine()
        r = e.run()
        self.assertEqual(len(r), 24)
        self.assertTrue((r['WP_P [kW]'] > 0).all())
        self.assertTrue((r['Bedarf_offen [kW]'] < 1e-6).all())
        self.assertTrue((r['WP_Strom [kW]'] > 0).all())
        self.assertTrue((r['COP [-]'] > 1).all())

    def test_electrical_and_heat_balance(self):
        e = self.make_engine(1)
        r = e.run().iloc[0]
        self.assertAlmostEqual(r['WP_P [kW]'], r['WP_Strom [kW]'] * r['COP [-]'], places=5)
        self.assertAlmostEqual(r['Bedarf_gedeckt [kW]'] + r['Bedarf_offen [kW]'], r['Bedarf_original'], places=5)

    def test_hot_boiler_mixes_low_temperature_wp_to_network_target(self):
        wp_heat=SimulationEngine.max_low_temperature_heat_for_mix(
            remaining_heat_kw=100.0,supply_points=[],wp_outlet_c=60.0,
            gas_outlet_c=125.0,return_c=35.0,target_c=90.0,
        )
        gas_heat=100.0-wp_heat
        wp_flow=wp_heat/(60.0-35.0)
        gas_flow=gas_heat/(125.0-35.0)
        mixed_temperature=(wp_flow*60.0+gas_flow*125.0)/(wp_flow+gas_flow)
        self.assertGreater(wp_heat,0.0)
        self.assertLess(wp_heat,100.0)
        self.assertAlmostEqual(mixed_temperature,90.0,places=5)

    def test_consumer_monthly_and_outdoor_supply_curves(self):
        consumer=Component('Verbraucher', 'Verbraucher', True, 1, p_max_out=1000,
                           temperature_curve_mode='fixed',
                           monthly_supply_temperatures='75;76;77;78;79;80;81;82;83;84;85;90')
        timestamp=pd.Timestamp('2025-01-15 12:00')
        self.assertAlmostEqual(SimulationEngine.consumer_supply_temperature(consumer,timestamp,5.0),75.0)
        consumer.temperature_curve_mode='outdoor'
        consumer.outdoor_reference_c=10.0
        consumer.outdoor_supply_slope_c_per_k=1.5
        consumer.outdoor_min_supply_c=75.0
        consumer.outdoor_max_supply_c=90.0
        self.assertAlmostEqual(SimulationEngine.consumer_supply_temperature(consumer,timestamp,-10.0),90.0)
        self.assertAlmostEqual(SimulationEngine.consumer_supply_temperature(consumer,timestamp,20.0),75.0)

    def test_network_supply_uses_return_water_bypass(self):
        mixed, bypass = SimulationEngine.mix_network_supply(
            [(100.0, 60.0), (500.0, 125.0)], 35.0, 90.0
        )
        self.assertAlmostEqual(mixed, 90.0, places=5)
        self.assertGreater(bypass, 0.0)

    def test_no_excel_workbook_needed(self):
        e = self.make_engine(2)
        e.run()
        self.assertFalse(e.results.empty)
        self.assertIn('WP_P [kW]', e.results.columns)
        self.assertFalse(e.port_results.empty)

    def test_selected_model_drives_cop_and_performance_index(self):
        e = self.make_engine(2)
        e.inputs['Bedarf'] = np.full(2, 0.1)
        e.components[1].manufacturer = 'Viessmann'
        e.components[1].model = 'Vitocal 300-G ie 06'
        e.components[1].source_type = 'Sole/Wasser'
        e.components[1].p_max_out = 9.3
        e.components[1].p_min_kw = 1.8
        result = e.run()
        self.assertIn('WP1_PI [%]', result.columns)
        self.assertIn('WP_PI_Lastgang [%]', result.columns)
        self.assertTrue(result['WP_PI_Lastgang [%]'].notna().all())
        self.assertTrue((result['COP [-]'] > 1).all())
        self.assertTrue((result['WP_Taktanteil [%]'] < 100).all())
        self.assertTrue((result['WP_P [kW]'] <= 0.1 + 1e-6).all())

    def test_catalog_interpolates_with_bounded_extrapolation(self):
        inside = performance_at('Viessmann', 'Vitocal 300-G ie 06', 25.0, 70.0)
        near_edge = performance_at('Viessmann', 'Vitocal 300-G ie 06', 30.0, 75.0)
        outside = performance_at('Viessmann', 'Vitocal 300-G ie 06', 31.0, 75.0)
        self.assertIsNotNone(inside)
        self.assertTrue(near_edge['extrapolated'])
        self.assertIsNone(outside)

    def test_air_source_model_works_without_source_component(self):
        e = self.make_engine(2)
        e.components = [component for component in e.components if component.kind != 'Quelle']
        e.connections = [connection for connection in e.connections if connection.from_component != 'Quelle_Luft']
        pump = next(component for component in e.components if component.kind == 'WP')
        pump.manufacturer = 'Viessmann'
        pump.model = 'Vitocal 250-A Typ 10 230V'
        pump.source_type = 'Luft/Wasser'
        result = e.run()
        self.assertTrue((result['WP_P [kW]'] > 0).all())
        self.assertTrue((result['WP_Quelle_Luft [kW]'] > 0).all())
        self.assertTrue(result['WP_PI_Lastgang [%]'].notna().all())

    def test_air_model_ignores_incompatible_connected_geo_source(self):
        e = self.make_engine(1)
        source = e.components[0]
        source.id = 'Quelle_Geothermie'
        e.inputs['T_aussen'] = [5.0]
        e.inputs['T_Quelle_Geothermie'] = [12.0]
        pump = next(component for component in e.components if component.kind == 'WP')
        pump.manufacturer = 'Viessmann'
        pump.model = 'Vitocal 250-A Typ 10 230V'
        pump.source_type = 'Luft/Wasser'
        result = e.run().iloc[0]
        self.assertGreater(result['WP_Quelle_Luft [kW]'], 0)
        self.assertEqual(result['WP_Quelle_Geo/Sole [kW]'], 0)

    def test_water_source_model_uses_groundwater_series(self):
        e = self.make_engine(1)
        e.components = [component for component in e.components if component.kind != 'Quelle']
        e.connections = [connection for connection in e.connections if connection.from_component != 'Quelle_Luft']
        e.inputs['T_Quelle_Wasser'] = [15.0]
        pump = next(component for component in e.components if component.kind == 'WP')
        pump.manufacturer = '2G'
        pump.model = 'afilia C-90-B-r-6-L'
        pump.source_type = 'Wasser/Wasser'
        pump.p_max_out = 63.0
        result = e.run().iloc[0]
        self.assertGreater(result['WP_Quelle_Wasser [kW]'], 0)
        self.assertGreater(result['WP_PI_Lastgang [%]'], 0)

    def test_shared_source_pool_skips_out_of_range_solar_and_uses_geothermal(self):
        e = SimulationEngine()
        e.inputs = pd.DataFrame({'Bedarf':[100.0],'T_aussen':[5.0],'Solarstrahlung':[0.0],
                                 'T_Quelle_Geothermie':[10.0],'T_Ziel_Netz':[55.0],'T_Rueck_Netz':[35.0]})
        e.components = [
            Component('Quelle_Solarthermie1','Quelle',True,1,p_max_out=1000,t_max_out=60),
            Component('Quelle_Geothermie1','Quelle',True,2,p_max_out=1000,t_max_out=10),
            Component('KnotenQuelleVL','Knoten'),Component('KnotenQuelleRL','Knoten'),
            Component('WP1','WP',True,1,p_max_out=1602,t_max_out=60,manufacturer='2G',model='afilia C-50-G-r-1400',source_type='Wasser/Wasser'),
            Component('Verbraucher1','Verbraucher',True,1,p_max_out=1000,t_max_out=60),
        ]
        e.connections = [
            Connection('S1','Quelle_Solarthermie1','VL','KnotenQuelleVL','NODE_VL'),
            Connection('S2','Quelle_Geothermie1','VL','KnotenQuelleVL','NODE_VL'),
            Connection('S3','KnotenQuelleVL','NODE_VL','WP1','SRC_VL'),
            Connection('S4','WP1','SRC_RL','KnotenQuelleRL','NODE_RL'),
            Connection('S5','KnotenQuelleRL','NODE_RL','Quelle_Solarthermie1','RL'),
            Connection('S6','KnotenQuelleRL','NODE_RL','Quelle_Geothermie1','RL'),
            Connection('S7','WP1','SNK_VL','Verbraucher1','VL'),
            Connection('S8','Verbraucher1','RL','WP1','SNK_RL'),
        ]
        result=e.run().iloc[0]
        self.assertGreater(result['WP_P [kW]'],0)
        self.assertGreater(result['WP_Quelle_Geo/Sole [kW]'],0)
        self.assertEqual(result['WP_Quelle_Solarthermie [kW]'],0)

    def test_hot_load_side_store_discharges_before_heat_pump(self):
        e = SimulationEngine()
        e.inputs = pd.DataFrame({'Bedarf':[100.0],'T_aussen':[5.0],'T_Quelle_Geothermie':[10.0],
                                 'T_Ziel_Netz':[55.0],'T_Rueck_Netz':[35.0]})
        e.components = [
            Component('Quelle_Luft','Quelle',True,1,p_max_out=500,t_max_out=10),
            Component('WP1','WP',True,1,p_max_out=500,t_max_out=60),
            Component('Speicher2','Speicher',True,1,p_max_out=500,t_max_out=60,volume=5,t_init=60,k_loss=0),
            Component('Verbraucher1','Verbraucher',True,1,p_max_out=500,t_max_out=60),
        ]
        e.connections = [
            Connection('H1','Quelle_Luft','VL','WP1','SRC_VL'),
            Connection('H2','WP1','SRC_RL','Quelle_Luft','RL'),
            Connection('H3','WP1','SNK_VL','Speicher2','LEFT_VL'),
            Connection('H4','Speicher2','RIGHT_VL','Verbraucher1','VL'),
            Connection('H5','Verbraucher1','RL','Speicher2','RIGHT_RL'),
            Connection('H6','Speicher2','LEFT_RL','WP1','SNK_RL'),
        ]
        result=e.run().iloc[0]
        self.assertGreater(result['Speicher_Entladung [kW]'],0)
        self.assertEqual(result['WP_P [kW]'],0)
        self.assertAlmostEqual(result['Bedarf_gedeckt [kW]'],100.0)

    def test_geothermal_borefield_extraction_is_limited_and_air_regenerates(self):
        e=SimulationEngine()
        e.inputs=pd.DataFrame({'Bedarf':[100.0],'T_aussen':[20.0],'Solarstrahlung':[0.0],
                               'T_Quelle_Geothermie':[10.0],'T_Ziel_Netz':[55.0],'T_Rueck_Netz':[35.0]})
        geothermal=Component('Quelle_Geothermie1','Quelle',True,1,p_max_out=1000,t_max_out=15,
                             ground_lambda_w_mk=2.2,ground_depth_m=100,ground_borehole_count=10,
                             ground_borehole_spacing_m=8,ground_arrangement='Raster',ground_extraction_w_m=50,
                             ground_regen_max_kw=100,ground_initial_temp_c=10,ground_min_temp_c=0,ground_max_temp_c=18)
        air=Component('Quelle_Luft1','Quelle',True,2,p_max_out=1000,t_max_out=20)
        pump=Component('WP1','WP',True,1,p_max_out=1000,t_max_out=60,manufacturer='2G',model='afilia C-50-G-r-1400',source_type='Wasser/Wasser')
        consumer=Component('Verbraucher1','Verbraucher',True,1,p_max_out=1000,t_max_out=60)
        e.components=[geothermal,air,pump,consumer,Component('KnotenVL','Knoten'),Component('KnotenRL','Knoten')]
        e.connections=[
            Connection('G1','Quelle_Geothermie1','VL','KnotenVL','NODE_VL'),Connection('A1','Quelle_Luft1','VL','KnotenVL','NODE_VL'),
            Connection('S1','KnotenVL','NODE_VL','WP1','SRC_VL'),Connection('S2','WP1','SRC_RL','KnotenRL','NODE_RL'),
            Connection('G2','KnotenRL','NODE_RL','Quelle_Geothermie1','RL'),Connection('A2','KnotenRL','NODE_RL','Quelle_Luft1','RL'),
            Connection('H1','WP1','SNK_VL','Verbraucher1','VL'),Connection('H2','Verbraucher1','RL','WP1','SNK_RL')]
        result=e.run().iloc[0]
        limit=10*100*50/1000.0
        self.assertGreater(result['WP_Quelle_Geo/Sole [kW]'],0)
        self.assertLessEqual(result['WP_Quelle_Geo/Sole [kW]'],limit+1e-6)
        self.assertGreater(result['Geothermie_Regeneration_Luft [kW]'],0)
        self.assertGreaterEqual(result['Quelle_Geothermie1_Bodentemperatur [°C]'],geothermal.ground_min_temp_c)
        self.assertLessEqual(result['Quelle_Geothermie1_Bodentemperatur [°C]'],geothermal.ground_max_temp_c)

    def test_example_timeseries_imports_network_curve_and_ground_reference(self):
        path=Path(__file__).parent/'apps/simulation/input/Lastgang_T_aussen_8760h.csv'
        engine=SimulationEngine()
        engine.import_timeseries(path)
        self.assertEqual(len(engine.inputs),8760)
        self.assertIn('T_Ziel_Netz',engine.inputs.columns)
        self.assertIn('T_Quelle_Geothermie',engine.inputs.columns)
        self.assertEqual(float(engine.inputs['T_Ziel_Netz'].min()),75.0)
        self.assertEqual(float(engine.inputs['T_Ziel_Netz'].max()),90.0)
        self.assertGreaterEqual(float(engine.inputs['T_Quelle_Geothermie'].min()),8.5)
        self.assertLessEqual(float(engine.inputs['T_Quelle_Geothermie'].max()),11.5)

    def test_heat_pump_selection_survives_project_roundtrip(self):
        e = self.make_engine(1)
        pump = next(component for component in e.components if component.kind == 'WP')
        pump.manufacturer = 'Viessmann'
        pump.model = 'Vitocal 300-G ie 06'
        pump.source_type = 'Sole/Wasser'
        pump.p_min_kw = 1.8
        e.site_latitude = 50.91
        e.site_longitude = 14.42
        e.components.extend([Component('PV1','PV',True,1,p_max_out=10),Component('Netz1','Netz',True,2,p_max_out=1000)])
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'project.wsp.json'
            e.save_project(path)
            loaded = SimulationEngine()
            loaded.load_project(path)
        loaded_pump = next(component for component in loaded.components if component.kind == 'WP')
        self.assertEqual(loaded_pump.manufacturer, pump.manufacturer)
        self.assertEqual(loaded_pump.model, pump.model)
        self.assertEqual(loaded_pump.source_type, pump.source_type)
        self.assertEqual(loaded_pump.p_min_kw, pump.p_min_kw)
        self.assertAlmostEqual(loaded.site_latitude,e.site_latitude)
        self.assertAlmostEqual(loaded.site_longitude,e.site_longitude)
        self.assertEqual(next(component for component in loaded.components if component.id=='PV1').prio,1)
        self.assertEqual(next(component for component in loaded.components if component.id=='Netz1').prio,2)

    def test_pv_battery_grid_priority_uses_clear_sky_and_storage(self):
        e = SimulationEngine()
        e.inputs = pd.DataFrame({
            'Datum': pd.date_range('2025-06-21 00:00', periods=24, freq='h'),
            'Stunde': range(1, 25),
            'Bedarf': np.zeros(24),
            'T_aussen': np.full(24, 20.0),
            'Solarstrahlung': [np.nan] * 24,
            'T_Ziel_Netz': np.full(24, 55.0),
            'T_Rueck_Netz': np.full(24, 35.0),
            'EL_Bedarf': [8.0 if hour == 23 else 0.0 for hour in range(24)],
        })
        e.components = [
            Component('PV1', 'PV', True, 1, p_max_out=10.0, tilt_deg=35.0, azimuth_deg=180.0),
            Component('Batterie1', 'Batterie', True, 1, p_max_out=5.0, capacity_kwh=5.0, soc_init_pct=0.0),
            Component('Netz1', 'Netz', True, 2, p_max_out=1000.0),
            Component('EL_Last', 'Stromverbraucher', True, 3, p_max_out=8.0, lastgang='EL_Bedarf'),
            Component('Bus', 'Knoten'),
        ]
        e.connections = [
            Connection('EL1', 'PV1', 'EL_OUT', 'Bus', 'NODE_EL'),
            Connection('EL2', 'Batterie1', 'EL', 'Bus', 'NODE_EL'),
            Connection('EL3', 'Netz1', 'EL_NETZ', 'Bus', 'NODE_EL'),
            Connection('EL4', 'Bus', 'NODE_EL', 'EL_Last', 'EL_IN'),
        ]
        result = e.run()
        noon = result.loc[result['Datum'].dt.hour == 12].iloc[0]
        night = result.loc[result['Datum'].dt.hour == 23].iloc[0]
        self.assertGreater(noon['PV_Erzeugung [kW]'], 0.0)
        self.assertAlmostEqual(noon['Netzbezug [kW]'], 0.0, places=6)
        daylight = result.loc[result['Datum'].dt.hour.between(6, 19)]
        self.assertGreater(daylight['Batterie_Ladung [kW]'].sum(), 0.0)
        self.assertEqual(night['PV_Erzeugung [kW]'], 0.0)
        self.assertGreater(night['Batterie_Entladung [kW]'], 0.0)
        self.assertGreater(night['Netzbezug [kW]'], 0.0)
        self.assertLess(night['Netzbezug [kW]'], 8.0)

if __name__ == '__main__':
    unittest.main(verbosity=2)
