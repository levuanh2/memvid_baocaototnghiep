import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import prepare as p


class Export(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / 'fake.html'
        self.dest = self.root / 'export'
        rows = [dict(id=i, split='development' if i < 78 else 'test') for i in range(228)]
        raw = json.dumps(dict(rows=[dict(row, ai='fake') for row in rows]))
        digest = p.sha(raw)
        html = f"const D={raw},digest='{digest}'"
        self.src.write_text(html, encoding='utf8')
        self.expected = json.dumps(dict(rows=rows, digest=digest))
        pins = patch.multiple(p, SOURCE=p.sha(html), DIGEST=digest, PACK=p.sha(self.expected))
        pins.start()
        self.addCleanup(pins.stop)

    def export(self):
        p.main(['--private-local-confirmed', str(self.src), str(self.dest)])

    def test_direct_requires_confirmation(self):
        with self.assertRaisesRegex(ValueError, 'Confirm private'):
            p.prepare(self.src, self.dest)

    @patch.object(p, 'inside_git', lambda parent: False)
    def test_success(self):
        self.export()
        self.assertEqual((self.dest / 'packet.json').read_text(), self.expected)
        self.assertNotIn('fake', (self.dest / 'StudyMap_228_import.html.in').read_text())
        with self.assertRaises(FileExistsError):
            self.export()

    @patch.object(p, 'inside_git', lambda parent: False)
    def test_failure_retry(self):
        original = Path.write_bytes

        def fail(path, data):
            if path.name == 'packet.json':
                raise OSError
            return original(path, data)

        with patch.object(Path, 'write_bytes', fail), self.assertRaises(OSError):
            self.export()
        self.assertEqual(list(self.root.iterdir()), [self.src])
        self.export()

    def test_missing_parent(self):
        self.dest /= 'new'
        with self.assertRaises(FileNotFoundError):
            self.export()

    def test_race(self):
        stage = self.root / 'stage'
        stage.mkdir()
        self.dest.mkdir()
        with self.assertRaises(FileExistsError):
            p.publish(stage, self.dest)

    def test_git(self):
        (self.root / '.git').touch()
        folder = self.root / 'child'
        folder.mkdir(mode=0o700)
        self.dest = folder / 'export'
        with self.assertRaisesRegex(ValueError, 'outside Git'):
            self.export()
        self.assertFalse(self.dest.exists())
