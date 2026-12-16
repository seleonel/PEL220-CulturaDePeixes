"""Testes determinísticos, sem Docker/MQTT/Orion reais."""
import importlib.util
import json
import sys
import threading
import types
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, filename)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


physics = load("physical_test_patch", ROOT / "tank-physics/fisica_tanque.py")
# Simular a dependência MQTT (somente teste de parser/fluxo de comandos).
sys.modules.setdefault("paho", types.ModuleType("paho"))
sys.modules.setdefault("paho.mqtt", types.ModuleType("paho.mqtt"))
fake_mqtt = types.ModuleType("paho.mqtt.client")
fake_mqtt.MQTT_ERR_SUCCESS = 0
sys.modules["paho.mqtt.client"] = fake_mqtt
gateway = load("gateway_test_patch", ROOT / "actuators/shared/esp32_actuators/esp32_actuators.py")


class PhysicsOxygenTest(unittest.TestCase):
    def test_http_test_mode_requires_token_and_changes_snapshot(self):
        world = physics.MundoFisico()
        # Porta 0 solicita porta efêmera para evitar interferir com Docker.
        with patch.object(physics, 'PORT', 0), patch.object(physics, 'TEST_TOKEN', 'local-test-secret'):
            http = physics.server(world)
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                url = f'http://127.0.0.1:{http.server_port}/test/oxygen'
                body = json.dumps({'value': 2.0, 'durationSeconds': 360}).encode()
                req = urllib.request.Request(url, data=body, method='POST', headers={'Content-Type': 'application/json'})
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(req, timeout=3)
                self.assertEqual(error.exception.code, 401)
                req.add_header('X-Physics-Test-Token', 'local-test-secret')
                with urllib.request.urlopen(req, timeout=3) as response:
                    self.assertTrue(json.load(response)['ok'])
                world.step(15)
                self.assertEqual(world.snapshot()['oxygenLevel'], 2)
                clear = urllib.request.Request(url+'/clear', data=b'', method='POST',
                    headers={'X-Physics-Test-Token': 'local-test-secret'})
                with urllib.request.urlopen(clear, timeout=3) as response:
                    self.assertFalse(json.load(response)['oxygenTest']['active'])
            finally:
                http.shutdown()
                http.server_close()
                thread.join(timeout=3)

    def test_postman_test_is_physical_and_survives_ticks(self):
        world = physics.MundoFisico()
        world.set_oxygen_test(2.0, 360)
        for _ in range(15):
            world.step(10)
        snap = world.snapshot()
        self.assertEqual(snap["oxygenLevel"], 2.0)
        self.assertTrue(snap["oxygenTest"]["active"])
        self.assertAlmostEqual(snap["phLevel"], world.phLevel, places=3)
        world.clear_oxygen_test()
        world.step(3600)
        self.assertNotEqual(world.snapshot()["oxygenLevel"], 2.0)

    def test_wrong_values_rejected(self):
        world = physics.MundoFisico()
        for value, seconds in ((-1, 360), (21, 360), ("2", 360), (True, 360), (2, 30), (2, 36000), (2, True)):
            with self.subTest(value=value, seconds=seconds):
                with self.assertRaises(ValueError):
                    world.set_oxygen_test(value, seconds)

    def test_aerator_changes_physics_after_test_clears(self):
        a = physics.MundoFisico()
        b = physics.MundoFisico()
        a.set_oxygen_test(2, 360)
        b.set_oxygen_test(2, 360)
        a.clear_oxygen_test()
        b.clear_oxygen_test()
        a.aerator = True
        a.step(3600)
        b.step(3600)
        self.assertGreater(a.oxygenLevel, b.oxygenLevel)


