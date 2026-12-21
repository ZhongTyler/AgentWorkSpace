"""Check the complete release batch against an immutable AWS tag and saved receipts."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import release_metadata

ROOT = Path(__file__).resolve().parents[1]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT).decode().strip()


def verify(directory, key, repo, version, commit):
    tag = 'v' + version
    url = f'https://github.com/ZhongTyler/{repo}/releases/tag/{tag}'
    published = json.loads((directory / 'published.json').read_bytes())
    receipt = json.loads((directory / 'anonymous.json').read_bytes())
    release_metadata.check(published)
    require(published['html_url'] == url and published['tag_name'] == tag
            and published['draft'] is False and published['prerelease'] is False
            and published['published_at'], 'wrong repository, version or release status')
    require(receipt['tag'] == tag and receipt['commit'] == commit
            and receipt['shallow'] is True, 'anonymous checkout mismatch')
    archives = {f'{repo}-{version}.zip'}
    if key == 'aws':
        archives.add(f'{repo}-{version}-full.zip')
        require(receipt['thin'] is True and receipt['offline'] is True, 'installation incomplete')
    else:
        inv = receipt['inventory']
        require(inv['verified'] is True and inv['id'] == key and inv['version'] == version
                and inv['files'] > 0, 'module inventory mismatch')
    names = archives | {'SHA256SUMS.txt'}
    assets = published['assets']
    require(len(assets) == len(names) and {a['name'] for a in assets} == names
            and set(receipt['assets']) == names, 'missing, duplicate or unexpected asset')
    for asset in assets:
        name = asset['name']
        digest = receipt['assets'][name]
        require(asset['state'] == 'uploaded' and asset['size'] > 0
                and re.fullmatch('[0-9a-f]{64}', digest)
                and asset['digest'] == 'sha256:' + digest, f'{name}: download mismatch')
    sums = (directory / 'SHA256SUMS.txt').read_bytes()
    lines = sums.decode('ascii').splitlines()
    require(hashlib.sha256(sums).hexdigest() == receipt['assets']['SHA256SUMS.txt']
            and sorted(lines) == sorted(receipt['assets'][a] + '  ' + a for a in archives),
            'checksum manifest mismatch')


def main(tag, receipts):
    require(release_metadata.TAG.fullmatch(tag), 'invalid release tag')
    ref = 'refs/tags/' + tag
    commit = git('rev-parse', '--verify', ref + '^{commit}')
    catalog = json.loads(git('show', commit + ':catalog.json'))
    require('v' + catalog['version'] == tag, 'catalog version mismatch')
    rows = catalog['components']
    links = {}
    for line in git('ls-tree', '-r', commit).splitlines():
        info, path = line.split('\t', 1)
        if info.startswith('160000 '):
            links[path] = info.split()[2]
    require(links and len(rows) == len(links) and 'aws' not in rows
            and links == {r['module_source']: r['revision'] for r in rows.values()},
            'catalog and gitlinks disagree')
    batch = {'aws': ('AgentWorkSpace', catalog['version'], commit)}
    for key, row in rows.items():
        match = re.fullmatch(r'https://github.com/ZhongTyler/(AWS-[A-Za-z0-9-]+)\.git', row['repository'])
        require(match and re.fullmatch('[a-z0-9-]+', key), 'invalid module identity')
        batch[key] = (match[1], row['version'], row['revision'])
    errors = []
    for key, identity in batch.items():
        try:
            verify(receipts / key, key, *identity)
        except (OSError, KeyError, ValueError, TypeError) as exc:
            errors.append(f'{key}: {exc}')
    require(not errors, '\n'.join(errors))
    print(f'{tag}: {len(batch)} release receipts verified')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tag')
    parser.add_argument('receipts', type=Path)
    args = parser.parse_args()
    try:
        main(args.tag, args.receipts)
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
