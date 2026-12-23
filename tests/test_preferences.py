"""Applied test draft; canonical tests live in the program repository."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import preferences
import settings


class PreferenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'settings.json'
        self.path.write_text(json.dumps({'walls': {'deny': ['private']}, 'secret': 'fixture-only'}), encoding='utf-8')
        self.config = patch.object(settings, 'CONFIG', self.path)
        self.config.start()

    def tearDown(self):
        self.config.stop()
        settings.forget()
        self.tmp.cleanup()

    def test_whitelist_hides_unrelated_configuration(self):
        data = preferences.snapshot()
        self.assertNotIn('secret', data)
        self.assertNotIn('walls', data)
        # The Fable section left with its page; a saved old choice is not read back.
        self.assertNotIn('features', data)
        self.assertNotIn('fable', data)

    def test_atomic_save_preserves_unrelated_sections(self):
        before = preferences.snapshot()
        after = preferences.save({'appearance': {'background': 'studio'}}, before['revision'])
        stored = json.loads(self.path.read_text())
        self.assertEqual({'deny': ['private']}, stored['walls'])
        self.assertEqual('fixture-only', stored['secret'])
        self.assertEqual('studio', after['appearance']['background'])
        self.assertTrue(after['appearance_saved'])
        self.assertNotEqual(before['revision'], after['revision'])
        self.assertEqual('studio', settings.section('ui')['appearance']['background'])

    def test_look_is_one_of_the_six_or_nothing(self):
        # The page builds a file path from it (ui/looks.js), so "fits the id pattern" is not enough.
        before = preferences.snapshot()
        # Ink & Edge is the default.
        self.assertEqual('ink', before['appearance']['look'])
        with self.assertRaises(preferences.PreferenceError):
            preferences.save({'appearance': {'look': 'made-up'}}, before['revision'])
        after = preferences.save({'appearance': {'look': 'hanging'}}, before['revision'])
        self.assertEqual('hanging', after['appearance']['look'])

    def test_stale_revision_does_not_overwrite_other_editor(self):
        first = preferences.snapshot()
        preferences.save({'appearance': {'background': 'petals'}}, first['revision'])
        with self.assertRaises(preferences.PreferenceError) as caught:
            preferences.save({'appearance': {'background': 'layers'}}, first['revision'])
        self.assertEqual(409, caught.exception.status)
        self.assertEqual('petals', preferences.snapshot()['appearance']['background'])

    def test_corrupt_file_is_not_reset_on_save(self):
        first = preferences.snapshot()
        self.path.write_text('{broken', encoding='utf-8')
        with self.assertRaises(preferences.PreferenceError):
            preferences.save({'appearance': {'background': 'petals'}}, first['revision'])
        self.assertEqual('{broken', self.path.read_text())

    def test_replacement_failure_preserves_original(self):
        before = self.path.read_bytes()
        revision = preferences.snapshot()['revision']
        with patch.object(preferences.os, 'replace', side_effect=OSError('fixture failure')):
            with self.assertRaises(preferences.PreferenceError) as caught:
                preferences.save({'appearance': {'background': 'petals'}}, revision)
        self.assertEqual(503, caught.exception.status)
        self.assertEqual(before, self.path.read_bytes())

    def test_unlisted_or_wrongly_typed_fields_cannot_be_written(self):
        revision = preferences.snapshot()['revision']
        for changes in ({'walls': {'deny': []}}, {'appearance': {'cwd': '/'}},
                        {'features': {'fable_enabled': 'true'}}, {'appearance': {'background': '../file'}}):
            with self.subTest(changes=changes), self.assertRaises(preferences.PreferenceError):
                preferences.save(changes, revision)
        self.assertEqual(revision, preferences.snapshot()['revision'])


if __name__ == '__main__':
    unittest.main()


class AppearanceKeysTests(unittest.TestCase):
    """The page's list and the service's defaults are one list in two languages (glass scene)."""

    def test_page_and_service_name_the_same_appearance_keys(self):
        import re
        from pathlib import Path
        import preferences
        source = (Path(__file__).resolve().parents[1] / 'ui' / 'settings.js').read_text(encoding='utf-8')
        listed = re.search(r"export const APPEARANCE_KEYS = \[([^\]]*)\]", source).group(1)
        self.assertEqual(set(re.findall(r"'([a-z]+)'", listed)), set(preferences.DEFAULTS))
        self.assertEqual('layers', preferences.DEFAULTS['background'])
