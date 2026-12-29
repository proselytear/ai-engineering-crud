"""Offline checks for the Python entrypoint in start/compose.yaml. Only Git is simulated."""
from contextlib import chdir, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import patch

START = Path(__file__).resolve().parent
KIT = START / 'kit'
PROGRAM = compile(textwrap.dedent((START / 'compose.yaml').read_text(encoding='utf-8')
                  .split('      - |\n', 1)[1].split('    command: []', 1)[0]), 'init', 'exec')
PINS = json.loads((KIT / 'versions.json').read_text())
EARLY = ['intro', *(f'm{i:02}' for i in range(1, 11))]
PLATFORM = [f'm{i:02}' for i in range(11, 17)]
FULL = ['m17', 'm18', *(f'u{i:02}' for i in range(1, 9)), 'outro']


def offline_git(cmd, *, cwd, **kwargs):
    assert cmd[0] == 'git'
    if cmd[1] == '--version':
        return 'git version offline'
    if cmd[1] == 'clone':
        url, path = cmd[-2:]
        repo = Path(path)
        (repo / '.git').mkdir(parents=True)
        (repo / '.git/origin').write_text(url)
        (repo / '.git/head').write_text('0' * 40)
        (repo / 'compose.yaml').write_text('services: {}\n')
        if url.endswith('/ai-engineering-crud.git'):
            shutil.copytree(KIT, repo / 'start/kit')
        return ''
    if cmd[1] == 'switch':
        if cmd[3] == 'course':
            (cwd / '.git/head').write_text(cmd[4])
        return ''
    if cmd[-1] == 'remote.origin.url':
        return (cwd / '.git/origin').read_text()
    if cmd[-1] == '--show-toplevel':
        return str(cwd)
    if cmd[-1] == 'HEAD^{commit}':
        return (cwd / '.git/head').read_text()
    raise AssertionError(cmd)


def install(work, *args, git=offline_git):
    with (chdir(work), redirect_stdout(StringIO()) as out, patch.object(sys, 'argv', ['init', *args]),
          patch('subprocess.check_output', side_effect=git), patch('os.getuid', return_value=1000)):
        exec(PROGRAM, {})
        return out.getvalue()


