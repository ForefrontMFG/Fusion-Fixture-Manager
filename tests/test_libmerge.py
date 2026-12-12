import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from fm import libmerge as lm  # noqa: E402


def fx(name, updated='2026-01-01T00:00:00'):
    return {'name': name, 'updated': updated}


class TestMergeMap(unittest.TestCase):
    def test_both_add_different_keys(self):
        base = {'a': fx('A')}
        local = {'a': fx('A'), 'b': fx('B')}
        remote = {'a': fx('A'), 'c': fx('C')}
        self.assertEqual(sorted(lm.merge_map(base, local, remote)), ['a', 'b', 'c'])

    def test_remote_edit_kept_when_local_untouched(self):
        base = {'a': fx('A')}
        self.assertEqual(lm.merge_map(base, base, {'a': fx('A2', '2026-02-01')})['a']['name'], 'A2')

    def test_local_removal(self):
        base = {'a': fx('A'), 'b': fx('B')}
        self.assertEqual(sorted(lm.merge_map(base, {'b': fx('B')}, base)), ['b'])

    def test_remote_removal(self):
        base = {'a': fx('A'), 'b': fx('B')}
        self.assertEqual(sorted(lm.merge_map(base, base, {'a': fx('A')})), ['a'])

    def test_removed_here_edited_there_keeps_edit(self):
        base = {'a': fx('A')}
        self.assertEqual(lm.merge_map(base, {}, {'a': fx('A2', '2026-02-01')})['a']['name'], 'A2')

    def test_both_edit_newest_wins(self):
        base = {'a': fx('A')}
        local = {'a': fx('mine', '2026-03-01')}
        remote = {'a': fx('theirs', '2026-04-01')}
        self.assertEqual(lm.merge_map(base, local, remote)['a']['name'], 'theirs')
        self.assertEqual(lm.merge_map(base, {'a': fx('mine', '2026-05-01')}, remote)['a']['name'], 'mine')

    def test_both_edit_no_stamp_local_wins(self):
        self.assertEqual(lm.merge_map({'k': 1}, {'k': 2}, {'k': 3})['k'], 2)

    def test_first_sync_is_union(self):
        merged = lm.merge_map(None, {'a': fx('A')}, {'b': fx('B')})
        self.assertEqual(sorted(merged), ['a', 'b'])


class TestFiles(unittest.TestCase):
    def test_library(self):
        m = lm.merge('fixture_library.json', None, {'version': 1, 'fixtures': {'u1': fx('V')}},
                     {'version': 1, 'fixtures': {'u2': fx('J')}})
        self.assertEqual(sorted(m['fixtures']), ['u1', 'u2'])

    def test_presets_all_maps(self):
        base = {'presets': {}, 'locations': {}, 'settings': {'stock_rule': {'side_cm': 0.1}}}
        local = {'presets': {'p': fx('P')}, 'locations': {}, 'settings': {'stock_rule': {'side_cm': 0.1}}}
        remote = {'presets': {}, 'locations': {'TRT': {'machine_id': 'm'}},
                  'settings': {'stock_rule': {'side_cm': 0.2}}}
        m = lm.merge('fixture_presets.json', base, local, remote)
        self.assertIn('p', m['presets'])
        self.assertIn('TRT', m['locations'])
        self.assertEqual(m['settings']['stock_rule']['side_cm'], 0.2)

    def test_same(self):
        self.assertTrue(lm.same(None, {'version': 1, 'fixtures': {}}))
        self.assertFalse(lm.same({'fixtures': {'a': 1}}, {'fixtures': {}}))


class ReviewCasesTest(unittest.TestCase):
    def test_removed_on_both_sides(self):
        self.assertEqual(lm.merge_map({'a': 1, 'b': 2}, {'b': 2}, {'b': 2}), {'b': 2})

    def test_empty_local_against_base_removes_everything(self):
        # why hubsync refuses to merge an unreadable local file instead of treating it as empty
        self.assertEqual(lm.merge_map({'a': 1}, {}, {'a': 1}), {})

    def test_unknown_top_level_keys_are_kept(self):
        out = lm.merge_library({'version': 1, 'fixtures': {}}, {'version': 1, 'fixtures': {}},
                               {'version': 1, 'fixtures': {}, 'tags': ['x']})
        self.assertEqual(out['tags'], ['x'])
        out = lm.merge_presets(None, {'version': 1, 'presets': {}, 'extra': 1}, None)
        self.assertEqual(out['extra'], 1)

    def test_both_sides_same_change_is_not_a_conflict(self):
        b, l = {'a': {'n': 1}}, {'a': {'n': 2, 'updated': 't1'}}
        self.assertEqual(lm.merge_map(b, l, dict(l)), l)


if __name__ == '__main__':
    unittest.main()
