import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from link_transfer_ui import load_saved_folder, save_folder


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.settings = self.base / '.file_transfer_settings.json'

    def test_fresh_install_is_empty_and_does_not_write(self):
        self.assertEqual(load_saved_folder(self.settings), '')
        self.assertFalse(self.settings.exists())

    def test_selected_folder_survives_reload(self):
        folder = self.base / 'shared'
        folder.mkdir()
        save_folder(self.settings, folder)
        self.assertEqual(load_saved_folder(self.settings), str(folder))
        self.assertEqual(json.loads(self.settings.read_text(encoding='utf-8')), {'folder': str(folder)})

    def test_invalid_settings_fail_to_empty(self):
        for text in ('{broken', '[]', 'null', '{"folder": 42}', '{"folder": ""}', '{"folder": "."}'):
            with self.subTest(text=text):
                self.settings.write_text(text, encoding='utf-8')
                self.assertEqual(load_saved_folder(self.settings), '')

    def test_failed_replace_preserves_previous_settings(self):
        old = self.base / 'old'
        save_folder(self.settings, old)
        with patch.object(Path, 'replace', side_effect=OSError('simulated write failure')):
            with self.assertRaises(OSError):
                save_folder(self.settings, self.base / 'new')
        self.assertEqual(load_saved_folder(self.settings), str(old))
        self.assertEqual(list(self.base.glob('.settings-*.tmp')), [])


if __name__ == '__main__':
    unittest.main()
