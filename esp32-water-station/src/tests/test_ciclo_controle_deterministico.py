"""Regression tests for arbitration, hysteresis and observed-actuator confirmation.

Run offline: python3 -m unittest discover -s tests -v
"""
import importlib.util
import sys
import threading
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('twin_corrected', ROOT / 'digital-twin/digital_twin.py')
twin_mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(twin_mod)


class Collection:
    def __init__(self):
        self.items = {}

    def find_one(self, query):
        k = query.get('_id')
        return dict(self.items[k]) if k in self.items else None

    def find(self, query=None):
        query = query or {}
        return [dict(d) for d in self.items.values() if all(d.get(k) == v for k, v in query.items())]

    def update_one(self, query, update, upsert=False):
        k = query['_id']
        if k not in self.items and not upsert:
            return
        doc = self.items.setdefault(k, {'_id': k})
        for field, value in update.get('$set', {}).items():
            doc[field] = value
        for field, value in update.get('$setOnInsert', {}).items():
            doc.setdefault(field, value)
        for field in update.get('$unset', {}):
            doc.pop(field, None)

    def delete_one(self, query):
        self.items.pop(query['_id'], None)

    def insert_one(self, doc):
        self.items[id(doc)] = dict(doc)


class Database:
    def __init__(self):
        self.rule_state = Collection()
        self.rules = Collection()
        self.actuator_state = Collection()
        self.actuator_overrides = Collection()
        self.events = Collection()
        self.settings = Collection()


class FakeOrion:
    def __init__(self, start):
        self.start = start
        self.commands = []
        self.states = {'aerator': 'OFF', 'water_pump': 'OFF', 'feeder': 'CLOSED'}
        self.error = False
        self.oxygen = 2.0

    def station(self):
        return {'id': twin_mod.STATION_ID, 'type': twin_mod.STATION_TYPE,
                'oxygenLevel': {'value': self.oxygen,
                                'metadata': {'TimeInstant': {'value': self.start.isoformat()}}}}

    def actuator(self, actuator):
        if self.error:
            raise OSError('controlador indisponível')
        return {'state': {'value': self.states[actuator]},
                'TimeInstant': {'value': self.start.isoformat()}}

    def command(self, actuator, command):
        if self.error:
            raise OSError('comando indisponível')
        self.commands.append((actuator, command))
        return 204


