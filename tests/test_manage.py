import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('settings', Path(__file__).parents[1] / 'manage.py')
settings = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(settings)


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name).resolve()
        self.output = patch('builtins.print')
        self.output.start()
        self.addCleanup(self.output.stop)
        self.home = self.base / 'different-account'
        self.home.mkdir()
        self.root = self.base / 'settings'
        self.root.mkdir()
        shutil.copytree(settings.ROOT / 'skills', self.root / 'skills')
        shutil.copytree(settings.ROOT / 'instructions', self.root / 'instructions')
        shutil.copy2(settings.ROOT / '.gitignore', self.root / '.gitignore')
        shutil.copytree(settings.ROOT / 'bin', self.root / 'bin')

    def tearDown(self):
        self.temp.cleanup()

    def test_install_preserves_local_instructions_and_is_idempotent(self):
        path = self.home / '.claude/CLAUDE.md'
        path.parent.mkdir()
        original = b'# local company rules\r\nkeep these\r\n'
        path.write_bytes(original)
        backup = settings.install(self.home, self.root)
        self.assertTrue(path.read_bytes().startswith(original))
        self.assertIn(str(self.home).encode(), path.read_bytes())
        self.assertTrue((self.home / '.agents/skills/agent-team-guide').is_symlink())
        self.assertFalse((self.home / '.agents/notes').exists())
        self.assertEqual((self.home / '.local/bin/ai').resolve(), self.root / 'bin/ai')
        for relative in ['.codex/AGENTS.md', '.claude/CLAUDE.md', '.gemini/GEMINI.md']:
            text = (self.home / relative).read_text()
            self.assertIn(str(self.home / '.agents/instructions/agent-orchestration-guide.md'), text)
            self.assertIn(settings.PROJECT_RECORDS_RULE.rstrip(), text)
            self.assertNotIn('.agents/notes/', text)
        self.assertIsNone(settings.install(self.home, self.root))
        manifest = json.loads((backup / 'manifest.json').read_text())
        old = next(e for e in manifest if e['path'] == str(path))
        self.assertEqual(Path(old['original']).read_bytes(), original)

    def test_active_codex_override_is_connected(self):
        path = self.home / '.codex/AGENTS.override.md'
        path.parent.mkdir()
        path.write_text('custom override\n')
        settings.install(self.home, self.root)
        self.assertIn(settings.BEGIN, path.read_text())

    def test_shell_settings_are_preserved_and_path_block_is_idempotent(self):
        shell = self.home / '.zshrc'
        original = b'export LOCAL_SETTING=keep\r\n'
        shell.write_bytes(original)
        backup = settings.install(self.home, self.root)
        self.assertTrue(shell.read_bytes().startswith(original))
        self.assertIn(settings.SHELL_FRAGMENT, shell.read_text())
        self.assertIsNone(settings.install(self.home, self.root))
        self.assertEqual(shell.read_text().count(settings.SHELL_BEGIN), 1)
        entries = json.loads((backup / 'manifest.json').read_text())
        saved = next(e['original'] for e in entries if e['path'] == str(shell))
        self.assertEqual(Path(saved).read_bytes(), original)

    def test_shell_path_prefers_managed_python_and_stays_stable_when_reloaded(self):
        local_bin = self.home / '.local/bin'
        system_bin = self.base / 'system-bin'
        for directory in (local_bin, system_bin):
            directory.mkdir(parents=True)
            command = directory / 'python3'
            command.write_text('#!/bin/sh\nexit 0\n')
            command.chmod(0o755)
        paths = (
            str(system_bin),
            str(system_bin) + ':' + str(local_bin),
            str(local_bin) + ':' + str(system_bin),
        )
        script = (settings.SHELL_FRAGMENT + 'print -r -- "$PATH"\n'
                  + settings.SHELL_FRAGMENT + 'print -r -- "$PATH"\n'
                  + 'command -v python3\n')
        for original in paths:
            with self.subTest(path=original):
                result = subprocess.run(
                    ['/bin/zsh', '-f', '-c', script],
                    env={'HOME': str(self.home), 'PATH': original},
                    text=True, capture_output=True, check=True,
                )
                first, reloaded, selected = result.stdout.splitlines()
                self.assertEqual(first, reloaded)
                self.assertEqual(first.split(':')[0], str(local_bin))
                self.assertEqual(selected, str(local_bin / 'python3'))

    def test_shell_path_keeps_active_virtualenv_first_when_reloaded(self):
        local_bin = self.home / '.local/bin'
        venv = self.base / 'project/.venv'
        venv_bin = venv / 'bin'
        for directory in (local_bin, venv_bin):
            directory.mkdir(parents=True)
            command = directory / 'python3'
            command.write_text('#!/bin/sh\nexit 0\n')
            command.chmod(0o755)
        paths = (
            str(venv_bin) + ':/usr/bin',
            str(venv_bin) + ':/usr/bin:' + str(local_bin),
            str(venv_bin) + ':' + str(local_bin) + ':/usr/bin',
            '/usr/sbin:' + str(venv_bin) + ':/usr/bin:' + str(local_bin),
        )
        script = (settings.SHELL_FRAGMENT + 'print -r -- "$PATH"\n'
                  + settings.SHELL_FRAGMENT + 'print -r -- "$PATH"\n'
                  + 'command -v python3\n')
        for original in paths:
            with self.subTest(path=original):
                result = subprocess.run(
                    ['/bin/zsh', '-f', '-c', script],
                    env={'HOME': str(self.home), 'VIRTUAL_ENV': str(venv), 'PATH': original},
                    text=True, capture_output=True, check=True,
                )
                first, reloaded, selected = result.stdout.splitlines()
                self.assertEqual(first, reloaded)
                self.assertLess(first.split(':').index(str(venv_bin)),
                                first.split(':').index(str(local_bin)))
                self.assertIn(str(local_bin), first.split(':'))
                self.assertEqual(selected, str(venv_bin / 'python3'))

    def test_existing_ai_command_is_preserved_without_partial_install(self):
        command = self.home / '.local/bin/ai'
        command.parent.mkdir(parents=True)
        command.write_text('my existing command')
        with self.assertRaises(settings.SettingsError):
            settings.install(self.home, self.root)
        self.assertEqual(command.read_text(), 'my existing command')
        self.assertFalse((self.home / '.agents').exists())

    def test_shell_symlink_is_refused_without_modifying_target(self):
        target = self.base / 'external-zshrc'
        target.write_text('local settings')
        (self.home / '.zshrc').symlink_to(target)
        with self.assertRaises(settings.SettingsError):
            settings.install(self.home, self.root)
        self.assertEqual(target.read_text(), 'local settings')
        self.assertFalse((self.home / '.agents').exists())

    def test_dry_run_does_not_change_home(self):
        settings.install(self.home, self.root, dry_run=True)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_external_instruction_symlink_refused_before_changes(self):
        other = self.base / 'external'
        other.write_text('do not modify')
        config = self.home / '.codex/AGENTS.md'
        config.parent.mkdir()
        config.symlink_to(other)
        with self.assertRaises(settings.SettingsError):
            settings.install(self.home, self.root)
        self.assertEqual(other.read_text(), 'do not modify')
        self.assertFalse((self.home / '.agents').exists())

    def test_duplicate_markers_refused_before_changes(self):
        path = self.home / '.claude/CLAUDE.md'
        path.parent.mkdir()
        path.write_text(settings.BEGIN)
        with self.assertRaises(settings.SettingsError):
            settings.install(self.home, self.root)
        self.assertFalse((self.home / '.agents').exists())

    def test_failed_write_rolls_back_originals_and_new_links(self):
        path = self.home / '.claude/CLAUDE.md'
        path.parent.mkdir()
        path.write_text('original')
        original_skill = self.home / '.agents/skills/agent-team-guide'
        real_write = settings.atomic_write

        def write(target, data, mode=0o600):
            if target == path:
                raise OSError('simulated failure')
            return real_write(target, data, mode)

        with patch.object(settings, 'atomic_write', side_effect=write):
            with self.assertRaises(OSError):
                settings.install(self.home, self.root)
        self.assertEqual(path.read_text(), 'original')
        self.assertFalse((self.home / '.codex/AGENTS.md').exists())
        self.assertFalse(original_skill.is_symlink())
        self.assertFalse(original_skill.exists())

    def test_install_does_not_collect_project_notes_or_read_old_registry(self):
        project = self.base / 'project'
        note = project / '.agent/SESSION_NOTES.md'
        note.parent.mkdir(parents=True)
        note.write_text('project-local handoff')
        registry = settings.state_dir(self.home) / 'projects.json'
        registry.parent.mkdir(parents=True)
        registry.write_text('{old registry is deliberately unreadable JSON')
        settings.install(self.home, self.root)
        self.assertEqual(note.read_text(), 'project-local handoff')
        self.assertFalse(note.is_symlink())
        self.assertEqual(registry.read_text(), '{old registry is deliberately unreadable JSON')
        self.assertFalse((self.root / 'notes').exists())
        self.assertFalse((self.root / 'projects').exists())
        self.assertFalse((self.home / '.agents/notes').exists())

    def test_apply_preserves_unmanaged_notes_directory_and_link(self):
        for linked in (False, True):
            with self.subTest(linked=linked):
                home = self.home / ('linked' if linked else 'regular')
                home.mkdir()
                notes = home / '.agents/notes'
                notes.parent.mkdir()
                if linked:
                    source = self.base / 'unmanaged-notes'
                    source.mkdir()
                    notes.symlink_to(source, target_is_directory=True)
                else:
                    notes.mkdir()
                note = notes / 'SESSION_NOTES.md'
                note.write_text('unmanaged local note')
                settings.install(home, self.root)
                self.assertEqual(note.read_text(), 'unmanaged local note')
                self.assertEqual(notes.is_symlink(), linked)

    def test_local_records_are_ignored_by_git(self):
        settings.git(self.root, 'init', '-b', 'main')
        for relative in ('notes/SESSION_NOTES.md', '.agent/DISCUSSION.md',
                         'SESSION_NOTES.md', 'projects/local.json', 'contexts/local.json'):
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('local-only content')
            self.assertEqual(settings.git(self.root, 'check-ignore', '--', relative), relative)
        settings.git(self.root, 'add', '.')
        tracked = settings.git(self.root, 'ls-files')
        self.assertNotIn('SESSION_NOTES.md', tracked)
        self.assertNotIn('DISCUSSION.md', tracked)
        self.assertNotIn('local.json', tracked)

    def test_status_reports_missing_instruction_bridge(self):
        settings.git(self.root, 'init', '-b', 'main')
        settings.install(self.home, self.root)
        self.assertTrue(settings.status(self.home, self.root))
        (self.home / '.gemini/GEMINI.md').write_text('local rule without shared policy bridge')
        self.assertFalse(settings.status(self.home, self.root))

    def test_doctor_reads_defaults_without_exposing_other_settings_or_writing(self):
        codex = self.home / '.codex/config.toml'
        codex.parent.mkdir()
        codex.write_text('model = "gpt-6.1-sol"\nservice_tier = "default" # saved\n'
                         '[mcp_servers.private]\nmodel = "private-server-value"\n'
                         'token = "do-not-print-codex-token"\n')
        claude = self.home / '.claude/settings.json'
        claude.parent.mkdir()
        claude.write_text(json.dumps({'effortLevel': 'high',
                                      'env': {'API_KEY': 'do-not-print-claude-key'}}))
        project = self.base / 'project'
        (project / '.claude').mkdir(parents=True)
        (project / '.claude/settings.local.json').write_text(
            json.dumps({'model': 'sonnet', 'effortLevel': 'high'}))
        before = {p: p.read_bytes() for p in self.base.rglob('*') if p.is_file()}
        with patch('builtins.print') as output, patch.object(settings.shutil, 'which', return_value=None), \
                patch.object(settings.subprocess, 'run') as run:
            self.assertTrue(settings.doctor(self.home, project=project))
        text = '\n'.join(str(call.args[0]) for call in output.call_args_list)
        self.assertIn('gpt-6.1-sol', text)
        self.assertIn('sonnet', text)
        self.assertIn('NOT VERIFIED', text)
        self.assertNotIn('private-server-value', text)
        self.assertNotIn('do-not-print', text)
        run.assert_not_called()
        self.assertEqual(before, {p: p.read_bytes() for p in self.base.rglob('*') if p.is_file()})

    def test_doctor_rejects_malformed_settings_without_printing_contents(self):
        path = self.home / '.claude/settings.json'
        path.parent.mkdir()
        path.write_text('{"token": "do-not-print", invalid}')
        with patch('builtins.print') as output:
            self.assertFalse(settings.doctor(self.home))
        text = '\n'.join(str(call.args[0]) for call in output.call_args_list)
        self.assertIn('INVALID', text)
        self.assertNotIn('do-not-print', text)

    def test_unsupported_python_stops_before_creating_settings(self):
        with patch.object(settings.sys, 'version_info', (3, 8, 2)), \
                patch.object(settings.sys, 'argv', ['manage.py', 'apply']), \
                patch.object(settings.Path, 'home', return_value=self.home):
            self.assertEqual(settings.main(), 2)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_doctor_rejects_non_string_model_defaults_without_printing_nested_values(self):
        path = self.home / '.claude/settings.json'
        path.parent.mkdir()
        path.write_text(json.dumps({'model': {'token': 'do-not-print'}}))
        with patch('builtins.print') as output:
            self.assertFalse(settings.doctor(self.home))
        text = '\n'.join(str(call.args[0]) for call in output.call_args_list)
        self.assertIn('<invalid>', text)
        self.assertNotIn('do-not-print', text)


    def test_uninstall_preserves_personal_blocks_and_later_edits(self):
        config = self.home / '.codex/AGENTS.md'
        config.parent.mkdir()
        original = '<!-- BEGIN agent-settings -->\nprivate policy\n<!-- END agent-settings -->\n'
        config.write_text(original)
        settings.install(self.home, self.root)
        with config.open('a') as stream:
            stream.write('later user edit\n')
        settings.uninstall(self.home, self.root, dry_run=True)
        self.assertTrue((self.home / '.local/bin/ai').is_symlink())
        settings.uninstall(self.home, self.root)
        self.assertIn(original, config.read_text())
        self.assertIn('later user edit', config.read_text())
        self.assertNotIn(settings.BEGIN, config.read_text())
        self.assertFalse((self.home / '.local/bin/ai').is_symlink())
        self.assertIsNone(settings.uninstall(self.home, self.root))

    def test_skip_ai_keeps_existing_command(self):
        command = self.home / '.local/bin/ai'
        command.parent.mkdir(parents=True)
        command.write_text('existing ai')
        settings.install(self.home, self.root, skip_ai=True)
        settings.git(self.root, 'init', '-b', 'main')
        self.assertTrue(settings.status(self.home, self.root, skip_ai=True))
        settings.uninstall(self.home, self.root)
        self.assertEqual(command.read_text(), 'existing ai')

    def test_uninstall_failure_rolls_back_links_and_instructions(self):
        settings.install(self.home, self.root)
        config = self.home / '.claude/CLAUDE.md'
        before = config.read_bytes()
        real_write = settings.atomic_write
        def fail(path, content, mode=0o600):
            if path == config:
                raise OSError('simulated uninstall failure')
            return real_write(path, content, mode)
        with patch.object(settings, 'atomic_write', side_effect=fail):
            with self.assertRaises(OSError):
                settings.uninstall(self.home, self.root)
        self.assertEqual(config.read_bytes(), before)
        self.assertEqual((self.home / '.local/bin/ai').resolve(), self.root / 'bin/ai')

    def test_unmanaged_policy_is_not_replaced(self):
        policy = self.home / '.agents/instructions/agent-orchestration-guide.md'
        policy.parent.mkdir(parents=True)
        policy.write_text('local policy')
        with self.assertRaises(settings.SettingsError):
            settings.install(self.home, self.root)
        self.assertEqual(policy.read_text(), 'local policy')
        self.assertFalse((self.home / '.local/bin/ai').exists())

    def test_other_checkout_cannot_remove_installed_blocks(self):
        settings.install(self.home, self.root)
        other = self.base / 'other-checkout'
        other.mkdir()
        config = self.home / '.codex/AGENTS.md'
        before = config.read_bytes()
        with self.assertRaises(settings.SettingsError):
            settings.uninstall(self.home, other)
        self.assertEqual(config.read_bytes(), before)
        self.assertEqual((self.home / '.local/bin/ai').resolve(), self.root / 'bin/ai')

    def test_symlink_lock_is_refused(self):
        target = self.base / 'external-lock'
        target.write_text('untouched')
        state = settings.state_dir(self.home)
        state.mkdir(parents=True)
        (state / 'lock').symlink_to(target)
        with self.assertRaises(settings.SettingsError):
            with settings.locked(self.home):
                self.fail('must reject symlink lock')
        self.assertEqual(target.read_text(), 'untouched')

if __name__ == '__main__':
    unittest.main()
