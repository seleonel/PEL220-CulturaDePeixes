"""Regression tests for the shared physical variables and actuator effects."""
import importlib.util
import math
import os
import unittest
from pathlib import Path
from unittest.mock import patch

P = Path(__file__).resolve().parents[1] / "tank-physics" / "fisica_tanque.py"
spec = importlib.util.spec_from_file_location("acoplamento_fisica", P)
physical = importlib.util.module_from_spec(spec)
spec.loader.exec_module(physical)


class CouplingTests(unittest.TestCase):
    def test_initial_salinity_is_configurable_and_not_near_zero(self):
        self.assertAlmostEqual(physical.MundoFisico().salinityLevel, 3.0)
        with patch.dict(os.environ, {"INITIAL_SALINITY": "6.0"}):
            # Initialization loads a module constant; config applies at startup.
            # Verify by reloading in new module with new environment.
            sp = importlib.util.spec_from_file_location("fisica_sal_override", P)
            module = importlib.util.module_from_spec(sp)
            sp.loader.exec_module(module)
            self.assertEqual(module.MundoFisico().salinityLevel, 6.0)

    def test_temperature_can_cool_and_recover(self):
        # Noon air+solar target is warmer than 22 C, colder than 35 C.
        cold = physical.MundoFisico()
        hot = physical.MundoFisico()
        cold.waterTemperature = 22.0
        hot.waterTemperature = 35.0
        cold.step(3600)
        hot.step(3600)
        self.assertGreater(cold.waterTemperature, 22.0)
        self.assertLess(hot.waterTemperature, 35.0)

    def test_hotter_water_reduces_oxygen_saturation(self):
        cold = physical.MundoFisico()
        hot = physical.MundoFisico()
        cold.waterTemperature = 20.0
        hot.waterTemperature = 34.0
        self.assertGreater(cold.snapshot()["oxygenSaturationMgL"],
                           hot.snapshot()["oxygenSaturationMgL"])

    def test_saltier_water_reduces_oxygen_saturation(self):
        fresher, saltier = physical.MundoFisico(), physical.MundoFisico()
        fresher.salinityLevel = 0.5
        saltier.salinityLevel = 8.0
        self.assertGreater(fresher.snapshot()["oxygenSaturationMgL"],
                           saltier.snapshot()["oxygenSaturationMgL"])

    def test_feeding_affects_oxygen_ph_and_salinity(self):
        fed, unfed = physical.MundoFisico(), physical.MundoFisico()
        event = {"source": "motor-commander", "tankId": "T001",
                 "eventType": "feed_dispensed_simulated", "feedGrams": 250,
                 "timestamp": "2026-12-15T16:00:00Z", "deviceId": "feeder001"}
        fed.feed(event)
        fed.step(2 * 3600)
        unfed.step(2 * 3600)
        self.assertLess(fed.oxygenLevel, unfed.oxygenLevel)
        self.assertLess(fed.phLevel, unfed.phLevel)
        self.assertGreater(fed.salinityLevel, unfed.salinityLevel)

    def test_aeration_affects_both_oxygen_and_ph(self):
        aerated, unaerated = physical.MundoFisico(), physical.MundoFisico()
        aerated.aerator = True
        aerated.step(3600)
        unaerated.step(3600)
        self.assertGreater(aerated.oxygenLevel, unaerated.oxygenLevel)
        self.assertGreater(aerated.phLevel, unaerated.phLevel)

    def test_pump_interacts_with_temperature_salt_oxygen_ph(self):
        pumped, not_pumped = physical.MundoFisico(), physical.MundoFisico()
        for a in (pumped, not_pumped):
            a.salinityLevel = 8.0
            a.waterTemperature = 33.0
            a.oxygenLevel = 3.0
            a.phLevel = 6.8
        pumped.pump = True
        pumped.step(6 * 3600)
        not_pumped.step(6 * 3600)
        for key, relation in (("salinityLevel", lambda a,b:a<b),
                              ("waterTemperature",lambda a,b:a<b),
                              ("oxygenLevel",lambda a,b:a>b),
                              ("phLevel",lambda a,b:a>b)):
            self.assertTrue(relation(getattr(pumped,key),getattr(not_pumped,key)),key)

    def test_no_invalid_values_after_long_simulation(self):
        m = physical.MundoFisico()
        m.step(48*3600)
        for v in (m.salinityLevel, m.waterTemperature, m.phLevel, m.oxygenLevel):
            self.assertTrue(math.isfinite(v))
        self.assertLessEqual(m.salinityLevel, 35)
        self.assertGreaterEqual(m.oxygenLevel, 0)


if __name__ == "__main__":
    unittest.main()