class ControlLoopTests(unittest.TestCase):
    def setUp(self):
        self.t0 = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)
        self.last_offset = None
        self.last_value = None
        self.db = Database()
        self.orion = FakeOrion(self.t0)
        self.ctrl = twin_mod.Twin(self.db, self.orion)
        self.db.rules.update_one({'_id': 'oxygen_low'}, {'$set': {
            '_id': 'oxygen_low', 'kind': 'threshold', 'metric': 'oxygenLevel',
            'operator': 'lt', 'value': 5.0, 'release_value': 6.5,
            'duration_seconds': 300, 'actuator': 'aerator', 'command': 'on',
            'enabled': True, 'priority': 1}}, upsert=True)

    def station(self, value, now):
        return {'id': twin_mod.STATION_ID, 'type': twin_mod.STATION_TYPE,
                'oxygenLevel': {'type': 'Number', 'value': value,
                                'metadata': {'TimeInstant': {'value': now.isoformat()}}}}

    def cycle(self, value, offset):
        # O Twin recusa lacunas de aquisição > MAX_GAP_SECONDS. Manter medições
        # periódicas em vez de "pular" cinco minutos sem telemetria.
        if self.last_offset is not None:
            intermediate = self.last_offset + 50
            while intermediate < offset:
                when = self.t0 + timedelta(seconds=intermediate)
                self.orion.start = when
                self.ctrl.process(self.station(self.last_value, when), now=when)
                intermediate += 50
        now = self.t0 + timedelta(seconds=offset)
        self.orion.start = now
        self.ctrl.process(self.station(value, now), now=now)
        self.last_offset, self.last_value = offset, value
        return self.db.actuator_state.find_one({'_id': 'aerator'})

    def test_hysteresis_during_wait_and_ready_after_300_seconds(self):
        self.cycle(4.8, 0)
        self.cycle(5.7, 100)  # above trigger but below release: keep latch
        self.cycle(5.5, 200)
        state = self.cycle(5.8, 300)
        rule = self.db.rule_state.find_one({'_id': 'oxygen_low'})
        self.assertTrue(rule['ready'])
        self.assertEqual(rule['violation_since'], self.t0)
        self.assertEqual(state['desired_command'], 'on')
        self.assertEqual(self.orion.commands[-1], ('aerator', 'on'))

    def test_command_accepted_is_not_observed_until_state_changes(self):
        self.cycle(2, 0)
        state = self.cycle(2, 300)
        self.assertFalse(state['confirmed'])
        self.assertEqual(state['outcome'], 'accepted_by_orion')
        self.orion.states['aerator'] = 'ON'
        state = self.cycle(2, 310)
        self.assertTrue(state['confirmed'])
        self.assertEqual(state['observed_state'], 'ON')
        self.assertEqual(self.orion.commands, [('aerator', 'on')])

    def test_rule_stays_winner_when_command_fails_and_retries(self):
        self.cycle(2, 0)
        self.orion.error = True
        state = self.cycle(2, 300)
        self.assertEqual(state['outcome'], 'error')
        self.assertEqual(state['desired_command'], 'on')
        # After failure the decision is still winning, even if execution failed.
        self.assertTrue(self.ctrl.rule_status()[0]['winning'])
        self.orion.error = False
        state = self.cycle(2, 300 + twin_mod.RETRY_SECONDS + 1)
        self.assertEqual(state['outcome'], 'accepted_by_orion')
        self.assertFalse(state['confirmed'])

    def test_latched_rule_releases_only_above_release_value(self):
        self.cycle(2, 0)
        self.cycle(2, 300)
        self.cycle(5.4, 310)
        self.assertTrue(self.db.rule_state.find_one({'_id': 'oxygen_low'})['ready'])
        self.cycle(6.5, 320)
        self.assertFalse(self.db.rule_state.find_one({'_id': 'oxygen_low'})['ready'])
        self.assertEqual(self.db.actuator_state.find_one({'_id': 'aerator'})['desired_command'], 'off')

    def test_manual_override_blocks_auto_and_auto_reevaluates(self):
        self.cycle(2, 0)
        self.db.actuator_overrides.update_one({'_id': 'aerator'}, {'$set': {
            'command': 'off', 'expiresAt': self.t0 + timedelta(seconds=400)}}, upsert=True)
        self.cycle(2, 300)
        self.assertEqual(self.orion.commands, [])
        self.db.actuator_overrides.delete_one({'_id': 'aerator'})
        self.cycle(2, 310)
        self.assertIn(('aerator', 'on'), self.orion.commands)

    def test_auto_button_reconciles_active_rule_not_off(self):
        self.cycle(2, 0)
        self.cycle(2, 300)
        self.orion.commands.clear()
        self.db.actuator_overrides.update_one({'_id': 'aerator'}, {'$set': {
            'command': 'off', 'expiresAt': self.t0 + timedelta(seconds=600)}}, upsert=True)
        self.orion.start = self.t0 + timedelta(seconds=310)
        with patch.object(twin_mod, 'utcnow', return_value=self.orion.start):
            result = self.ctrl.auto('aerator', now=self.orion.start)
        self.assertEqual(result['mode'], 'auto')
        self.assertEqual(result['desiredCommand'], 'on')
        self.assertIn(('aerator', 'on'), self.orion.commands)

    def test_feeder_close_request_is_not_a_physical_confirmation(self):
        now = self.t0 + timedelta(seconds=10)
        self.orion.start = now
        self.orion.states['feeder'] = 'OPEN'
        self.db.actuator_state.update_one({'_id': 'feeder'}, {'$set': {
            'pulse_until': self.t0, 'pulse_rule_id': 'feed_daily'}}, upsert=True)
        self.ctrl.process_feeder(now=now)
        st = self.db.actuator_state.find_one({'_id': 'feeder'})
        self.assertIn('pulse_until', st)
        self.assertFalse(st['confirmed'])
        self.assertIn(('feeder', 'close'), self.orion.commands)
        self.orion.states['feeder'] = 'CLOSED'
        self.orion.start = now + timedelta(seconds=1)
        self.ctrl.process_feeder(now=self.orion.start)
        self.assertNotIn('pulse_until', self.db.actuator_state.find_one({'_id': 'feeder'}))


if __name__ == '__main__':
    unittest.main()
