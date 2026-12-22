from datetime import date, datetime
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'collect'))
import actionstats


def workflow_run(created, conclusion='success', start=None, updated=None, attempt=1, name='Build'):
    return {
        'created_at': f'{created}T00:00:00Z',
        'conclusion': conclusion,
        'run_attempt': attempt,
        'event': 'pull_request',
        'name': name,
        'run_started_at': start,
        'updated_at': updated,
    }


class ActionStatsTests(unittest.TestCase):
    def test_outcomes_and_nearest_rank_duration(self):
        day = '2026-12-01'
        started = f'{day}T08:00:00Z'
        runs = [
            workflow_run(day, start=started, updated=f'{day}T08:00:00Z'),
            workflow_run(day, 'failure', started, f'{day}T08:00:10Z', attempt=2),
            workflow_run(day, start=started, updated=f'{day}T08:00:20Z'),
            workflow_run(day, 'cancelled', started, f'{day}T08:00:30Z'),
            workflow_run(day, 'startup_failure'),
            workflow_run(day, 'skipped', started, f'{day}T07:59:59Z'),
            workflow_run(day, name='Other', conclusion=None),
        ]

        row = actionstats.day_record(day, runs)

        self.assertEqual(row['runs'], 7)
        self.assertEqual(row['reruns'], 1)
        self.assertEqual(row['events'], {'pull_request': 7})
        self.assertEqual(row['conclusions']['none'], 1)
        self.assertEqual(row['workflows']['Build'], {
            'runs': 6,
            'failure': 1,
            'success': 2,
            'conclusions': {
                'success': 2,
                'failure': 1,
                'cancelled': 1,
                'startup_failure': 1,
                'skipped': 1,
            },
            'duration_s': 60,
            'duration_samples': 4,
            'duration_p50_s': 10,
            'duration_p90_s': 30,
        })
        other = row['workflows']['Other']
        self.assertEqual(other['duration_samples'], 0)
        self.assertIsNone(other['duration_p50_s'])
        self.assertIsNone(other['duration_p90_s'])
        self.assertNotIn('duration_s', other)

    def test_capped_search_splits_into_nonoverlapping_second_ranges(self):
        with patch.object(actionstats, 'paged', side_effect=[
            list(range(1000)), ['first half'], ['second half'],
        ]) as listing:
            runs = actionstats.runs_in_range('owner/repo', datetime(2026, 12, 1),
                                            datetime(2026, 12, 1, 23, 59, 59))

        self.assertEqual(runs, ['first half', 'second half'])
        self.assertEqual(listing.call_args_list[1].kwargs['created'],
                         '2026-12-01T00:00:00Z..2026-12-01T11:59:59Z')
        self.assertEqual(listing.call_args_list[2].kwargs['created'],
                         '2026-12-01T12:00:00Z..2026-12-01T23:59:59Z')

    def test_reports_cap_when_range_cannot_be_split(self):
        instant = datetime(2026, 12, 1)
        with patch.object(actionstats, 'paged', return_value=range(1000)):
            with self.assertRaisesRegex(RuntimeError, 'reached 1000 runs'):
                actionstats.runs_in_range('owner/repo', instant, instant)

    def test_default_revisits_latest_day_and_writes_zero_days(self):
        with tempfile.TemporaryDirectory() as temp:
            outdir = Path(temp) / 'actions'
            outdir.mkdir()
            old = outdir / '2026-11-30.json'
            old.write_text('{"runs": 1}', encoding='utf-8')
            latest = outdir / '2026-12-01.json'
            latest.write_text('{"runs": 1}', encoding='utf-8')

            argv = ['actionstats.py', '--out', temp, '--to', '2026-12-02']
            with patch.object(sys, 'argv', argv), \
                 patch.object(actionstats.tgt, 'load', return_value={'gh': 'owner/repo', 'start': '2026-11-01'}), \
                 patch.object(actionstats, 'runs_in_range', side_effect=[
                     [workflow_run('2026-12-01')] * 2, [],
                 ]) as fetch:
                actionstats.main()

            self.assertEqual(fetch.call_args_list[0].args[1], datetime(2026, 12, 1))
            self.assertEqual(old.read_text(encoding='utf-8'), '{"runs": 1}')
            self.assertEqual(json.loads(latest.read_bytes())['runs'], 2)
            zero = json.loads((outdir / '2026-12-02.json').read_bytes())
            self.assertEqual(zero['runs'], 0)
            self.assertEqual(zero['workflows'], {})

    def test_historical_records_survive_incomplete_listing(self):
        with tempfile.TemporaryDirectory() as temp:
            outdir = Path(temp)
            saved = outdir / '2026-12-01.json'
            saved.write_text('{"runs": 3}', encoding='utf-8')

            with patch.object(actionstats, 'runs_in_range', return_value=[workflow_run('2026-12-01')]):
                actionstats.collect('owner/repo', outdir, date(2026, 12, 1), date(2026, 12, 1))

            self.assertEqual(saved.read_text(encoding='utf-8'), '{"runs": 3}')

    def test_failed_fetch_does_not_change_any_files(self):
        with tempfile.TemporaryDirectory() as temp:
            outdir = Path(temp)
            saved = outdir / '2026-12-01.json'
            saved.write_text('{"runs": 1}', encoding='utf-8')

            with patch.object(actionstats, 'runs_in_range', side_effect=[
                [workflow_run('2026-12-01')] * 2, RuntimeError('API failure'),
            ]):
                with self.assertRaisesRegex(RuntimeError, 'API failure'):
                    actionstats.collect('owner/repo', outdir, date(2026, 12, 1), date(2026, 12, 2))

            self.assertEqual(list(outdir.iterdir()), [saved])
            self.assertEqual(saved.read_text(encoding='utf-8'), '{"runs": 1}')

    def test_move_day_sums_both_repos(self):
        target = {'gh': 'new/repo', 'moved': {'from': 'old/repo', 'date': '2026-12-02'}}
        with tempfile.TemporaryDirectory() as temp:
            outdir = Path(temp)
            fetch = lambda repo, start, end: [workflow_run(start.date().isoformat())] * (1 if repo == 'old/repo' else 10)
            with patch.object(actionstats, 'runs_in_range', side_effect=fetch):
                actionstats.collect(lambda day: actionstats.tgt.repos_on(target, day), outdir,
                                    date(2026, 12, 1), date(2026, 12, 3))
            runs = {p.stem: json.loads(p.read_bytes())['runs'] for p in outdir.glob('*.json')}
            self.assertEqual(runs, {'2026-12-01': 1, '2026-12-02': 11, '2026-12-03': 10})


if __name__ == '__main__':
    unittest.main()