class Installer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.crud = self.work / 'ai-engineering-crud'
        self.shared = self.work / 'compose.yaml'

    def test_all_direct_entries_and_repeats(self):
        modules = json.loads((KIT / 'modules.json').read_text())
        route = json.loads((START.parent / 'course/route.json').read_text(encoding='utf-8'))
        self.assertEqual(list(modules), list(route))
        self.assertEqual(list(modules), EARLY + PLATFORM + FULL)
        for unit, config in modules.items():
            with self.subTest(unit=unit):
                self.assertEqual(config['app'], route[unit]['app'])
                work = self.work / unit
                work.mkdir()
                output = install(work, '--module', unit)
                expected = ['crud'] if unit in EARLY else ['crud', 'harness']
                if unit in FULL:
                    expected.append('evals')
                self.assertEqual(config['repos'], expected)
                self.assertEqual(sorted(p.name for p in work.iterdir() if p.is_dir()),
                                 sorted('ai-engineering-' + slug for slug in expected))
                directory = 'workspace/ai-engineering-crud' if unit in EARLY else 'workspace'
                self.assertIn(f'cd {directory}\n', output)
                self.assertIn('study doctor ' + unit, output)
                sample = '' if unit == 'intro' else ' --from-sample'
                self.assertIn(f'study start {unit}{sample}\n', output)
                if unit == 'm08':
                    self.assertLess(output.index('запишите свой прогноз'), output.index('study start m08'))
                    self.assertIn('из М07 уберите --from-sample', output)
                for slug in expected[1:]:
                    self.assertIn(PINS[slug], output)
                if unit not in EARLY:
                    template = 'compose.yaml' if unit in FULL else 'harness.yaml'
                    self.assertEqual((work / 'compose.yaml').read_bytes(), (KIT / template).read_bytes())
                    self.assertEqual((work / 'Makefile').read_bytes(), (KIT / 'Makefile').read_bytes())
                else:
                    self.assertFalse((work / 'compose.yaml').exists())
                crud = work / 'ai-engineering-crud'
                self.assertFalse((crud / 'course/.work').exists())
                note = crud / 'course/.work' / unit / 'decision.md'
                note.parent.mkdir(parents=True)
                note.write_text('my answer')
                (crud / 'README.md').write_text('my edits')
                self.assertEqual(install(work, '--module', unit), output)
                self.assertEqual(note.read_text(), 'my answer')
                self.assertEqual((crud / 'README.md').read_text(), 'my edits')

    def test_legacy_and_no_downgrade(self):
        with self.assertRaises(SystemExit):
            install(self.work, 'harness')
        install(self.work)
        with self.assertRaises(SystemExit):
            install(self.work, 'evals')
        install(self.work, 'harness')
        self.assertEqual(self.shared.read_bytes(), (KIT / 'harness.yaml').read_bytes())
        install(self.work, 'evals')
        install(self.work, 'harness')
        install(self.work, '--module', 'm11')
        install(self.work, '--module', 'm03')
        self.assertEqual(self.shared.read_bytes(), (KIT / 'compose.yaml').read_bytes())

    def test_previous_kit(self):
        install(self.work)
        self.shared.write_text('name: ai-engineering-course\ninclude:\n'
                               '  - ai-engineering-crud/compose.yaml\n'
                               '  - ai-engineering-harness/compose.yaml\n')
        install(self.work, '--module', 'm11')
        self.assertEqual(self.shared.read_bytes(), (KIT / 'harness.yaml').read_bytes())

    def test_invalid_module_and_symlink(self):
        for arg in ('m00', 'm19', 'u09', '../m17', '', 'M01'):
            with self.assertRaises(SystemExit):
                install(self.work, '--module', arg)
        self.assertEqual(list(self.work.iterdir()), [])
        self.crud.symlink_to(self.work)
        with self.assertRaises(SystemExit):
            install(self.work, '--module', 'm17')

    def test_user_files_preserved(self):
        install(self.work, '--module', 'm11')
        for path in (self.shared, self.work / 'Makefile'):
            pristine = path.read_bytes()
            path.write_text('my changes')
            with self.assertRaises(SystemExit):
                install(self.work, '--module', 'm17')
            self.assertEqual(path.read_text(), 'my changes')
            self.assertFalse((self.work / 'ai-engineering-evals').exists())
            path.write_bytes(pristine)

    def test_missing_revision_leaves_original_project_intact(self):
        import subprocess
        install(self.work)
        answer = self.crud / 'answer.md'
        answer.write_text('my edits')

        def unavailable(cmd, **kwargs):
            if cmd[1] == 'switch':
                raise subprocess.CalledProcessError(128, cmd)
            return offline_git(cmd, **kwargs)

        with self.assertRaisesRegex(SystemExit, 'новую пустую папку'):
            install(self.work, '--module', 'm11', git=unavailable)
        self.assertEqual(answer.read_text(), 'my edits')
        self.assertFalse((self.work / 'ai-engineering-harness').exists())
        self.assertFalse(self.shared.exists())

    def test_bad_pins_manifest_and_wrong_checkout(self):
        install(self.work)
        for name in ('versions.json', 'modules.json'):
            path = self.crud / 'start/kit' / name
            original = path.read_bytes()
            path.write_text('{}')
            with self.assertRaises(SystemExit):
                install(self.work, '--module', 'm17')
            self.assertFalse(self.shared.exists())
            path.write_bytes(original)
        install(self.work, '--module', 'm11')
        head = self.work / 'ai-engineering-harness/.git/head'
        head.write_text('d' * 40)
        with self.assertRaises(SystemExit):
            install(self.work, '--module', 'm17')
        self.assertEqual(head.read_text(), 'd' * 40)
        self.assertEqual(self.shared.read_bytes(), (KIT / 'harness.yaml').read_bytes())


if __name__ == '__main__':
    unittest.main()
