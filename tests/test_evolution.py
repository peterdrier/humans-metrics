from datetime import date
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'collect'), str(ROOT / 'site')]
import evolution
import insights
from snapshot_windows import baseline


class EvolutionTests(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.out / 'reforge').mkdir()
        self.days = [date(2026, 12, d) for d in (1, 8, 16)]
        self.records = {}
        for i, day in enumerate(self.days):
            row = dict(date=str(day), commit=str(i)*40, rows=[{'clean': True}], edges=[],
                       reforge_version='0.37.0', config_hash='config')
            (self.out / 'reforge' / f'{day}.json').write_text(json.dumps(row))
            self.records[str(day)] = row
        self.enterContext(patch.object(evolution, 'ancestry_error', return_value=None))
        self.survive = self.enterContext(patch.object(evolution.survival, 'measure',
            return_value=dict(added=5, survived=0, sections=[])))
        self.pairs = self.enterContext(patch.object(evolution.coupling, 'measure',
            return_value=dict(commits=9, broad=1, pairCount=0, pairs=[])))

    def measure(self):
        return evolution.measure_day(self.out, self.out, self.days, self.days[-1], {})

    def test_calendar_windows_never_substitute_immature_data(self):
        self.assertIsNone(baseline(self.days, date(2026, 12, 24)))
        result = self.measure()
        self.assertIn('reason', result['windows']['28'])
        recent = result['windows']['7']
        self.assertEqual(recent['ageDays'], 8)
        self.assertEqual(recent['baseDate'], '2026-12-08')
        self.assertEqual(recent['survival']['fromDate'], '2026-12-01')
        self.survive.assert_called_once_with(self.out, '0'*40, '1'*40, '2'*40, {})
        self.pairs.assert_called_once_with(self.out, '1'*40, '2'*40, [], {})

    def test_independent_inputs(self):
        self.days.pop(0)
        recent = self.measure()['windows']['7']
        self.assertIn('reason', recent['survival'])
        self.assertEqual(recent['coupling']['pairCount'], 0)
        self.survive.assert_not_called()

    def test_partial_graph_suppresses_pairs_but_retains_line_counts(self):
        head = self.records[str(self.days[-1])]
        head['rows'][0]['unresolvedRefs'] = 1
        (self.out / 'reforge' / f'{head["date"]}.json').write_text(json.dumps(head))
        recent = self.measure()['windows']['7']
        self.assertEqual(recent['survival']['added'], 5)
        self.assertIn('reason', recent['coupling'])
        self.pairs.assert_not_called()

    def test_replaced_commits_and_graph_version_do_not_leak_into_history(self):
        report = self.measure()
        (self.out / 'evolution').mkdir()
        (self.out / 'evolution' / '2026-12-16.json').write_text(json.dumps(report))
        _, history = insights.evolution_summary(self.out, self.records)
        self.assertEqual(history, [{'date': '2026-12-16', 'survival7': [0,5], 'pairs7': 0}])
        self.records['2026-12-16']['config_hash'] = 'another'
        latest, history = insights.evolution_summary(self.out, self.records)
        self.assertNotIn('pairs7', history[0])
        self.assertIn('reason', latest['windows']['7']['coupling'])
        self.records['2026-12-01']['commit'] = 'a'*40
        _, history = insights.evolution_summary(self.out, self.records)
        self.assertNotIn('survival7', history[0])
        self.records['2026-12-16']['commit'] = 'b'*40
        self.assertEqual(insights.evolution_summary(self.out, self.records), (None, []))


if __name__ == '__main__':
    unittest.main()
