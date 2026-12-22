import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'collect'))
import prstats
import target


class PrStatsRepoTests(unittest.TestCase):
    def test_moved_target_splits_days_between_repos(self):
        t = {'gh': 'new/repo', 'moved': {'from': 'old/repo', 'date': '2026-12-19'}}
        self.assertEqual(target.repos(t), [('old/repo', None, '2026-12-19'), ('new/repo', '2026-12-19', None)])
        self.assertEqual(target.repos_on(t, '2026-12-18'), ['old/repo'])
        self.assertEqual(target.repos_on(t, '2026-12-19'), ['old/repo', 'new/repo'])
        self.assertEqual(target.repos_on(t, '2026-12-20'), ['new/repo'])

    def test_humans_target_names_both_repos(self):
        self.assertEqual([r for r, _, _ in target.repos(target.load())], ['peterdrier/Humans', 'nobodies-collective/Humans'])

    def test_promotion_prs_are_not_counted(self):
        def pr(n, head, merged):
            return dict(number=n, title='t', user=dict(login='peterdrier', type='User'), head=dict(ref='b', repo=dict(full_name=head)),
                        created_at=merged, merged_at=merged, closed_at=merged, updated_at=merged, draft=False, merge_commit_sha=None)
        old, new = 'peterdrier/Humans', 'nobodies-collective/Humans'
        listing = {f'/repos/{old}/pulls': [pr(7, old, '2026-12-18T10:00:00Z')],
                   f'/repos/{new}/pulls': [pr(8, new, '2026-12-20T10:00:00Z'), pr(7, new, '2026-12-19T17:00:00Z'),
                                           pr(6, old, '2026-12-19T01:00:00Z')]}
        with tempfile.TemporaryDirectory() as out, \
                patch.object(prstats, 'paged', side_effect=lambda path, **kw: iter(listing.get(path, []))), \
                patch.object(sys, 'argv', ['prstats.py', '--repo', '.', '--out', out]):
            prstats.main()
            opened = {p.stem: json.loads(p.read_bytes())['opened'] for p in Path(out, 'prs').glob('2026-*.json')}
        self.assertEqual(opened, {'2026-12-18': 1, '2026-12-19': 1, '2026-12-20': 1})

    def test_cache_paths_keep_first_repo_files(self):
        repos = [('old/repo', None, 'x'), ('new/repo', 'x', None)]
        self.assertEqual(prstats.cache_paths('prs', repos, 'old/repo'), ('prs/raw.jsonl', 'prs/cursor.json'))
        self.assertEqual(prstats.cache_paths('prs', repos, 'new/repo'),
                         ('prs/raw-new-repo.jsonl', 'prs/cursor-new-repo.json'))

    def test_in_window_bounds_are_inclusive(self):
        self.assertTrue(prstats.in_window('2026-12-19', None, '2026-12-19'))
        self.assertTrue(prstats.in_window('2026-12-19', '2026-12-19', None))
        self.assertFalse(prstats.in_window('2026-12-18', '2026-12-19', None))


if __name__ == '__main__':
    unittest.main()
