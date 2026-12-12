import contextlib
from datetime import date
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'collect'))
import change_coverage as changes


def bitmap(measured, covered):
    last = max(measured)
    return {'n': last, 'm': changes.coverage._pack(measured, last), 'c': changes.coverage._pack(covered, last)}


SETTINGS = {
    'section_re': r'src/(?:Sections/)?Humans\.([^/]+)/',
    'renames': {'GoogleIntegration': 'Google'},
}


class CoverageTest(unittest.TestCase):
    def test_exact_paths_and_unmatched_files(self):
        one = 'src/Humans.GoogleIntegration.Contracts/Controller.cs'
        two = 'src/Humans.Other/Controller.cs'
        three = 'src/Humans.Other/Missing.cs'
        four = 'src/Humans.Other/Unmeasured.cs'
        result = changes.measure({one: {6, 8}, two: {6}, three: {1}, four: {4}}, {
            'a': {f'C:\\work\\{one}': bitmap({6, 8}, {8}), two: bitmap({6}, {6}), four: bitmap({1}, {1})},
            'b': {f'/checkout/{two}': bitmap({6}, set()), '/different/src/Humans.Foo/Missing.cs': bitmap({1}, {1})},
        }, SETTINGS)
        self.assertEqual((result['added'], result['measured'], result['covered'], result['unmatchedFiles']), (5, 2, 1, 2))
        self.assertEqual(result['sections'][0], dict(section='Google', added=2, measured=2, covered=1, files=1))
        self.assertEqual(result['top'], [dict(path=one, section='Google', added=2, measured=2, covered=1, line=6)])

    def test_no_measured_lines_are_distinct_from_zero_coverage(self):
        path = 'src/Humans.Agent/View.cshtml'
        result = changes.measure({path: {4}}, {'a': {path: bitmap({2}, {2})}}, SETTINGS)
        self.assertEqual((result['added'], result['measured'], result['covered'], result['unmatchedFiles']), (1, 0, 0, 0))
        self.assertEqual(result['top'], [])


class GitTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name)
        self.out = self.repo / 'out'
        self.git('init', '-q')
        self.git('config', 'user.email', 'test@example.test')
        self.git('config', 'user.name', 'Test')

    def git(self, *args):
        result = changes.git(self.repo, *args)
        result.check_returncode()
        return result.stdout.decode().strip()

    def write(self, name, content):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        return path

    def commit(self):
        self.git('add', 'src', 'tests')
        self.git('commit', '-qm', 'Snapshot')
        return self.git('rev-parse', 'HEAD')

    def snapshot(self, day, commit, files, exit_code=0, **extra):
        self.write(f'out/coverage/{day}.json', json.dumps(dict(
            date=day, commit=commit, format=2, tool='dotnet-coverage',
            tests=extra.pop('tests', {'exit': exit_code}), assemblies={'Humans.Agent': files}, **extra,
        )))

    def run_main(self, *args):
        argv = ['change_coverage.py', '--repo', str(self.repo), '--out', str(self.out), *args]
        with patch.object(sys, 'argv', argv), contextlib.redirect_stdout(io.StringIO()):
            changes.main()

    def record(self, day):
        return json.loads((self.out / 'changes' / f'{day}.json').read_bytes())

    def test_rename_windows_exclusions_and_idempotence(self):
        original = ''.join(f'line {number} original content\n' for number in range(1, 21))
        old = 'src/Humans.Agent/Old Name.cs'
        new = 'src/Humans.Agent/Néw Name.cs'
        self.write(old, original)
        self.write('tests/Foo.cs', 'old\n')
        base = self.commit()
        self.snapshot('2026-11-11', base, {old: bitmap({1}, {1})})
        self.snapshot('2026-12-01', base, {old: bitmap({1}, {1})})
        (self.repo / old).unlink()
        self.write(new, original.replace('line 10 original content\n', '+++ header-like content\nnew line\n'))
        self.write('src/Humans.Agent/Migrations/Foo.cs', 'migration\n')
        self.write('src/Humans.Agent/Foo.g.i.cs', 'generated\n')
        self.write('src/Humans.Agent/Generated/Component.razor', 'generated\n')
        self.write('tests/Foo.cs', 'new test\n')
        self.write('src/Humans.Agent/NoCoverage.cshtml', 'unmeasured\n')
        razor = 'src/Humans.Agent/Component.razor'
        self.write(razor, 'measured Razor\n')
        head = self.commit()
        self.snapshot('2026-12-10', head, {f'/tmp/tree/{new}': bitmap({10, 11}, {11}), razor: bitmap({1}, {1})})
        self.run_main()
        self.assertEqual(changes.dates_in(self.out / 'changes'), [date(2026, 12, 10)])
        record = self.record('2026-12-10')
        self.assertEqual(record['commit'], head)
        for days, expected_date in [('7', '2026-12-01'), ('28', '2026-11-11')]:
            window = record['windows'][days]
            self.assertEqual(window['baseDate'], expected_date)
            self.assertEqual(window['baseCommit'], base)
            self.assertEqual((window['added'], window['measured'], window['covered'], window['unmatchedFiles']), (4, 3, 2, 1))
            self.assertEqual(window['byKind'], {'C#': dict(added=2, measured=2, covered=1),
                                                'Razor': dict(added=2, measured=1, covered=1)})
            self.assertEqual(window['top'][0]['path'], new)
            self.assertEqual(window['top'][0]['line'], 10)
        self.run_main()
        self.assertEqual(self.record('2026-12-10'), record)
        self.snapshot('2026-12-11', head, {new: bitmap({10}, {10})}, exit_code=1)
        self.run_main()
        self.assertIn('failed', self.record('2026-12-11')['windows']['7']['reason'])

    def test_invalid_baseline_and_wrong_head_commit(self):
        name = 'src/Humans.Agent/File.cs'
        self.write(name, 'text\n')
        self.write('tests/Foo.cs', 'test\n')
        commit = self.commit()
        files = {name: bitmap({1}, set())}
        self.snapshot('2026-12-01', commit, files)
        self.snapshot('2026-12-02', commit, files, exit_code=1)
        self.snapshot('2026-12-04', commit, files)
        self.snapshot('2026-12-10', commit, files)
        self.write('out/reforge/2026-12-10.json', json.dumps({'commit': 'f' * 40}))
        self.run_main()
        self.assertIn('differs', self.record('2026-12-10')['windows']['7']['reason'])
        (self.out / 'reforge/2026-12-10.json').unlink()
        self.run_main('--redo')
        record = self.record('2026-12-10')
        self.assertIn('2026-12-02', record['windows']['7']['reason'])
        self.assertIn('No coverage baseline', record['windows']['28']['reason'])

    def test_unrelated_baseline_is_unavailable(self):
        name = 'src/Humans.Agent/File.cs'
        self.write(name, 'first\n')
        self.write('tests/Foo.cs', 'test\n')
        base = self.commit()
        self.git('checkout', '--orphan', 'unrelated')
        self.write(name, 'second\n')
        head = self.commit()
        files = {name: bitmap({1}, set())}
        self.snapshot('2026-12-03', base, files)
        self.snapshot('2026-12-10', head, files)
        self.run_main('--from', '2026-12-10', '--to', '2026-12-10')
        self.assertIn('not an ancestor', self.record('2026-12-10')['windows']['7']['reason'])

    def test_test_failure_and_scope_provenance(self):
        day = '2026-12-10'
        when = date.fromisoformat(day)
        commit = 'a' * 40
        files = {'src/Humans.Agent/File.cs': bitmap({1}, set())}
        config = {'test_filter': 'UnitOnly', 'coverage_prefixes': ['Humans']}
        self.snapshot(day, commit, files, coverage_settings=config, tests={'exit': 0, 'failed': 4})
        self.assertIn('failed', changes.snapshot(self.out, when, config)[1])
        self.snapshot(day, commit, files, coverage_settings=config)
        different = {**config, 'test_filter': ''}
        self.assertIn('settings', changes.snapshot(self.out, when, different)[1])
        self.assertIsNone(changes.snapshot(self.out, when, config)[1])
        self.write(f'out/reforge/{day}.json', json.dumps({'commit': commit, 'tests': {'exit': 0, 'error': 'partial'}}))
        self.assertIn('failed', changes.snapshot(self.out, when, config)[1])


if __name__ == '__main__':
    unittest.main()
