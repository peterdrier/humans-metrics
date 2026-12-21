import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'collect'))
import reforgehist


COMMIT = 'a' * 40
PREVIOUS_COMMIT = 'b' * 40
DATE = '2026-11-29'
HUMANS_SETTINGS = {
    'test_filter': 'FullyQualifiedName!~Humans.Integration.Tests',
    'coverage_prefixes': ['Humans', 'Profiles'],
}
PASSING_SUMMARY = 'Passed! - Failed: 0, Passed: 2, Skipped: 0, Total: 2'
COBERTURA = '''<coverage><packages><package name="Humans.Example">
<classes><class filename="Example.cs"><lines><line number="1" hits="1" />
<line number="2" hits="0" /></lines></class></classes></package></packages></coverage>'''


class ReforgeCoverageCacheTests(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(TemporaryDirectory())
        self.tree = Path(scratch)
        self.cache = self.tree / f'{DATE}.json'
        self.target = {**HUMANS_SETTINGS, 'gh': 'nobodies-collective/Humans'}
        self.enterContext(patch.object(reforgehist, 'T', self.target))

    def cache_doc(self):
        return {
            'date': DATE,
            'commit': COMMIT,
            'format': 2,
            'tool': 'dotnet-coverage',
            'coverage_settings': HUMANS_SETTINGS,
            'tests': {'exit': 0, 'passed': 2, 'failed': 0, 'skipped': 0, 'covered': 1, 'lines': 2},
            'assemblies': {'Humans.Example': {'Example.cs': {'n': 2, 'm': 'Aw==', 'c': 'AQ=='}}},
        }

    def write_cache(self, doc):
        self.cache.write_text(json.dumps(doc), encoding='utf-8')

    def collect(self, *, retest=False):
        rec = {'date': DATE, 'commit': COMMIT}
        coverage = reforgehist.collect_coverage(rec, 'Example Project.sln', self.tree, {}, self.cache, retest)
        return coverage, rec['tests']

    def load_cache(self, commit=COMMIT, settings=HUMANS_SETTINGS):
        return reforgehist.load_coverage_cache(self.cache, commit, settings)

    def simulate_test_run(self, *, exit_code=0, stdout=PASSING_SUMMARY, report=COBERTURA, stderr=''):
        def fake_run(command, tree, env):
            self.assertEqual('dotnet-coverage', command[0])
            self.assertIn('"Example Project.sln"', command[-1])
            self.assertIn(f'--filter "{self.target["test_filter"]}"', command[-1])
            if report is not None:
                Path(command[command.index('-o') + 1]).write_text(report, encoding='utf-8')
            return subprocess.CompletedProcess(command, exit_code, stdout, stderr), 5

        return patch.object(reforgehist, 'run', side_effect=fake_run)

    def test_exact_cache_is_reused_and_materialized(self):
        self.write_cache(self.cache_doc())
        with patch.object(reforgehist, 'run') as run:
            coverage, tests = self.collect()
        run.assert_not_called()
        self.assertIn('hits="1"', Path(coverage).read_text(encoding='utf-8'))
        self.assertEqual('cache', tests['coverage_source'])
        self.assertTrue(tests['reused'])

    def test_legacy_cache_is_reused_only_for_original_humans_settings(self):
        doc = self.cache_doc()
        del doc['coverage_settings']
        self.write_cache(doc)
        with patch.object(reforgehist, 'run') as run:
            coverage, tests = self.collect()
        run.assert_not_called()
        self.assertIsNotNone(coverage)
        self.assertEqual('legacy-cache', tests['coverage_source'])
        self.assertIsNone(self.load_cache(settings={**HUMANS_SETTINGS, 'test_filter': ''}))
        self.target['gh'] = 'another/target'
        self.assertIsNone(self.load_cache())

    def test_incomplete_or_incompatible_cache_is_rejected(self):
        cases = {
            'different same-day commit': {'commit': PREVIOUS_COMMIT},
            'format': {'format': 1},
            'coverage tool': {'tool': 'other'},
            'filter': {'coverage_settings': {**HUMANS_SETTINGS, 'test_filter': ''}},
            'prefixes': {'coverage_settings': {**HUMANS_SETTINGS, 'coverage_prefixes': ['Humans']}},
            'missing settings': {'coverage_settings': None},
            'failed tests': {'tests': {**self.cache_doc()['tests'], 'failed': 1}},
            'nonzero exit': {'tests': {**self.cache_doc()['tests'], 'exit': 1}},
            'missing summary': {'tests': {'exit': 0, 'summary': PASSING_SUMMARY}},
            'no passed tests': {'tests': {**self.cache_doc()['tests'], 'passed': 0}},
            'empty coverage': {'assemblies': {}},
            'invalid bitmaps': {'assemblies': {'Humans.Example': {'Example.cs': {'n': 2, 'm': '', 'c': ''}}}},
        }
        for label, overrides in cases.items():
            with self.subTest(label=label):
                self.write_cache({**self.cache_doc(), **overrides})
                self.assertIsNone(self.load_cache())
        self.write_cache({**self.cache_doc(), 'commit': COMMIT[:9]})
        self.assertIsNone(self.load_cache(commit=COMMIT[:9]))
        self.cache.write_text('{broken json', encoding='utf-8')
        self.assertIsNone(self.load_cache())

    def test_same_day_changed_commit_collects_and_updates_cache(self):
        self.write_cache({**self.cache_doc(), 'commit': PREVIOUS_COMMIT})
        with self.simulate_test_run() as run:
            coverage, tests = self.collect()
        run.assert_called_once()
        self.assertTrue(Path(coverage).is_file())
        self.assertEqual('collected', tests['coverage_source'])
        updated = self.load_cache()
        self.assertEqual(COMMIT, updated['commit'])
        self.assertEqual(HUMANS_SETTINGS, updated['coverage_settings'])
        self.assertEqual((1, 2), (tests['covered'], tests['lines']))

    def test_failed_retest_keeps_prior_cache_and_records_diagnostic(self):
        self.write_cache(self.cache_doc())
        original = self.cache.read_bytes()
        with self.simulate_test_run(exit_code=1, stderr='process aborted'):
            coverage, tests = self.collect(retest=True)
        self.assertIsNone(coverage)
        self.assertEqual('unavailable', tests['coverage_source'])
        self.assertEqual(1, tests['exit'])
        self.assertIn('process aborted', tests['error'])
        self.assertEqual(original, self.cache.read_bytes())

    def test_incomplete_fresh_runs_do_not_create_coverage_cache(self):
        cases = {
            'failed test despite zero exit': {'stdout': 'Failed! - Failed: 1, Passed: 1, Skipped: 0, Total: 2'},
            'missing summary': {'stdout': 'Process completed.'},
            'missing report': {'report': None},
            'invalid report': {'report': '<coverage>'},
            'empty report': {'report': '<coverage />'},
        }
        for label, run_options in cases.items():
            with self.subTest(label=label):
                (self.tree / 'coverage.cobertura.xml').unlink(missing_ok=True)
                with self.simulate_test_run(**run_options):
                    coverage, tests = self.collect()
                self.assertIsNone(coverage)
                self.assertEqual('unavailable', tests['coverage_source'])
                self.assertIn('error', tests)
                self.assertFalse(self.cache.exists())


if __name__ == '__main__':
    unittest.main()
