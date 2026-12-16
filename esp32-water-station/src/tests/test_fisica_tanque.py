import importlib.util
import math
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

f = load_module('fisica_tanque', ROOT/'tank-physics/fisica_tanque.py')
sys.path.insert(0, str(ROOT/'sensors'))
from shared import sensor_fisico as sensor


class PhysicalModelTests(unittest.TestCase):
    def test_sensor_reads_truth_with_noise_without_modifying_truth(self):
        world = f.MundoFisico()
        world.step(360)
        before = world.snapshot()
        with patch.object(sensor, 'http_json', return_value=before):
            s = sensor.SensorFisico('oxygen', seed=7)
            measured = [s.read() for _ in range(100)]
        self.assertTrue(all(x['tankId']=='T001' for x in measured))
        self.assertTrue(all(x['physicalValue']==before['oxygenLevel'] for x in measured))
        self.assertTrue(any(x['value']!=before['oxygenLevel'] for x in measured))
        self.assertEqual(world.snapshot()['oxygenLevel'], before['oxygenLevel'])

    def test_bad_or_unreachable_physics_never_publishes_to_gateway(self):
        with patch.object(sensor, 'http_json', side_effect=OSError('down')) as http:
            with self.assertRaises(OSError):
                sensor.SensorFisico('ph').send_once()
            self.assertEqual(http.call_count, 1)
        with patch.object(sensor, 'http_json', return_value={'tankId':'T001', 'phLevel':7.0}):
            with self.assertRaises(ValueError):
                sensor.SensorFisico('ph').read()

    def test_all_metrics_share_schema(self):
        snap = f.MundoFisico().snapshot()
        with patch.object(sensor, 'http_json', return_value=snap):
            for name, (attr, _, _, _, lo, hi) in sensor.CONFIG.items():
                data = sensor.SensorFisico(name, seed=31).read()
                self.assertGreaterEqual(data['value'], lo)
                self.assertLessEqual(data['value'], hi)
                self.assertEqual(data['physicalValue'], snap[attr])
                self.assertNotEqual(data['sensorId'], '')

    def test_aerator_increases_oxygen_relative_to_no_aerator(self):
        a, b = f.MundoFisico(), f.MundoFisico()
        a.aerator = True
        a.step(3*3600)
        b.step(3*3600)
        self.assertGreater(a.oxygenLevel, b.oxygenLevel)

    def test_pump_dilutes_salinity_relative_to_no_pump(self):
        a, b = f.MundoFisico(), f.MundoFisico()
        a.pump = True
        a.step(4*3600)
        b.step(4*3600)
        self.assertLess(a.salinityLevel, b.salinityLevel)

    def test_feeding_increases_organic_load_and_consumes_oxygen(self):
        a, b = f.MundoFisico(), f.MundoFisico()
        event = {'source':'motor-commander', 'tankId':'T001', 'eventType':'feed_dispensed_simulated',
                 'feedGrams':250.0, 'timestamp':'2026-12-14T15:00:00+00:00', 'deviceId':'feeder001'}
        self.assertTrue(a.feed(event))
        self.assertFalse(a.feed(event))
        a.step(3600)
        b.step(3600)
        self.assertGreater(a.organic_load, b.organic_load)
        self.assertLess(a.oxygenLevel, b.oxygenLevel)

    def test_physics_does_not_get_its_truth_from_orion(self):
        self.assertEqual(f.MundoFisico().snapshot()['independente_dos_sensores'], True)
        with self.assertRaises(ValueError):
            f.MundoFisico().feed({'feedGrams':100, 'source':'unknown'})

    def test_controller_polling_on_status_and_feeding(self):
        a=f.MundoFisico()
        feed={'source':'motor-commander', 'tankId':'T001', 'eventType':'feed_dispensed_simulated',
              'feedGrams':100.0, 'timestamp':'2026-12-14T15:00:00+00:00', 'deviceId':'feeder001'}
        class FakeResponse:
            def __init__(self,obj):self.obj=obj
            def __enter__(self):return self
            def __exit__(self,*args): pass
        with patch.object(f,'get_status',side_effect=[True,False]), patch.object(f,'urlopen',return_value=FakeResponse({'lastFeed':feed})), patch.object(f.json,'load',return_value={'lastFeed':feed}):
            f.atualizar_atuadores(a)
        self.assertTrue(a.aerator)
        self.assertFalse(a.pump)
        self.assertEqual(a.last_feed['grams'],100.0)

if __name__ == '__main__':
    unittest.main()