class GatewayCommandsTest(unittest.TestCase):
    def test_periodic_observation_reports_actual_state_without_command(self):
        class Client:
            def __init__(self): self.sent = []
            def publish(self, topic, message, qos, retain):
                self.sent.append((topic, json.loads(message)))
                return types.SimpleNamespace(rc=0)

        def observe(method, url, body=None):
            if 'aerator' in url:
                return {'relay': 'on'}
            if 'water-pump' in url:
                return {'relay': 'off'}
            return {'state': 'CLOSED'}

        client = Client()
        with patch.object(gateway, 'http_json', side_effect=observe):
            gateway.publish_observations(client)
        self.assertEqual(client.sent, [
            ('/json/pel220/aerator001/attrs', {'s': 'ON'}),
            ('/json/pel220/pump001/attrs', {'s': 'OFF'}),
            ('/json/pel220/feeder001/attrs', {'s': 'CLOSED'}),
        ])

    def test_periodic_observation_never_fabricates_missing_state(self):
        class Client:
            def __init__(self): self.sent = []
            def publish(self, topic, message, qos, retain):
                self.sent.append(topic)
                return types.SimpleNamespace(rc=0)

        client = Client()
        with patch.object(gateway, 'http_json', side_effect=OSError('down')):
            gateway.publish_observations(client)
        self.assertEqual(client.sent, [])

    def test_iot_agent_commands(self):
        for payload, allowed, device_id, expected in (
            (b'aerator001@on|', ('on', 'off'), 'aerator001', ('on', '')),
            (b'pump001@off|', ('on', 'off'), 'pump001', ('off', '')),
            (b'feeder001@closed|', ('open', 'closed'), 'feeder001', ('closed', '')),
            (b'feeder001@open|', ('open', 'closed'), 'feeder001', ('open', '')),
            (b'{"on":""}', ('on','off'), 'aerator001', ('on','')),
            (b'on|', ('on','off'), 'aerator001', ('on','')),
        ):
            with self.subTest(payload=payload):
                self.assertEqual(gateway.parse_command(payload, allowed, device_id), expected)
        self.assertEqual(gateway.parse_command(b'pump001@on|', ('on','off'), 'aerator001'), (None, None))

    def test_mqtt_command_dispatch_ack_and_observation(self):
        class Client:
            def __init__(self): self.sent=[]
            def publish(self, topic, message, qos, retain):
                self.sent.append((topic, json.loads(message)))
                return types.SimpleNamespace(rc=0)
        device=gateway.ACTUATORS['aerator001']
        client=Client()
        def fake_http(method, url, body=None):
            if method=='POST':
                self.assertEqual(body['command'], 'on')
                return {'ok': True, 'executed': True}
            return {'relay': 'on'}
        with patch.object(gateway, 'http_json', side_effect=fake_http):
            gateway.on_message(client, None, types.SimpleNamespace(topic='/pel220/aerator001/cmd', payload=b'aerator001@on|'))
        self.assertEqual(client.sent, [('/json/pel220/aerator001/cmdexe', {'on': 'OK - command executed'}),
                                       ('/json/pel220/aerator001/attrs', {'s': 'ON'})])

    def test_no_fake_success_on_rejected_command(self):
        class Client:
            def __init__(self): self.sent=[]
            def publish(self, topic, message, qos, retain):
                self.sent.append((topic, json.loads(message)))
                return types.SimpleNamespace(rc=0)
        client=Client()
        with patch.object(gateway,'http_json',return_value={'ok':True,'executed':False}):
            gateway.process_command(client, 'aerator001', gateway.ACTUATORS['aerator001'], 'on', '')
        self.assertEqual(len(client.sent),1)
        self.assertIn('ERROR', client.sent[0][1]['on'])

    def test_accepted_http_is_not_command_success_without_matching_relay(self):
        class Client:
            def __init__(self): self.sent=[]
            def publish(self, topic, message, qos, retain):
                self.sent.append((topic, json.loads(message)))
                return types.SimpleNamespace(rc=0)

        client = Client()
        with patch.object(gateway, 'http_json', side_effect=[
            {'ok': True, 'executed': True}, {'relay': 'off'}]):
            gateway.process_command(client, 'aerator001', gateway.ACTUATORS['aerator001'], 'on', '')
        self.assertEqual(len(client.sent), 1)
        self.assertIn('ERROR', client.sent[0][1]['on'])


if __name__=='__main__': unittest.main()
