"""Verificações offline das inscrições históricas; sem acesso ao Orion."""
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

P = Path(__file__).resolve().parents[1] / 'fiware' / 'provision_history.py'
spec = importlib.util.spec_from_file_location('history_test', P)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class HistoryProvisionTests(unittest.TestCase):
    def test_four_sources_and_expected_names(self):
        self.assertEqual(len(mod.ENTITIES), 4)
        for typ, entity_id, attrs in mod.ENTITIES:
            self.assertEqual(mod.definition(typ, entity_id, attrs)['notification']['attrs'], list(attrs))
            self.assertIn('state', attrs) if typ != 'WaterStation' else self.assertIn('oxygenLevel', attrs)

    def test_preserves_existing_complete_subscriptions(self):
        existing = [dict(mod.definition(typ, ident, attrs), id=f'id{i}')
                    for i, (typ, ident, attrs) in enumerate(mod.ENTITIES)]
        with patch.object(mod, 'subscriptions', return_value=existing), patch.object(mod, 'request') as requests:
            mod.main()
            requests.assert_not_called()

    def test_adds_missing_actors_and_completes_partial(self):
        typ, ident, attrs = mod.ENTITIES[0]
        old = mod.definition(typ, ident, attrs)
        with patch.object(mod, 'subscriptions', return_value=[old]), patch.object(mod, 'request', return_value=(201, None)) as req:
            mod.main()
        # Aerator, WaterPump, Feeder; never POST WaterStation again.
        self.assertEqual(req.call_count, 3)
        self.assertEqual({x.args[2]['subject']['entities'][0]['type'] for x in req.call_args_list},
                         {'Aerator','WaterPump','Feeder'})
        aerator_type, aerator_id, a_attrs = mod.ENTITIES[1]
        partial = mod.definition(aerator_type, aerator_id, ('state',))
        with patch.object(mod,'subscriptions',return_value=[old, partial]), patch.object(mod,'request',return_value=(201,None)) as req:
            mod.main()
        names = [x.args[2]['notification']['attrs'] for x in req.call_args_list]
        self.assertIn(sorted(set(a_attrs)-{'state'}), names)
        self.assertEqual(len(names), 3)

if __name__ == '__main__': unittest.main()
