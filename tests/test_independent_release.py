"""Current independent modules and actual preceding-release migration."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import workspace as w
import federation as f
import module_manager
import module_docs
from release_history import published_bundle


class IndependentRelease(unittest.TestCase):
    def command(self, *args, cwd=None, ok=True):
        result = subprocess.run(list(map(str, args)), cwd=cwd, capture_output=True, text=True, encoding='utf8', errors='replace', timeout=300)
        if ok:
            self.assertEqual(0, result.returncode, (result.stdout + result.stderr)[-4000:])
        else:
            self.assertNotEqual(0, result.returncode)
        return result.stdout

    def test_all_independent_inventories_and_fixed_references(self):
        incoming = w.catalog(ROOT)
        self.assertEqual(2, incoming['schema_version'])
        self.assertEqual('2.17.0', incoming['version'])
        self.assertEqual(13, len(incoming['components']))
        for name, row in incoming['components'].items():
            with self.subTest(name=name):
                self.assertEqual([], row['required'])
                self.assertTrue(f.verify_module(ROOT, row, name)['verified'])
                module = ROOT / row['module_source']
                metadata = module_manager.manifest(module)
                for file, expected in metadata['manager']['files'].items():
                    self.assertEqual(expected, w.digest((module / '.module' / file).read_bytes()))
                for filename in ('README.md', 'README.en.md'):
                    module_docs.replace(module / filename, module_docs.block({name: metadata}, name), check=True)
        self.assertTrue(all('AWS-' in row['repository'] for row in incoming['components'].values()))

    def test_each_module_installs_without_other_modules_or_meta(self):
        incoming = w.catalog(ROOT)
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            for name in incoming['components']:
                with self.subTest(name=name):
                    target = base / name
                    target.mkdir()
                    authority = target / 'AGENTS.md'
                    authority.write_bytes(b'EXISTING HOST AUTHORITY')
                    result = w.install(ROOT, target, 'init', [name], apply=True, mode='compatible')
                    self.assertTrue(result['applied'])
                    self.assertEqual({name: incoming['components'][name]['version']}, w.state(target)['components'])
                    self.assertEqual(b'EXISTING HOST AUTHORITY', authority.read_bytes())
                    self.assertFalse((target / 'modules/meta').exists() if name != 'meta' else False)
                    if name != 'meta':
                        module_manager.verify(target / 'modules' / name)

    def test_travel_runs_from_its_own_repository_with_external_trip(self):
        module = ROOT / 'packages/travel'
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory) / 'trip'
            self.command('node', module / 'scripts/make-demo.mjs', '--project', project)
            self.command('node', module / 'scripts/travel.mjs', 'build', '--project', project)
            self.command('node', module / 'scripts/travel.mjs', 'validate', '--project', project)
            self.assertTrue((project / 'build/index.html').is_file())
            self.assertFalse((project / 'modules/meta').exists())

    def test_skills_selects_both_clients_on_a_plain_host(self):
        module = ROOT / 'packages/skills'
        names = ['task-tooling', 'research-collection', 'game-experience-design', 'dynamic-explainer']
        with tempfile.TemporaryDirectory() as directory:
            host = Path(directory)
            for platform in ('codex', 'codebuddy'):
                output = self.command(sys.executable, '-B', module / 'scripts/skills.py', 'install', '--target', host,
                                      '--platform', platform, '--names', *names, '--apply')
                self.assertTrue(json.loads(output)['applied'])
                prefix = '.agents' if platform == 'codex' else '.codebuddy'
                copied = host / prefix / 'skills'
                self.assertEqual(set(names), {p.name for p in copied.iterdir() if p.is_dir()})
                for name in names:
                    self.assertTrue((copied / name / 'SKILL.md').is_file())
                sample = 'dynamic-explainer/assets/parameter-figure.html'
                self.assertEqual((module / 'library' / sample).read_bytes(), (copied / sample).read_bytes())
            self.assertFalse((host / '.agent-workspace/state.json').exists())

    def test_game_project_creator_runs_from_its_own_repository(self):
        module = ROOT / 'packages/game-project'
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'game'
            self.command(sys.executable, '-B', module / 'scripts/create-project.py', '--target', target,
                         '--name', 'Independent Fixture', '--id', 'independent-fixture', '--apply')
            self.assertTrue((target / 'AGENTS.md').is_file())
            config = json.loads((target / 'maintenance/project-config.json').read_text('utf8'))
            self.assertEqual('independent-fixture', config['project']['id'])
            self.assertEqual('0.3.0', config['template']['version'])
            self.assertTrue((target / 'assets/index.html').is_file())
            self.assertFalse((target / 'modules/meta').exists())

    def test_tools_inner_integrity_and_external_home(self):
        module = ROOT / 'packages/tools'
        result = json.loads(self.command(sys.executable, '-B', module / 'toolbox.py', 'health', '--integrity'))
        self.assertEqual('pass', result['status'])
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / 'tools-home'
            self.command(sys.executable, '-B', module / 'prepare_home.py', '--home', home)
            result = json.loads(self.command(sys.executable, '-B', home / 'toolbox.py', 'health', '--integrity'))
            self.assertEqual('pass', result['status'])
            model = ROOT / 'packages/project-workbench/AnimationWB/desk/keeper.glb'
            original = model.read_bytes()
            report = json.loads(self.command(
                sys.executable, '-B', home / 'toolbox.py', 'run', '--workflow', 'game-development',
                '--tool', 'glb-inspect', '--action', 'inspect', '--', '--model', model))
            self.assertEqual(w.digest(original), report['source_sha256'])
            self.assertEqual(original, model.read_bytes())
            clips = {clip['name']: clip for clip in report['animation_time_ranges']}
            for name in ('grip', 'relay'):
                self.assertEqual(0, clips[name]['start_seconds'])
                self.assertAlmostEqual(1.8, clips[name]['end_seconds'], places=5)
            readme = home / 'README.md'
            readme.write_bytes(readme.read_bytes() + b'\nRECIPIENT EDIT')
            result = json.loads(self.command(sys.executable, '-B', home / 'toolbox.py', 'health', '--integrity', ok=False))
            self.assertEqual(['README.md'], next(row['changed'] for row in result['checks'] if row['check'] == 'portable_source_integrity'))

    def test_real_previous_full_and_compatible_upgrade_conflict_client_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            previous = published_bundle(ROOT, '2.16.0', base / 'previous')
            old = w.catalog(previous)
            current = w.catalog(ROOT)
            self.assertEqual(old['version'], current['previous_version'])
            changed = {'project-workbench': '0.2.0', 'research': '2.5.0',
                       'skills': '2.5.0', 'tools': '2.5.0'}
            self.assertEqual(old['components'].keys(), current['components'].keys())
            for key, row in current['components'].items():
                if key in changed:
                    self.assertEqual(changed[key], row['version'])
                    self.assertNotEqual(row['revision'], old['components'][key]['revision'])
                else:
                    self.assertEqual(old['components'][key], row, key)
            for mode in ('full', 'compatible'):
                with self.subTest(mode=mode):
                    host = base / mode
                    host.mkdir()
                    packages = list(changed) + ['brainstorm']
                    if mode == 'compatible':
                        (host / 'AGENTS.md').write_bytes(b'HOST')
                    self.assertTrue(w.install(previous, host, 'init', packages,
                                              apply=True, mode=mode)['applied'])
                    original = w.state(host)
                    state = host / '.agent-workspace/state.json'
                    before = state.read_bytes()
                    authority = (host / 'AGENTS.md').read_bytes()
                    note = host / 'projects/review.txt'
                    note.parent.mkdir(exist_ok=True)
                    note.write_bytes(b'OWNER NOTE')
                    other = host / 'modules/brainstorm/AGENTS.md'
                    other.write_bytes(other.read_bytes() + b'OWNER EDIT')
                    untouched = other.read_bytes()
                    collision = host / 'modules/research/validation/check_readback.py'
                    self.assertFalse(collision.exists())
                    collision.write_bytes(b'OWNER PROGRAM')
                    denied = w.install(ROOT, host, 'upgrade', [], apply=True)
                    self.assertFalse(denied['applied'])
                    self.assertIn(collision.relative_to(host).as_posix(), denied['conflicts'])
                    self.assertEqual(b'OWNER PROGRAM', collision.read_bytes())
                    self.assertEqual(before, state.read_bytes())
                    collision.unlink()
                    edited = host / 'modules/project-workbench/cli.mjs'
                    prior = edited.read_bytes()
                    edited.write_bytes(prior + b'// custom')
                    denied = w.install(ROOT, host, 'upgrade', [], apply=True)
                    self.assertFalse(denied['applied'])
                    self.assertIn(edited.relative_to(host).as_posix(), denied['conflicts'])
                    self.assertEqual(prior + b'// custom', edited.read_bytes())
                    self.assertEqual(before, state.read_bytes())
                    edited.write_bytes(prior)
                    preview = w.install(ROOT, host, 'upgrade', [])
                    self.assertFalse(preview['applied'])
                    self.assertFalse(preview['conflicts'])
                    upgrade = w.install(ROOT, host, 'upgrade', [], apply=True)
                    self.assertTrue(upgrade['applied'])
                    self.assertEqual(current['version'], w.state(host)['version'])
                    self.assertEqual({**original['components'], **changed}, w.state(host)['components'])
                    for key in changed:
                        self.assertTrue(module_manager.verify(host / 'modules' / key)['verified'])
                    self.assertEqual(authority, (host / 'AGENTS.md').read_bytes())
                    self.assertEqual(untouched, other.read_bytes())
                    self.assertEqual(b'OWNER NOTE', note.read_bytes())
                    content = collision.read_bytes()
                    collision.write_bytes(b'RECIPIENT REVISION')
                    self.assertFalse(w.rollback(host, upgrade['transaction'], apply=True)['applied'])
                    self.assertEqual(b'RECIPIENT REVISION', collision.read_bytes())
                    collision.write_bytes(content)
                    self.assertTrue(w.rollback(host, upgrade['transaction'], apply=True)['applied'])
                    self.assertEqual(before, state.read_bytes())
                    self.assertEqual(prior, edited.read_bytes())
                    self.assertFalse(collision.exists())
                    self.assertEqual(untouched, other.read_bytes())
                    self.assertEqual(b'OWNER NOTE', note.read_bytes())
                    self.assertEqual(authority, (host / 'AGENTS.md').read_bytes())

    def test_workbench_first_install_and_conflict_from_2151(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            previous = published_bundle(ROOT, '2.15.1', base / 'previous')
            frozen = published_bundle(ROOT, '2.16.0', base / 'frozen')
            incoming = w.catalog(frozen)
            self.assertEqual('2.15.1', w.catalog(previous)['version'])
            for mode in ('full', 'compatible'):
                with self.subTest(mode=mode):
                    host = base / mode
                    host.mkdir()
                    if mode == 'compatible': (host / 'AGENTS.md').write_bytes(b'HOST AUTHORITY')
                    packages = [n for n in w.catalog(previous)['components'] if n != 'meta'] + (['meta'] if mode == 'compatible' else [])
                    self.assertTrue(w.install(previous, host, 'init', packages, apply=True, mode=mode)['applied'])
                    authority = (host / 'AGENTS.md').read_bytes()
                    canaries = {}
                    for name in ('private/keep.txt','projects/ongoing-game/design.md','.agents/skills/user-skill/SKILL.md','.codebuddy/skills/user-skill/SKILL.md'):
                        p = host / name; p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'USER OWNED');canaries[name]=p.read_bytes()
                    unrelated = host / 'modules/brainstorm/AGENTS.md';unrelated.write_bytes(unrelated.read_bytes()+b'\nOTHER OWNER');canaries['modules/brainstorm/AGENTS.md']=unrelated.read_bytes()
                    key = 'project-workbench'
                    before = w.state(host)['components']
                    self.assertNotIn(key, before)
                    upgrade = w.install(frozen, host, 'upgrade', [], apply=True)
                    self.assertTrue(upgrade['applied'])
                    self.assertEqual(before, w.state(host)['components'])
                    self.assertEqual(incoming['version'], w.state(host)['version'])
                    own = host / 'modules/project-workbench/README.md'
                    own.parent.mkdir()
                    own.write_bytes(b'EXISTING HOST TOOL')
                    denied = w.install(frozen, host, 'add', [key], apply=True)
                    self.assertFalse(denied['applied'])
                    self.assertTrue(denied['conflicts'])
                    self.assertEqual(b'EXISTING HOST TOOL', own.read_bytes())
                    own.unlink()
                    own.parent.rmdir()
                    added = w.install(frozen, host, 'add', [key], apply=True)
                    self.assertTrue(added['applied'])
                    self.assertEqual('0.1.0', w.state(host)['components'][key])
                    self.assertTrue((own.parent / 'AnimationWB/index.html').is_file())
                    original = own.read_bytes()
                    own.write_bytes(b'LOCAL EDIT')
                    self.assertFalse(w.rollback(host, added['transaction'], apply=True)['applied'])
                    self.assertEqual(b'LOCAL EDIT', own.read_bytes())
                    own.write_bytes(original)
                    self.assertTrue(w.rollback(host, added['transaction'], apply=True)['applied'])
                    self.assertFalse(own.exists())
                    self.assertTrue(w.rollback(host, upgrade['transaction'], apply=True)['applied'])
                    self.assertEqual('2.15.1', w.state(host)['version'])
                    self.assertEqual(authority, (host/'AGENTS.md').read_bytes())
                    for name, data in canaries.items():
                        self.assertEqual(data, (host/name).read_bytes())

    def test_license_migration_full_and_compatible_upgrade_conflict_client_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            previous = published_bundle(ROOT, '2.15.0', base / 'previous')
            frozen = published_bundle(ROOT, "2.15.1", base / "licensed")
            incoming = w.catalog(frozen)
            self.assertEqual('2.15.0', w.catalog(previous)['version'])
            for mode in ('full', 'compatible'):
                with self.subTest(mode=mode):
                    host = base / mode
                    host.mkdir()
                    if mode == 'compatible': (host / 'AGENTS.md').write_bytes(b'HOST AUTHORITY')
                    packages = [n for n in incoming['components'] if n != 'meta'] + (['meta'] if mode == 'compatible' else [])
                    self.assertTrue(w.install(previous, host, 'init', packages, apply=True, mode=mode)['applied'])
                    authority = (host / 'AGENTS.md').read_bytes()
                    canaries = {}
                    for name in ('private/keep.txt','projects/ongoing-game/design.md','.agents/skills/user-skill/SKILL.md','.codebuddy/skills/user-skill/SKILL.md'):
                        p = host / name; p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'USER OWNED');canaries[name]=p.read_bytes()
                    unrelated = host / 'modules/brainstorm/AGENTS.md';unrelated.write_bytes(unrelated.read_bytes()+b'\nOTHER OWNER');canaries['modules/brainstorm/AGENTS.md']=unrelated.read_bytes()
                    edited = host / 'modules/research/LICENSE'
                    old = edited.read_bytes();edited.write_bytes(old+b'\nOWNER EDIT')
                    denied = w.install(frozen, host, 'upgrade', [], apply=True)
                    self.assertTrue(denied['conflicts']);self.assertEqual(old+b'\nOWNER EDIT',edited.read_bytes());edited.write_bytes(old)
                    collision = host / ('LICENSE-MITNC.txt' if mode=='full' else 'modules/meta/LICENSE-MITNC.txt')
                    self.assertFalse(collision.exists());collision.write_bytes(b'USER FILE');state=(host / '.agent-workspace/state.json').read_bytes()
                    denied=w.install(frozen,host,'upgrade',[],apply=True)
                    self.assertIn(collision.relative_to(host).as_posix(),denied['conflicts']);self.assertFalse(denied['applied']);self.assertEqual(b'USER FILE',collision.read_bytes());self.assertEqual(state,(host / '.agent-workspace/state.json').read_bytes());collision.unlink()
                    result=w.install(frozen,host,'upgrade',[],apply=True);self.assertTrue(result['applied']);self.assertEqual('2.15.1',w.state(host)['version']);self.assertEqual('2.4.1',w.state(host)['components']['research']);self.assertTrue(collision.is_file())
                    self.assertEqual({k:r['version'] for k,r in incoming['components'].items()}, w.state(host)['components'])
                    self.assertEqual((frozen/'meta/workspace/AGENTS.md').read_bytes(), (host/('AGENTS.md' if mode=='full' else 'modules/meta/AGENTS.md')).read_bytes())
                    if mode=='compatible':self.assertEqual(authority,(host/'AGENTS.md').read_bytes())
                    self.assertTrue(w.rollback(host,result['transaction'],apply=True)['applied']);self.assertEqual('2.15.0',w.state(host)['version']);self.assertFalse(collision.exists());self.assertEqual(old,edited.read_bytes());self.assertEqual(authority,(host/'AGENTS.md').read_bytes())
                    for name,data in canaries.items():self.assertEqual(data,(host/name).read_bytes())


if __name__ == '__main__':
    unittest.main()
