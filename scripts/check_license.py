from pathlib import Path
import hashlib, json
root = Path(__file__).resolve().parents[1]
expected = '29c36e08f52518c71aaf7d258c7223e173f9d3de02eda79bf22b0c0b6678ae36'
def check():
    rows = json.loads((root/'catalog.json').read_text('utf8'))['components']
    for p in [root] + [root/r['module_source'] for r in rows.values()]:
        if hashlib.sha256((p/'LICENSE').read_bytes().replace(b'\r\n',b'\n')).hexdigest() != expected:
            raise ValueError(f'License differs in {p}')
        for name in ('README.md','README.en.md'):
            if 'MITNC-1.0' not in (p/name).read_text('utf8'):
                raise ValueError(str(p/name))
    if (root/'meta/workspace/LICENSE-MITNC.txt').read_bytes() != (root/'meta/LICENSE').read_bytes():
        raise ValueError('Installed Meta license differs')
    print(len(rows)+1, 'license checks passed')
if __name__ == '__main__':
    check()
