from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

import link_transfer_ui as ui


class UISettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.settings = self.base / '.file_transfer_settings.json'
        self.selected = self.base / 'shared'
        self.selected.mkdir()
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.temp.cleanup()
            self.skipTest(f'Tk desktop unavailable: {exc}')
        self.root.withdraw()
        self.app = ui.App(self.root, settings_path=self.settings)
        self.root.withdraw()

    def tearDown(self):
        if hasattr(self, 'root'):
            self.root.destroy()
        self.temp.cleanup()

    def test_first_run_is_empty_and_cannot_start(self):
        self.assertEqual(self.app.folder.get(), '')
        self.assertEqual(str(self.app.start_btn['state']), 'disabled')
        self.assertEqual(self.app.folder_btn['text'], '选择目录')
        with patch.object(ui.messagebox, 'showinfo') as info, patch.object(ui.core, 'prepare_tunnel') as prepare:
            self.app.start()
            info.assert_called_once()
            prepare.assert_not_called()
        self.assertFalse(self.settings.exists())

    def test_select_then_restart_restores_directory(self):
        with patch.object(ui.filedialog, 'askdirectory', return_value=str(self.selected)):
            self.app.choose_folder()
        self.assertEqual(self.app.folder.get(), str(self.selected.resolve()))
        self.assertEqual(str(self.app.start_btn['state']), 'normal')
        self.root.destroy()
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = ui.App(self.root, settings_path=self.settings)
        self.assertEqual(self.app.folder.get(), str(self.selected.resolve()))
        self.assertEqual(str(self.app.start_btn['state']), 'normal')

    def test_cancel_keeps_existing_selection(self):
        ui.save_folder(self.settings, self.selected)
        self.app.folder.set(str(self.selected))
        with patch.object(ui.filedialog, 'askdirectory', return_value=''):
            self.app.choose_folder()
        self.assertEqual(self.app.folder.get(), str(self.selected))
        self.assertEqual(ui.load_saved_folder(self.settings), str(self.selected))

    def test_missing_directory_is_not_automatically_created(self):
        gone = self.base / 'no-longer-present'
        self.app.folder.set(str(gone))
        with patch.object(ui.messagebox, 'showerror') as error:
            self.assertIsNone(self.app.selected_folder())
            error.assert_called_once()
        self.assertFalse(gone.exists())

    def test_save_failure_keeps_previous_choice(self):
        self.app.folder.set(str(self.selected))
        other = self.base / 'other'
        other.mkdir()
        with patch.object(ui.filedialog, 'askdirectory', return_value=str(other)), \
                patch.object(ui, 'save_folder', side_effect=OSError('read-only')), \
                patch.object(ui.messagebox, 'showerror') as error:
            self.app.choose_folder()
        error.assert_called_once()
        self.assertEqual(self.app.folder.get(), str(self.selected))


if __name__ == '__main__':
    unittest.main()
