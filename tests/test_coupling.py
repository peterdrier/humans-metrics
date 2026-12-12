from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'collect'))
import coupling


SETTINGS = {
    'section_re': r'src/(?:Sections/)?(?:Humans|Profiles)\.([^/]+)/',
    'renames': {'GoogleIntegration': 'Google'},
}


class CouplingTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name)
        self.git('init', '-q')
        self.git('config', 'user.email', 'test@example.test')
        self.git('config', 'user.name', 'Test')
        self.git('config', 'core.autocrlf', 'false')
        self.git('commit', '-qm', 'Baseline', '--allow-empty')
        self.base = self.git('rev-parse', 'HEAD')

    def git(self, *args):
        return subprocess.run(['git', '-C', self.repo, *args], capture_output=True,
                              check=True, text=True).stdout.strip()

    def write(self, name, content):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        return path

    def edit(self, *sections, content):
        for section in sections:
            self.write(f'src/Sections/Humans.{section}/Code.cs', content)

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-qm', 'Snapshot')
        return self.git('rev-parse', 'HEAD')

    def measure(self, head, edges=(), settings=SETTINGS):
        return coupling.measure(self.repo, self.base, head, edges, settings)

    def test_scopes_and_folds_distinct_sections_and_ignores_broad_commits(self):
        examples = []
        for index in range(3):
            self.edit('Agent', 'GoogleIntegration.Contracts', content=str(index))
            self.write('src/Profiles.Google/Code.cs', str(index))
            examples.append(self.commit())

        self.edit('Agent', 'Base', 'Analyzers', 'Web', content='single')
        self.write('src/Sections/Humans.Issues/Migrations/History.cs', 'generated')
        self.write('src/Sections/Humans.Issues/Code.g.i.cs', 'generated')
        self.write('tests/Humans.Issues.Tests/Code.cs', 'test')
        self.commit()

        self.edit('Agent', 'Google', 'Budget', 'Audit', 'Camps', 'Issues', content='broad')
        head = self.commit()
        self.assertEqual(self.measure(head), {
            'commits': 4,
            'broad': 1,
            'pairCount': 1,
            'pairs': [{'a': 'Agent', 'b': 'Google', 'together': 3, 'touchesA': 4, 'touchesB': 3, 'examples': examples[::-1]}],
        })

    def test_head_compile_and_semantic_edges_exclude_both_directions(self):
        modified_project = self.write('src/Sections/Humans.Agent/Humans.Agent.csproj',
                                      '<Project />')
        self.write('src/Sections/Humans.Google.Contracts/Humans.Google.Contracts.csproj', '<Project />')
        self.write('src/Sections/Humans.Issues/Humans.Issues.csproj',
                   '<Project><ItemGroup><ProjectReference Include="../Humans.Agent/Humans.Agent.csproj" '
                   'ReferenceOutputAssembly="false" /></ItemGroup></Project>')
        self.commit()

        for index in range(3):
            self.edit('Agent', 'Google', 'Issues', content=str(index))
            before_reference = self.commit()

        self.assertEqual(self.measure(before_reference)['pairCount'], 3)
        modified_project.write_text(
            '<Project xmlns="http://schemas.microsoft.com/developer/msbuild/2003"><ItemGroup>'
            '<ProjectReference Include="..\\Humans.Google.Contracts\\Humans.Google.Contracts.csproj" />'
            '</ItemGroup></Project>', encoding='utf-8')
        head = self.commit()
        modified_project.write_text('<Project />', encoding='utf-8')
        result = self.measure(head, [{'from': 'Issues', 'to': 'GoogleIntegration.Contracts', 'count': 1}])
        self.assertEqual(result['pairs'][0].pop('examples')[0], before_reference)
        self.assertEqual(result, {
            'commits': 3,
            'broad': 0,
            'pairCount': 1,
            'pairs': [{'a': 'Agent', 'b': 'Issues', 'together': 3, 'touchesA': 3, 'touchesB': 3}],
        })

    def test_edited_rename_uses_destination_and_move_only_is_ignored(self):
        original = ''.join(f'line {number} original content\n' for number in range(20))
        old = self.write('src/Humans.Old/Name with spaces.cs', original)
        self.base = self.commit()
        updated = original.replace('line 10 original content', 'one edited line')
        moved = old.with_name('Renamed.cs')
        old.rename(moved)
        renamed = self.commit()
        self.assertEqual(self.measure(renamed)['commits'], 0)

        destination = self.write('src/Humans.Agent/Name with spaces.cs', updated)
        moved.unlink()
        self.edit('Issues', content='one')
        self.commit()
        for value in ('two', 'three'):
            destination.write_text(updated + value, encoding='utf-8')
            self.edit('Issues', content=value)
            head = self.commit()
        pairs = self.measure(head)['pairs']
        self.assertEqual(len(pairs[0].pop('examples')), 3)
        self.assertEqual(pairs, [
            {'a': 'Agent', 'b': 'Issues', 'together': 3, 'touchesA': 3, 'touchesB': 3},
        ])

    def test_counts_only_non_merge_commits_and_honors_churn_override(self):
        self.edit('Agent', content='branch')
        side = self.commit()
        self.write('src/Humans.Agent/Code.extra', 'tip')
        self.git('add', '-A')
        tree = self.git('write-tree')
        merge = self.git('commit-tree', tree, '-p', self.base, '-p', side, '-m', 'Merge')
        settings = {**SETTINGS, 'churn': {'kinds': {'prod': r'^src/.*\.extra$'}}}
        self.assertEqual(self.measure(merge)['commits'], 1)
        self.assertEqual(self.measure(merge, settings=settings)['commits'], 0)
        self.assertEqual(self.measure(self.commit(), settings=settings)['commits'], 1)

    def test_ranks_by_jaccard_then_support_and_caps_display(self):
        for index in range(3):
            self.edit('A', 'B', 'C', 'D', 'E', content=str(index))
            self.commit()
            self.edit('F', 'G', content=str(index))
            self.commit()
        for index in range(3, 6):
            self.edit('F', 'G', content=str(index))
            self.commit()
        self.edit('F', content='single')
        self.commit()
        self.edit('G', content='single')
        self.commit()
        self.edit('A', content='single')
        head = self.commit()

        result = self.measure(head)
        self.assertEqual(result['pairCount'], 11)
        self.assertEqual(len(result['pairs']), 10)
        self.assertTrue(all(len(row['examples']) == 3 for row in result['pairs']))
        pairs = [(row['a'], row['b']) for row in result['pairs']]
        self.assertEqual(pairs[:6], [('B', 'C'), ('B', 'D'), ('B', 'E'), ('C', 'D'), ('C', 'E'), ('D', 'E')])
        self.assertEqual(pairs[6:], [('F', 'G'), ('A', 'B'), ('A', 'C'), ('A', 'D')])


if __name__ == '__main__':
    unittest.main()
