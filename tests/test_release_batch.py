import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import check_release_batch as batch


class ReleaseBatch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.row = dict(module_source='meta', revision='b'*40, version='2.1.0',
                        repository='https://github.com/ZhongTyler/AWS-Meta.git')
        self.make('meta', 'AWS-Meta', '2.1.0', 'b'*40)
        self.make('aws', 'AgentWorkSpace', '2.5.0', 'a'*40)

    def make(self, key, repo, version, commit):
        d = self.root / key
        d.mkdir()
        tag = 'v' + version
        names = [f'{repo}-{version}.zip']
        if key == 'aws':
            names.append(f'{repo}-{version}-full.zip')
        sums = ''.join('e'*64 + '  ' + name + '\n' for name in names).encode()
        (d / 'SHA256SUMS.txt').write_bytes(sums)
        hashes = dict.fromkeys(names, 'e'*64)
        hashes['SHA256SUMS.txt'] = hashlib.sha256(sums).hexdigest()
        receipt = dict(tag=tag, commit=commit, shallow=True, assets=hashes, thin=True, offline=True,
                       inventory=dict(id=key, verified=True, version=version, files=1))
        release = batch.release_metadata.create_payload(tag, 'Test patch', 'Notes')
        release.update(html_url=f'https://github.com/ZhongTyler/{repo}/releases/tag/{tag}',
                       published_at='2026-12-21', assets=[
                           dict(name=k, state='uploaded', size=1, digest='sha256:' + v)
                           for k, v in hashes.items()])
        for name, value in [('published', release), ('anonymous', receipt)]:
            (d / (name + '.json')).write_text(json.dumps(value), encoding='utf8')

    def check(self):
        catalog = dict(version='2.5.0', components={'meta': self.row})
        with patch.object(batch, 'git', side_effect=[
                'a'*40, json.dumps(catalog), '160000 commit ' + 'b'*40 + '\tmeta']):
            batch.main('v2.5.0', self.root)

    def test_complete_and_tag_only(self):
        self.check()
        (self.root / 'meta/published.json').unlink()
        with self.assertRaisesRegex(ValueError, 'meta:'):
            self.check()

    def test_inconsistent_receipts(self):
        for path, field, value in [
                ('meta/anonymous', 'commit', 'c'*40), ('aws/anonymous', 'offline', False),
                ('meta/published', 'draft', True), ('aws/published', 'assets', []),
                ('meta/published', 'html_url', 'https://example.org')]:
            with self.subTest(field=field):
                f = self.root / (path + '.json')
                original = f.read_bytes()
                f.write_text(json.dumps({**json.loads(original), field: value}), encoding='utf8')
                with self.assertRaises(ValueError):
                    self.check()
                f.write_bytes(original)

    def test_bad_checksum(self):
        (self.root / 'aws/SHA256SUMS.txt').write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError, 'checksum'):
            self.check()

    def test_wrong_gitlink(self):
        self.row['revision'] = 'a'*40
        with self.assertRaisesRegex(ValueError, 'gitlinks'):
            self.check()
