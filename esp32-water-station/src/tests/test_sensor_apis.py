import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/'sensors'))
from shared import sensor_fisico

FILES={
 'temperature':(BASE/'sensors/temperature/waterTemperature.py','get_tanque','waterTemperature'),
 'oxygen':(BASE/'sensors/oxygenLevel/oxygenLevel.py','get_oxygen_level','od_sensor_mg_l'),
 'ph':(BASE/'sensors/phLevel/phLevel.py','get_ph_level','ph_sensor'),
 'salinity':(BASE/'sensors/salinity/salinityLevel.py','get_salinity_level','salinidade_sensor_psu'),
}

class SensorApiTests(unittest.TestCase):
 def test_rest_endpoints_use_physics_and_remain_finite(self):
  snapshot={'tankId':'T001','independente_dos_sensores':True,
            'waterTemperature':28.0,'oxygenLevel':5.8,'phLevel':7.3,'salinityLevel':0.5,
            'oxygenSaturationMgL':7.8}
  with patch.object(sensor_fisico,'http_json',return_value=snapshot):
   for name,(file,func,key) in FILES.items():
    with self.subTest(sensor=name):
     sp=importlib.util.spec_from_file_location('api_'+name,file)
     module=importlib.util.module_from_spec(sp)
     sp.loader.exec_module(module)
     data=getattr(module,func)()
     if isinstance(data,dict): val=data[key]
     else: val=getattr(data,key)
     self.assertIsInstance(val,float)
     self.assertTrue(all([val >= 0, val <= 80]))

if __name__=='__main__': unittest.main()
