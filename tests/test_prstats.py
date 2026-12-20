from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'collect'))
import prstats
import target


class PrStatsRepoTests(unittest.TestCase):
    def test_moved_target_splits_days_between_repos(self):
        t = {'gh': 'new/repo', 'moved': {'from': 'old/repo', 'on': '2026-12-19'}}
        self.assertEqual(target.repos(t), [('old/repo', None, '2026-12-19'), ('new/repo', '2026-12-19', None)])
        self.assertEqual(target.repos_on(t, '2026-12-18'), ['old/repo'])
        self.assertEqual(target.repos_on(t, '2026-12-19'), ['old/repo', 'new/repo'])
        self.assertEqual(target.repos_on(t, '2026-12-20'), ['new/repo'])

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
