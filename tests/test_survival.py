from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'collect'))
import survival


SETTINGS = {
    'section_re': r'src/(?:Sections/)?Humans\.([^/]+)/',
    'renames': {'GoogleIntegration': 'Google'},
}


class SurvivalTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.repo = Path(directory.name)
        self.git('init', '-q')
        self.git('config', 'user.email', 'test@example.test')
        self.git('config', 'user.name', 'Test')
        self.git('config', 'core.autocrlf', 'false')
        self.git('config', 'commit.gpgsign', 'false')

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.repo), *args], capture_output=True,
                              check=True).stdout.decode().strip()

    def write(self, name, content):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode('utf-8') if isinstance(content, str) else content)

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-qm', 'Snapshot', '--allow-empty')
        return self.git('rev-parse', 'HEAD')

    def test_cohort_lines_across_path_and_line_number_changes(self):
        original = ''.join(f'line {number} original content\n' for number in range(1, 21))
        old = 'src/Humans.GoogleIntegration.Contracts/Old Name.cs'
        cohort_path = 'src/Humans.GoogleIntegration.Contracts/Caf\N{LATIN SMALL LETTER E WITH ACUTE} Name.cs'
        head_path = 'src/Humans.Moved/Another Name.cs'
        deleted = 'src/Humans.Audit/Deleted.cs'
        self.write(old, original)
        base = self.commit()

        (self.repo / old).unlink()
        cohort_text = original.replace('line 10 original content\n', '+++ header-like content\nnew line\n')
        self.write(cohort_path, cohort_text)
        self.write(deleted, 'first\nsecond\n')
        self.write('tests/Foo.cs', 'test\n')
        self.write('src/Humans.Audit/Generated/Foo.cs', 'generated\n')
        self.write('src/Humans.Audit/Foo.g.i.cs', 'generated\n')
        self.write('src/Humans.Audit/README.md', 'documentation\n')
        self.write('src/anonymous.mjs', 'first\nsecond')
        cohort = self.commit()

        (self.repo / cohort_path).unlink()
        (self.repo / deleted).unlink()
        self.write(head_path, 'new first line\n' + cohort_text.replace('new line\n', 'changed\n'))
        self.write('src/anonymous.mjs', 'first\n')
        self.write('src/added-at-head.cs', 'new\n')
        head = self.commit()

        self.assertEqual(survival.measure(self.repo, base, cohort, head, SETTINGS), {
            'added': 6, 'survived': 2, 'sections': [
                {'section': 'Audit', 'added': 2, 'survived': 0},
                {'section': 'Google', 'added': 2, 'survived': 1},
                {'section': 'Other', 'added': 2, 'survived': 1},
            ],
        })

    def test_endpoint_reverts_and_pure_moves_survive(self):
        first = 'src/Humans.Agent/First.cs'
        second = 'src/Humans.Agent/Second.cs'
        base = self.commit()
        self.write(first, 'cohort first\ncohort second\n')
        cohort = self.commit()
        self.write(first, 'temporary edit\ncohort second\n')
        self.commit()
        (self.repo / first).unlink()
        self.write(second, 'cohort first\ncohort second\n')
        head = self.commit()

        self.assertEqual(survival.measure(self.repo, base, cohort, head, SETTINGS), {
            'added': 2, 'survived': 2, 'sections': [{'section': 'Agent', 'added': 2, 'survived': 2}],
        })
        self.assertEqual(survival.measure(self.repo, cohort, head, head, SETTINGS), {
            'added': 0, 'survived': 0, 'sections': [],
        })

    def test_churn_overrides_and_binary_changes(self):
        settings = {**SETTINGS, 'churn': {'kinds': {'prod': r'^src/.*\.txt$'}}}
        base = self.commit()
        self.write('src/Humans.Agent/Changed.txt', 'source line\n')
        self.write('src/Humans.Agent/Binary.txt', b'\x00binary')
        self.write('src/Humans.Agent/Other.cs', 'excluded by kinds override\n')
        cohort = self.commit()
        self.write('src/Humans.Agent/Changed.txt', b'\x00now binary')
        head = self.commit()

        self.assertEqual(survival.measure(self.repo, base, cohort, head, settings), {
            'added': 1, 'survived': 0, 'sections': [{'section': 'Agent', 'added': 1, 'survived': 0}],
        })

    def test_overlap_spans_multiple_addition_ranges(self):
        additions = [range(3, 5), range(7, 9), range(11, 12), range(20, 25)]
        removals = [range(1, 2), range(4, 8), range(11, 12), range(20, 22), range(23, 24)]
        self.assertEqual(survival._overlap(additions, removals), 6)


if __name__ == '__main__':
    unittest.main()
