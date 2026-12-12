from pathlib import Path
import json
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'collect'), str(ROOT / 'site')]
import insights


def scored(date, **overrides):
    record = dict(date=date, version='0.37', config='a', tokSrc='exact',
                  sections={'(solution)': dict(loc=200, score=100, surf=40, impl=60),
                            'Store': dict(loc=100, score=50)}, byRule={'size': 25})
    return {**record, **overrides}


class OverviewTests(unittest.TestCase):
    def test_scoring_window_ends_at_first_tool_change_in_either_direction(self):
        for override in [dict(version='0.36'), dict(config='b'), dict(tokSrc='mixed'), dict(config=None)]:
            with self.subTest(override=override):
                rows = [scored('2026-03-01'), scored('2026-03-02', **override),
                        scored('2026-03-03'), scored('2026-03-04', byRule={'size': 12, 'new': 7})]
                summary = insights.score_summary(rows, 28)
                self.assertEqual([p['date'] for p in summary['points']], ['2026-03-03', '2026-03-04'])
                self.assertEqual(summary['rules'], [{'name': 'size', 'delta': -13}, {'name': 'new', 'delta': 7}])
                self.assertEqual(insights.score_summary(rows[:3], 7)['moves'], [])
        self.assertEqual(insights.score_summary([], 7)['points'], [])

    def test_window_is_calendar_days_and_absent_rules_are_unknown(self):
        rows = [scored('2026-02-25'), scored('2026-03-01', byRule=None), scored('2026-03-08')]
        summary = insights.score_summary(rows, 7)
        self.assertEqual(len(summary['points']), 2)
        self.assertEqual(summary['rules'], [])

    def test_boundary_comparison_canonicalizes_renames_and_counts_mutual_pairs_once(self):
        def record(date, *edges):
            return dict(date=date, edges=[{'from': a, 'to': b, 'count': n} for a,b,n in edges])
        days = [record('first', ('Old', 'B', 1), ('Base', 'B', 1), ('A', 'C', 9)),
                record('last', ('A', 'B', 8), ('B', 'A', 2), ('B', 'Base', 2))]
        graph = insights.boundaries({d['date']: d for d in days}, days, {'Old': 'A'})
        self.assertEqual((graph['added'], graph['removed'], graph['mutual']), (1, 1, 1))
        self.assertEqual(graph['newEdges'], [(2, 'B', 'A')])
        self.assertEqual(graph['growth'], [(7, 'A', 'B')])
        self.assertEqual(graph['gained'], [('A', 'B')])
        days[0]['edges'] = None
        self.assertIsNone(insights.boundaries({d['date']: d for d in days}, days, {}))

    def test_ci_outcomes_include_missing_jobs_and_partial_attribution(self):
        actions = [
            dict(date='2026-02-01', workflows={'Integration tests': dict(runs=1, success=1, failure=0)}),
            dict(date='2026-02-05', runs=4, conclusions={'startup_failure': 3, 'cancelled': 1}, workflows={}),
            dict(date='2026-02-09', runs=3, conclusions={'startup_failure': 2, 'failure': 1},
                 workflows={'Example': dict(conclusions={'startup_failure': 2, 'failure': 1})}),
        ]
        result = insights.ci_summary(actions, 7)
        self.assertEqual((result['days'], result['runs'], result['counts']['startup_failure']), (2, 7, 5))
        self.assertEqual(result['startupByWorkflow'], [('Example', 2)])
        self.assertEqual(result['unattributed'], 3)
        self.assertEqual((result['jobs'][0]['runs'], result['jobs'][0]['passed']), (0, '2026-02-01'))
        self.assertIsNone(insights.ci_summary([], 7))

    def test_pr_summary_counts_distinct_reviewed_merges_and_excludes_partial_day(self):
        def review(by, at='2026-12-01T00:30:00Z', kind='User', state='APPROVED'):
            return dict(by=by, at=at, type=kind, state=state)
        def pr(merged, reviews):
            return dict(lane='peter', author='MyName', created='2026-12-01T00:00:00Z',
                        merged=merged, reviews=reviews)
        raw = [pr('2026-12-01T01:00:00Z', [review('Other'), review('Other')]),
               pr('2026-12-01T04:00:00Z', [review('myname'), review('Robot', kind='Bot'),
                   review('Person', at='2026-12-01T10:00:00Z'), review('Other', at=None)]),
               pr('2026-12-02T01:00:00Z', [review('Late')]), pr(None, [])]
        result = insights.pr_summary(raw, '2026-12-01', 7)
        self.assertEqual((result['merged'], result['reviewed'], result['approved']), (2, 1, 1))
        self.assertEqual((result['median'], result['p90']), (2.5, 4))
        self.assertEqual(result['lanes']['peter']['merged'], 2)
        self.assertIsNone(insights.pr_summary([], '2026-12-01', 7)['median'])

    def test_missing_failed_stale_or_incompatible_coverage_is_unavailable(self):
        base = dict(date='2026-12-10', commit='a'*40, tests={'exit': 0})
        good = dict(**base, assemblies={'A': {'v.cshtml': dict(n=2, m='Aw==', c='AQ==')}},
                    tool='dotnet-coverage', format=2)
        self.assertIsNone(insights.coverage_issue(base, good, {}))
        self.assertEqual(insights.coverage_groups(good), [dict(name='Razor', measured=2, covered=1)])
        for bad in [None, dict(good, commit='b'*40), dict(good, tests={'exit': 1}),
                    dict(good, coverage_settings={'test_filter': 'other'})]:
            self.assertTrue(insights.coverage_issue(base, bad, {}))

    def test_changed_line_history_cannot_outlive_a_replaced_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, 'changes')
            path.mkdir()
            window = dict(baseDate='2026-12-03', baseCommit='b'*40, covered=0, measured=5)
            day = dict(date='2026-12-10', commit='a'*40, windows={'7': window})
            (path / '2026-12-10.json').write_text(json.dumps(day))
            coverage = dict(issues=[], date=day['date'], commit=day['commit'])
            records = [dict(date=window['baseDate'], commit=window['baseCommit']), day.copy()]
            latest, history = insights.changes_summary(path.parent, records, coverage)
            self.assertEqual(history[0]['7'], [0, 5])
            self.assertEqual(latest, day)
            records[0]['commit'] = 'c'*40
            latest, history = insights.changes_summary(path.parent, records, coverage)
            self.assertIn('reason', latest['windows']['7'])
            self.assertNotIn('7', history[0])
            records[1]['commit'] = 'd'*40
            self.assertEqual(insights.changes_summary(path.parent, records, coverage), (None, []))


if __name__ == '__main__':
    unittest.main()
