import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / 'collect' / 'backfill.py'


class BackfillTests(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def run_cli(self, *args, status=0):
        result = subprocess.run(
            [sys.executable, str(CLI), '--out', str(self.out), *args],
            cwd=self.out, capture_output=True, text=True, timeout=30,
        )
        if status is None:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        else:
            self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        return result.stdout

    def write_record(self, folder, day, commit='a' * 40, **fields):
        path = self.out / folder / f'{day}.json'
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({'date': day, 'commit': commit, **fields}), encoding='utf-8')
        return path

    def read_record(self, folder, day):
        return json.loads((self.out / folder / f'{day}.json').read_bytes())

    def test_plan_counts_uneven_months_across_year_boundary(self):
        self.write_record('coverage', '2026-12-31')
        self.write_record('coverage', '2027-02-01')
        self.write_record('coverage', '2027-02-02')
        self.write_record('reforge', '2027-02-02')
        self.write_record('reforge', '2027-01-03')
        self.write_record('coverage', '2027-04-31')
        (self.out / 'reforge' / 'latest.json').write_text('{}', encoding='utf-8')

        lines = self.run_cli('--plan').splitlines()
        self.assertEqual(len(lines), 3)
        for line, month, coverage, reforge in zip(lines, ('2027-02', '2027-01', '2026-12'), (2, 0, 1), (1, 1, 0)):
            with self.subTest(month=month):
                self.assertIn(month, line)
                self.assertRegex(line, rf'coverage\D+{coverage}\b')
                self.assertRegex(line, rf'reforge\D+{reforge}\b')

        filtered = self.run_cli('--plan', '--month', '2026-12', '--month', '2027-02', '--month', '2026-12')
        self.assertEqual(filtered.splitlines(), [lines[0], lines[2]])
        self.assertEqual({path.name for path in self.out.iterdir()}, {'coverage', 'reforge'})

        for option, value in (('--workers', '0'), ('--workers', '-1'), ('--month', '2026-11')):
            with self.subTest(option=option, value=value):
                self.run_cli('--plan', option, value, status=None)

    def test_check_accepts_unavailable_windows_and_rejects_bad_results(self):
        coverage_day, reforge_day = '2026-12-31', '2027-01-07'
        self.write_record('coverage', coverage_day)
        self.write_record('reforge', reforge_day)
        windows = {key: {'reason': 'No historical baseline'} for key in ('7', '28')}
        self.write_record('changes', coverage_day, windows=windows)

        self.run_cli('--check', '--month', '2026-12')
        self.run_cli('--check', status=1)
        self.assertFalse((self.out / 'evolution').exists())

        for invalid in ({'commit': 'b' * 40}, {'date': coverage_day}, {'config_hash': 'stale'},
                        {'windows': {'7': windows['7']}}):
            with self.subTest(invalid=invalid):
                path = self.write_record('evolution', reforge_day, **{'windows': windows, **invalid})
                before = path.read_bytes()
                self.run_cli('--check', status=1)
                self.assertEqual(path.read_bytes(), before)

        self.write_record('evolution', reforge_day, windows=windows)
        self.run_cli('--check')

    @unittest.skipUnless(shutil.which('git'), 'Git is required for the synthetic history')
    def test_failed_month_can_be_retried_without_rewriting_siblings(self):
        repo = self.out / 'repo'
        subprocess.run(['git', 'init', '-q', str(repo)], check=True)
        # Both dates are the first snapshot of their respective source, so no Git diff is needed.
        self.write_record('coverage', '2026-12-31', tests={'exit': 1})
        self.write_record('reforge', '2027-01-01', commit='invalid')
        result = self.run_cli('--repo', str(repo), '--workers', '2', status=1)
        self.assertIn('2026-12 verified', result)
        self.assertFalse((self.out / 'evolution' / '2027-01-01.json').exists())

        completed = self.out / 'changes' / '2026-12-31.json'
        original = completed.read_bytes() + b'\n'
        completed.write_bytes(original)  # A second collection would strip this trailing whitespace.
        self.write_record('reforge', '2027-01-01')
        self.run_cli('--repo', str(repo), '--month', '2027-01')
        self.assertEqual(completed.read_bytes(), original)
        self.run_cli('--check')

    @unittest.skipUnless(shutil.which('git'), 'Git is required for the synthetic history')
    def test_parallel_run_uses_snapshot_baseline_from_previous_year(self):
        repo = self.out / 'repo'
        repo.mkdir()

        def git(*args):
            return subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True,
                                  text=True, timeout=15).stdout.strip()

        git('init', '-q')
        source = repo / 'src' / 'Humans.Agent' / 'Example.cs'
        source.parent.mkdir(parents=True)
        days = ('2026-12-31', '2027-01-07')
        for day in days:
            source.write_text(f'// {day}\n', encoding='utf-8')
            git('add', 'src')
            git('-c', 'user.name=Test', '-c', 'user.email=test@example.test', '-c', 'commit.gpgsign=false',
                'commit', '-qm', day)
            commit = git('rev-parse', 'HEAD')
            self.write_record('coverage', day, commit, format=2, tool='dotnet-coverage',
                              tests={'exit': 0}, assemblies={'Humans.Agent': {}})
            self.write_record('reforge', day, commit, rows=[{'clean': True}], edges=[])

        self.run_cli('--repo', str(repo), '--workers', '2')
        self.run_cli('--check')
        for output in ('changes', 'evolution'):
            with self.subTest(output=output):
                self.assertEqual(sorted(path.stem for path in (self.out / output).glob('*.json')), list(days))
                early = self.read_record(output, days[0])
                latest = self.read_record(output, days[1])
                self.assertIn('reason', early['windows']['7'])
                self.assertEqual(latest['windows']['7']['baseDate'], days[0])
                self.assertEqual(latest['windows']['7']['baseCommit'], early['commit'])
                self.assertIn('reason', latest['windows']['28'])
