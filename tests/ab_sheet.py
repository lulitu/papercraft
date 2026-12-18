"""Blindness and label checks for ab_sheet.py. Run with python -I -B tests/ab_sheet.py."""
import contextlib
import io
import json
import runpy
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

SKILL = Path(__file__).resolve().parents[1] / 'skills/papercraft'
sheet = runpy.run_path(str(SKILL / 'scripts/ab_sheet.py'))


class SheetLabels(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.paths = []
        for label, source in [('مكتبة', 'pine-forest'), ('שלום', 'snow-hamlet'), ('Panel 2', 'spring-gardens')]:
            path = self.folder / (label + '.jpg')
            shutil.copyfile(SKILL / 'assets/gallery' / (source + '.jpg'), path)
            self.paths.append(str(path))

    def render(self, *options):
        output = self.folder / 'out.png'
        args = ['--ref', *self.paths, '--height', '180', '--crop', '0,0,0.5,0.5', '--out', str(output), *options]
        with contextlib.redirect_stdout(io.StringIO()):
            sheet['main'](args)
        key = json.loads((self.folder / 'keys/out.json').read_text(encoding='utf-8'))
        return output.read_bytes(), key

    def test_blind_output_ignores_filenames(self):
        with patch.dict(sheet['main'].__globals__, reveal_font=Mock(side_effect=AssertionError)):
            original, key = self.render()
            for i, src in enumerate(self.paths):
                dest = self.folder / f'{i}.jpg'
                shutil.copyfile(src, dest)
                self.paths[i] = str(dest)
            self.assertEqual(original, self.render()[0])
            self.assertEqual(list(key['labels']), ['A', 'B', 'C'])

    def test_revealed_labels_keep_logical_order_in_key(self):
        shape = Mock(return_value='printed')
        with patch.dict(sheet['main'].__globals__, reveal_font=lambda px: (sheet['font'](px), shape)):
            _, key = self.render('--reveal')
        self.assertEqual(shape.call_count, 4)  # two RTL names on both the main and detail rows
        self.assertEqual(list(key['labels']), ['REF مكتبة', 'שלום', 'Panel 2'])
        self.assertEqual(list(key['labels'].values()), self.paths)

    def test_fallback_keeps_all_files_even_when_a_panel_name_is_taken(self):
        with patch.dict(sheet['main'].__globals__, reveal_font=lambda px: (None, None)):
            with contextlib.redirect_stderr(io.StringIO()) as warnings:
                _, key = self.render('--reveal')
        self.assertIn('RTL', warnings.getvalue())
        self.assertEqual(key['reference'], 'REF Panel 1')
        self.assertEqual(list(key['labels'].values()), self.paths)


if __name__ == '__main__':
    unittest.main()
