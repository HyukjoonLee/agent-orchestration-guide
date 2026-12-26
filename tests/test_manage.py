import importlib.util
import json
import os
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

    def install(self, **kwargs):
        return settings.install(self.home, self.root, agents=list(settings.AGENTS), coordinator='codex', **kwargs)

    def tearDown(self):
        self.temp.cleanup()

    def fake_which(self, missing=None, ai=None):
        """Resolve agent CLIs to fake paths and ai to the link this test installed."""
        installed_ai = str(self.home / '.local/bin/ai') if ai is None else str(ai)
        def which(name):
            if name == missing:
                return None
            if name == 'ai':
                return installed_ai
            return '/fake/cli/' + name
        return which

    def test_install_preserves_local_instructions_and_is_idempotent(self):
        path = self.home / '.claude/CLAUDE.md'
        path.parent.mkdir()
        original = b'# local company rules\r\nkeep these\r\n'
        path.write_bytes(original)
        backup = self.install()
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
        self.assertIsNone(self.install())
        manifest = json.loads((backup / 'manifest.json').read_text())
        old = next(e for e in manifest if e['path'] == str(path))
        self.assertEqual(Path(old['original']).read_bytes(), original)

    def test_active_codex_override_is_connected(self):
        path = self.home / '.codex/AGENTS.override.md'
        path.parent.mkdir()
        path.write_text('custom override\n')
        self.install()
        self.assertIn(settings.BEGIN, path.read_text())

    def test_shell_settings_are_preserved_and_path_block_is_idempotent(self):
        shell = self.home / '.zshrc'
        original = b'export LOCAL_SETTING=keep\r\n'
        shell.write_bytes(original)
        backup = self.install()
        self.assertTrue(shell.read_bytes().startswith(original))
        self.assertIn(settings.SHELL_FRAGMENT, shell.read_text())
        self.assertIsNone(self.install())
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
            self.install()
        self.assertEqual(command.read_text(), 'my existing command')
        self.assertFalse((self.home / '.agents').exists())

    def test_shell_symlink_is_refused_without_modifying_target(self):
        target = self.base / 'external-zshrc'
        target.write_text('local settings')
        (self.home / '.zshrc').symlink_to(target)
        with self.assertRaises(settings.SettingsError):
            self.install()
        self.assertEqual(target.read_text(), 'local settings')
        self.assertFalse((self.home / '.agents').exists())

    def test_dry_run_does_not_change_home(self):
        self.install( dry_run=True)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_dry_run_shows_generated_blocks_without_existing_text(self):
        shell = self.home / '.zshrc'
        shell.write_text('export PRIVATE_EXAMPLE=not_for_display\n')
        config = self.home / '.claude/CLAUDE.md'
        config.parent.mkdir()
        config.write_text('private instruction\n')
        before = self.snapshot(self.home)
        with patch('builtins.print') as output:
            self.install(dry_run=True)
        text = '\n'.join(call.args[0] for call in output.call_args_list)
        self.assertIn(settings.SHELL_FRAGMENT, text)
        self.assertIn(settings.PROJECT_RECORDS_RULE, text)
        self.assertNotIn('private instruction', text)
        self.assertNotIn('not_for_display', text)
        self.assertEqual(before, self.snapshot(self.home))

    def test_similar_markers_survive_apply_status_and_uninstall(self):
        shell = self.home / '.zshrc'
        original = (b'# BEGIN agent-orchestration-guide-local\r\nexport LOCAL=1\r\n'
                    b'# END agent-orchestration-guide-local\r\n')
        shell.write_bytes(original)
        config = self.home / '.codex/AGENTS.md'
        config.parent.mkdir()
        notes = f'Example: {settings.BEGIN}\n{settings.END} in prose\n'
        config.write_text(notes)
        settings.git(self.root, 'init', '-b', 'main')
        self.assertIsNone(settings.uninstall(self.home, self.root))
        self.install()
        self.assertTrue(shell.read_bytes().startswith(original))
        self.assertTrue(settings.status(self.home, self.root))
        self.assertIsNone(self.install())
        settings.uninstall(self.home, self.root)
        self.assertEqual(shell.read_bytes(), original)
        self.assertEqual(config.read_text(), notes)

    def test_crlf_markers_and_missing_last_newline(self):
        for ending in ('\r\n', '\n', ''):
            block = settings.BEGIN + '\r\nold\r\n' + settings.END + ending
            original = 'mine\r\n' + block
            changed = settings.merge_block(original, 'new')
            self.assertIn('new', changed)
            self.assertEqual(settings.remove_block(changed, settings.BEGIN, settings.END), 'mine\r\n')

    def test_ambiguous_shell_markers_refuse_both_operations(self):
        self.install()
        start, end = settings.SHELL_BEGIN, settings.SHELL_END
        shell = self.home / '.zshrc'
        for markers in ([end, start], [start, start, end], [start, end + '-local'], [end]):
            shell.write_text('\n'.join(markers))
            before = self.snapshot(self.home)
            with self.assertRaises(settings.SettingsError):
                self.install()
            with self.assertRaises(settings.SettingsError):
                settings.uninstall(self.home, self.root)
            self.assertEqual(before, self.snapshot(self.home))

    def test_external_instruction_symlink_refused_before_changes(self):
        other = self.base / 'external'
        other.write_text('do not modify')
        config = self.home / '.codex/AGENTS.md'
        config.parent.mkdir()
        config.symlink_to(other)
        with self.assertRaises(settings.SettingsError):
            self.install()
        self.assertEqual(other.read_text(), 'do not modify')
        self.assertFalse((self.home / '.agents').exists())

    def test_duplicate_markers_refused_before_changes(self):
        path = self.home / '.claude/CLAUDE.md'
        path.parent.mkdir()
        path.write_text(settings.BEGIN)
        with self.assertRaises(settings.SettingsError):
            self.install()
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
                self.install()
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
        self.install()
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
                settings.install(home, self.root, agents=list(settings.AGENTS), coordinator='codex')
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
        self.install()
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
        self.install()
        before = {p: p.read_bytes() for p in self.base.rglob('*') if p.is_file()}
        with patch('builtins.print') as output, \
                patch.object(settings.shutil, 'which', side_effect=self.fake_which()), \
                patch.object(settings.subprocess, 'run') as run:
            self.assertTrue(settings.doctor(self.home, project=project, root=self.root))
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
        self.install()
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
        self.install()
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
        self.install()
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
        self.install(skip_ai=True)
        self.assertFalse((self.home / '.zshrc').exists())
        settings.git(self.root, 'init', '-b', 'main')
        self.assertTrue(settings.status(self.home, self.root, skip_ai=True))
        settings.uninstall(self.home, self.root)
        self.assertEqual(command.read_text(), 'existing ai')

    def test_skip_ai_never_visits_linked_personal_paths_on_uninstall(self):
        other = self.base / 'personal'
        other.mkdir()
        (other / 'shell').write_text('private settings')
        (self.home / '.zshrc').symlink_to(other / 'shell')
        (self.home / '.local').symlink_to(other, target_is_directory=True)
        self.install(skip_ai=True)
        settings.install(self.home, self.root)
        before = self.snapshot(self.home)
        settings.uninstall(self.home, self.root, dry_run=True)
        self.assertEqual(before, self.snapshot(self.home))
        settings.uninstall(self.home, self.root)
        self.assertIsNone(settings.uninstall(self.home, self.root))
        self.assertEqual((self.home / '.zshrc').read_text(), 'private settings')
        self.assertTrue((self.home / '.zshrc').is_symlink())
        self.assertEqual(list(other.iterdir()), [other / 'shell'])

    def test_skip_ai_preserves_user_links_even_if_targets_match(self):
        link = self.home / '.local/bin/ai'
        link.parent.mkdir(parents=True)
        link.symlink_to(self.root / 'bin/ai')
        self.install(skip_ai=True)
        settings.uninstall(self.home, self.root)
        self.assertTrue(link.is_symlink())

    def test_enabling_then_skipping_ai_keeps_cleanup_responsibility(self):
        self.install(skip_ai=True)
        self.install(skip_ai=False)
        self.install(skip_ai=True)
        link = self.home / '.local/bin/ai'
        self.assertTrue(link.is_symlink())
        settings.uninstall(self.home, self.root)
        self.assertFalse(link.is_symlink())
        self.assertNotIn(settings.SHELL_BEGIN, (self.home / '.zshrc').read_text())

    def test_legacy_skip_ai_with_only_path_block_is_cleaned_up(self):
        self.install()
        (self.home / '.local/bin/ai').unlink()
        settings.install(self.home, self.root, skip_ai=True)
        settings.uninstall(self.home, self.root)
        self.assertNotIn(settings.SHELL_BEGIN, (self.home / '.zshrc').read_text())

    def test_uninstall_failure_rolls_back_links_and_instructions(self):
        self.install()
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
            self.install()
        self.assertEqual(policy.read_text(), 'local policy')
        self.assertFalse((self.home / '.local/bin/ai').exists())

    def test_other_checkout_cannot_remove_installed_blocks(self):
        self.install()
        other = self.base / 'other-checkout'
        other.mkdir()
        config = self.home / '.codex/AGENTS.md'
        before = config.read_bytes()
        with self.assertRaises(settings.SettingsError):
            settings.uninstall(self.home, other)
        self.assertEqual(config.read_bytes(), before)
        self.assertEqual((self.home / '.local/bin/ai').resolve(), self.root / 'bin/ai')

    def test_initial_install_requires_explicit_selection(self):
        with self.assertRaises(settings.SettingsError):
            settings.install(self.home, self.root)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_each_single_provider_installs_only_its_bridges(self):
        for agent in settings.AGENTS:
            with self.subTest(agent=agent):
                home = self.home / agent
                home.mkdir()
                settings.install(home, self.root, agents=[agent])
                profile = settings.load_profile(home)
                self.assertEqual(profile['agents'], [agent])
                for candidates in profile['roles'].values():
                    self.assertEqual({target['agent'] for target in candidates}, {agent})
                for other, bridge in settings.BRIDGES.items():
                    self.assertEqual((home / bridge).exists(), other == agent)
                self.assertEqual((home / '.claude/skills/agent-team-guide').exists(), agent == 'claude')
                self.assertIsNone(settings.install(home, self.root))

    def test_selection_change_removes_old_blocks_preserving_user_text(self):
        self.install()
        path = self.home / '.codex/AGENTS.md'
        with path.open('a') as stream:
            stream.write('keep my later instruction\n')
        settings.install(self.home, self.root, agents=['claude'])
        self.assertNotIn(settings.BEGIN, path.read_text())
        self.assertIn('keep my later instruction', path.read_text())
        self.assertNotIn(settings.BEGIN, (self.home / '.gemini/GEMINI.md').read_text())
        settings.install(self.home, self.root, agents=['codex'])
        self.assertFalse((self.home / '.claude/skills/agent-team-guide').exists())
        self.assertEqual(settings.load_profile(self.home)['agents'], ['codex'])

    def test_failed_selection_change_rolls_back_profile_and_bridges(self):
        self.install()
        before = settings.profile_path(self.home).read_bytes()
        path = self.home / '.codex/AGENTS.md'
        old = path.read_bytes()
        real_write = settings.atomic_write
        def fail(target, content, mode=0o600):
            if target == path:
                raise OSError('simulated migration failure')
            return real_write(target, content, mode)
        with patch.object(settings, 'atomic_write', side_effect=fail):
            with self.assertRaises(OSError):
                settings.install(self.home, self.root, agents=['claude'])
        self.assertEqual(before, settings.profile_path(self.home).read_bytes())
        self.assertEqual(old, path.read_bytes())

    def test_skip_ai_and_fallback_choice_persist_on_reapply(self):
        settings.install(self.home, self.root, agents=['claude'], skip_ai=True, allow_fallback=True)
        self.assertIsNone(settings.install(self.home, self.root))
        profile = settings.load_profile(self.home)
        self.assertTrue(profile['skip_ai'])
        self.assertEqual([target['model'] for target in profile['roles']['coordinator']],
                         ['opus', 'sonnet'])
        self.assertFalse((self.home / '.local/bin/ai').exists())

    def test_disabled_invalid_settings_do_not_break_doctor(self):
        settings.install(self.home, self.root, agents=['claude'])
        path = self.home / '.codex/config.toml'
        path.parent.mkdir()
        path.write_text('model = invalid')
        with patch.object(settings.shutil, 'which', side_effect=self.fake_which()):
            self.assertTrue(settings.doctor(self.home, root=self.root))
        with patch.object(settings.shutil, 'which', side_effect=self.fake_which(missing='claude')):
            self.assertFalse(settings.doctor(self.home, root=self.root))

    def test_route_fallback_is_opt_in_and_account_limit_blocks_all_models(self):
        settings.install(self.home, self.root, agents=['claude'])
        self.assertFalse(settings.route(self.home, 'coordinator', ['claude:opus']))
        settings.install(self.home, self.root, agents=['claude'], allow_fallback=True)
        with patch('builtins.print') as output:
            self.assertTrue(settings.route(self.home, 'coordinator', ['claude:opus']))
        result = json.loads(output.call_args.args[0])
        self.assertEqual(result['target']['model'], 'sonnet')
        self.assertTrue(result['handoff_required'])
        self.assertTrue(result['important_decisions_require_review'])
        self.assertFalse(result['launched'])
        self.assertFalse(settings.route(self.home, 'coordinator', blocked_agents=['claude']))
        self.assertFalse(settings.route(self.home, 'coordinator',
                                       ['claude:opus', 'claude:sonnet']))

    def test_route_never_enables_another_provider_or_unapproved_model(self):
        settings.install(self.home, self.root, agents=['claude'], allow_fallback=True)
        with self.assertRaises(settings.SettingsError):
            settings.route(self.home, 'coordinator', blocked_agents=['codex'])
        profile = settings.load_profile(self.home)
        profile['roles']['review'].append({'agent': 'codex', 'model': 'sol', 'effort': 'high'})
        settings.profile_path(self.home).write_text(json.dumps(profile))
        with self.assertRaises(settings.SettingsError):
            settings.route(self.home, 'review')

    def test_mixed_profile_requires_coordinator_and_stays_within_selection(self):
        with self.assertRaises(settings.SettingsError):
            settings.make_profile(['codex', 'claude'])
        with self.assertRaises(settings.SettingsError):
            settings.make_profile(['claude'], coordinator='codex')
        profile = settings.make_profile(['codex', 'claude'], coordinator='claude')
        self.assertEqual(profile['roles']['coordinator'][0]['model'], 'opus')
        self.assertEqual(profile['roles']['review'][0]['agent'], 'codex')
        self.assertNotIn('antigravity', json.dumps(profile))

    def test_mixed_profile_registers_one_primary_per_enabled_tool(self):
        profile = settings.make_profile(list(settings.AGENTS), coordinator='codex')
        roles = profile['roles']
        self.assertEqual([item['model'] for item in roles['implementation']], ['sol', 'sonnet', 'helium'])
        self.assertEqual([item['model'] for item in roles['design']], ['astra', 'opus', 'neon'])
        self.assertEqual(len(roles['coordinator']), 1)

    def test_fable_opt_in_has_ordered_fallback_and_uninstall_removes_profile(self):
        settings.install(self.home, self.root, agents=['claude'], coordinator_model='fable', allow_fallback=True)
        profile = settings.load_profile(self.home)
        self.assertEqual([target['model'] for target in profile['roles']['coordinator']],
                         ['fable', 'opus', 'sonnet'])
        settings.uninstall(self.home, self.root)
        self.assertFalse(settings.profile_path(self.home).exists())

    def test_neon_coordinator_falls_back_to_hydrogen_and_argon_is_retired(self):
        profile = settings.make_profile(['antigravity'], coordinator_model='neon', allow_fallback=True)
        self.assertEqual([target['model'] for target in profile['roles']['coordinator']],
                         ['neon', 'hydrogen'])
        self.assertTrue(all(target['effort'] == 'high' for target in profile['roles']['coordinator']))
        self.assertEqual(profile['roles']['design'][0]['model'], 'neon')
        with self.assertRaises(settings.SettingsError):
            settings.make_profile(['antigravity'], coordinator_model='argon')
        retired = settings.make_profile(['antigravity'])
        retired['roles']['coordinator'] = [{'agent': 'antigravity', 'model': 'argon', 'effort': 'high'}]
        with self.assertRaises(settings.SettingsError):
            settings.validate_profile(retired)

    def test_versioned_claude_names_are_read_as_families(self):
        settings.install(self.home, self.root, agents=['claude'], allow_fallback=True)
        path = settings.profile_path(self.home)
        saved = json.loads(path.read_text())
        for candidates in saved['roles'].values():
            for target in candidates:
                target['model'] = {'opus': 'opus-5.5', 'sonnet': 'sonnet-5.5'}[target['model']]
        path.write_text(json.dumps(saved))
        loaded = settings.load_profile(self.home)
        self.assertEqual(loaded['roles']['coordinator'][0]['model'], 'opus')
        self.assertEqual(loaded['roles']['implementation'][0]['model'], 'sonnet')
        self.assertEqual(self.routed_model('coordinator', ['claude:opus-5.5']), 'sonnet')
        settings.install(self.home, self.root)
        self.assertNotIn('opus-5.5', path.read_text())
        profile = settings.make_profile(['claude'], coordinator_model='fable-5.2', allow_fallback=True)
        self.assertEqual([target['model'] for target in profile['roles']['coordinator']],
                         ['fable', 'opus', 'sonnet'])

    def routed_model(self, role, blocked_models):
        with patch('builtins.print') as output:
            self.assertTrue(settings.route(self.home, role, blocked_models=blocked_models))
        return json.loads(output.call_args.args[0])['target']['model']

    def test_malformed_candidate_types_raise_settings_error(self):
        settings.install(self.home, self.root, agents=['claude'])
        path = settings.profile_path(self.home)
        original = json.loads(path.read_text())
        for field, value in (('model', ['opus']), ('agent', {'name': 'claude'}), ('effort', 1)):
            with self.subTest(field=field):
                broken = json.loads(json.dumps(original))
                broken['roles']['coordinator'][0][field] = value
                path.write_text(json.dumps(broken))
                with self.assertRaises(settings.SettingsError):
                    settings.load_profile(self.home)
                with self.assertRaises(settings.SettingsError):
                    settings.install(self.home, self.root)

    def test_unsupported_profile_version_is_preserved(self):
        settings.install(self.home, self.root, agents=['claude'])
        path = settings.profile_path(self.home)
        saved = json.loads(path.read_text())
        saved['version'] = 3
        path.write_text(json.dumps(saved))
        before = path.read_bytes()
        with self.assertRaises(settings.SettingsError) as refused:
            settings.install(self.home, self.root, agents=['claude'])
        self.assertIn('Profile version 3 is not supported', str(refused.exception))
        del saved['version']
        path.write_text(json.dumps(saved))
        with self.assertRaises(settings.SettingsError) as malformed:
            settings.install(self.home, self.root, agents=['claude'])
        self.assertIn('Unsupported local profile format', str(malformed.exception))
        path.write_bytes(before)
        with self.assertRaises(settings.SettingsError):
            settings.uninstall(self.home, self.root)
        self.assertEqual(path.read_bytes(), before)
        self.assertTrue((self.home / '.agents/skills/agent-team-guide').is_symlink())

    def write_retired_argon_profile(self, home):
        settings.install(home, self.root, agents=['antigravity'])
        path = settings.profile_path(home)
        saved = json.loads(path.read_text())
        saved['roles']['coordinator'] = [{'agent': 'antigravity', 'model': 'argon', 'effort': 'high'},
                                         {'agent': 'antigravity', 'model': 'hydrogen', 'effort': 'high'}]
        path.write_text(json.dumps(saved))

    def test_saved_argon_profile_is_refused_but_can_be_rebuilt_or_uninstalled(self):
        self.write_retired_argon_profile(self.home)
        with self.assertRaises(settings.SettingsError) as refused:
            settings.load_profile(self.home)
        self.assertIn('Retired policy model antigravity:argon', str(refused.exception))
        with self.assertRaises(settings.SettingsError):
            settings.install(self.home, self.root)
        settings.install(self.home, self.root, dry_run=True, agents=['antigravity'],
                         coordinator_model='neon', allow_fallback=True)
        with self.assertRaises(settings.SettingsError):
            settings.load_profile(self.home)
        settings.install(self.home, self.root, agents=['antigravity'],
                         coordinator_model='neon', allow_fallback=True)
        rebuilt = settings.load_profile(self.home)
        self.assertEqual([target['model'] for target in rebuilt['roles']['coordinator']],
                         ['neon', 'hydrogen'])
        self.assertEqual(self.routed_model('coordinator', ['antigravity:neon']), 'hydrogen')

        other_home = self.base / 'retired-uninstall'
        other_home.mkdir()
        self.write_retired_argon_profile(other_home)
        settings.uninstall(other_home, self.root)
        self.assertFalse(settings.profile_path(other_home).exists())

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

    def snapshot(self, base):
        files = {}
        for path in sorted(base.rglob('*')):
            if path.is_symlink():
                files[path] = ('link', str(path.readlink()))
            elif path.is_file() and os.access(path, os.R_OK):
                files[path] = ('file', path.read_bytes())
        return files

    def make_unreadable(self, path):
        path.chmod(0o000)
        def restore():
            if path.exists():
                path.chmod(0o600)
        self.addCleanup(restore)

    def test_codex_only_install_and_uninstall_ignore_unselected_claude_paths(self):
        external = self.base / 'external-claude'
        external.mkdir()
        (external / 'CLAUDE.md').write_text(settings.BEGIN + '\nexternal rule\n')
        cases = {
            'unmanaged-skill-directory-and-unreadable-instruction': None,
            'symbolic-link-directory': external,
            'incomplete-marker': None,
        }
        for name, link_target in cases.items():
            with self.subTest(case=name):
                home = self.home / name
                home.mkdir()
                claude = home / '.claude'
                if link_target is not None:
                    claude.symlink_to(link_target, target_is_directory=True)
                else:
                    claude.mkdir()
                if name.startswith('unmanaged'):
                    skill = claude / 'skills/agent-team-guide'
                    skill.mkdir(parents=True)
                    (skill / 'SKILL.md').write_text('my own skill')
                    instruction = claude / 'CLAUDE.md'
                    instruction.write_text('private unreadable rule')
                    self.make_unreadable(instruction)
                if name == 'incomplete-marker':
                    (claude / 'CLAUDE.md').write_text('mine\n' + settings.BEGIN + '\n')
                outside = self.snapshot(external)
                before = self.snapshot(claude) if link_target is None else {}
                settings.install(home, self.root, agents=['codex'])
                self.assertIn(settings.BEGIN, (home / '.codex/AGENTS.md').read_text())
                settings.uninstall(home, self.root)
                self.assertNotIn(settings.BEGIN, (home / '.codex/AGENTS.md').read_text())
                self.assertFalse((home / '.agents/skills/agent-team-guide').exists())
                self.assertFalse(settings.profile_path(home).exists())
                self.assertEqual(outside, self.snapshot(external))
                if link_target is None:
                    self.assertEqual(before, self.snapshot(claude))
                else:
                    self.assertTrue(claude.is_symlink())

    def test_changed_previously_managed_paths_are_refused_not_ignored(self):
        external = self.base / 'external-rule.md'
        external.write_text('external')
        def link(path):
            path.unlink()
            path.symlink_to(external)
        def directory(path):
            path.unlink()
            path.mkdir()
        def incomplete(path):
            path.write_text(path.read_text().replace(settings.END, ''))
        def replaced_skill(path):
            skill = path.parent / 'skills/agent-team-guide'
            skill.unlink()
            skill.mkdir()
        for name, change in [('symbolic-link', link), ('directory', directory),
                             ('incomplete-marker', incomplete), ('replaced-skill', replaced_skill)]:
            with self.subTest(change=name):
                home = self.home / name
                home.mkdir()
                settings.install(home, self.root, agents=list(settings.AGENTS), coordinator='codex')
                change(home / '.claude/CLAUDE.md')
                before = self.snapshot(home)
                with self.assertRaises(settings.SettingsError):
                    settings.install(home, self.root, agents=['codex'])
                with self.assertRaises(settings.SettingsError):
                    settings.uninstall(home, self.root)
                self.assertEqual(before, self.snapshot(home))
                self.assertEqual(external.read_text(), 'external')

    def test_legacy_install_without_profile_cleans_deselected_tools(self):
        self.install()
        settings.profile_path(self.home).unlink()
        self.assertEqual(settings.installed_agents(self.home, self.root), list(settings.AGENTS))
        claude = self.home / '.claude/CLAUDE.md'
        with claude.open('a') as stream:
            stream.write('keep my rule\n')
        settings.install(self.home, self.root, agents=['codex'])
        self.assertEqual(settings.load_profile(self.home)['agents'], ['codex'])
        self.assertNotIn(settings.BEGIN, claude.read_text())
        self.assertIn('keep my rule', claude.read_text())
        self.assertNotIn(settings.BEGIN, (self.home / '.gemini/GEMINI.md').read_text())
        self.assertFalse((self.home / '.claude/skills/agent-team-guide').exists())
        self.assertIn(settings.BEGIN, (self.home / '.codex/AGENTS.md').read_text())

    def test_other_checkout_cannot_take_over_or_clean_installation(self):
        other = self.base / 'other-checkout'
        for name in ('skills', 'instructions', 'bin'):
            shutil.copytree(self.root / name, other / name)
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                home = self.home / ('legacy' if legacy else 'profile')
                home.mkdir()
                settings.install(home, self.root, agents=list(settings.AGENTS), coordinator='codex')
                if legacy:
                    settings.profile_path(home).unlink()
                    self.assertEqual(settings.installed_agents(home, other), [])
                before = self.snapshot(home)
                with self.assertRaises(settings.SettingsError):
                    settings.install(home, other, agents=['codex'])
                with self.assertRaises(settings.SettingsError):
                    settings.uninstall(home, other)
                self.assertEqual(before, self.snapshot(home))

    def test_route_with_unrelated_restriction_needs_no_handoff(self):
        settings.install(self.home, self.root, agents=['claude', 'codex'], coordinator='claude',
                         allow_fallback=True)
        with patch('builtins.print') as output:
            self.assertTrue(settings.route(self.home, 'review', ['claude:opus']))
        result = json.loads(output.call_args.args[0])
        self.assertEqual(result['target']['agent'], 'codex')
        self.assertFalse(result['fallback'])
        self.assertFalse(result['handoff_required'])
        self.assertFalse(result['important_decisions_require_review'])

    def test_reapply_preserves_legacy_order_and_rebuild_requires_agents(self):
        self.install()
        path = settings.profile_path(self.home)
        hydrogen = {'agent': 'antigravity', 'model': 'hydrogen', 'effort': 'high'}
        opus = {'agent': 'claude', 'model': 'opus', 'effort': 'high'}
        sol = {'agent': 'codex', 'model': 'sol', 'effort': 'high'}
        legacy = {'version': 1, 'agents': list(settings.AGENTS), 'skip_ai': False,
                  'roles': {'coordinator': [sol], 'implementation': [hydrogen, sol],
                            'design': [opus], 'review': [sol], 'analysis': [hydrogen]}}
        path.write_text(json.dumps(legacy))
        settings.install(self.home, self.root)
        self.assertEqual(settings.load_profile(self.home), legacy)
        self.assertEqual(self.routed_model('implementation', []), 'hydrogen')
        self.assertEqual(self.routed_model('implementation', ['antigravity:hydrogen']), 'sol')
        self.assertEqual(self.routed_model('design', []), 'opus')
        with patch('builtins.print') as output:
            settings.route(self.home, 'review', implementer='codex', review_focus='hard')
        self.assertEqual(json.loads(output.call_args.args[0])['target'], sol)
        self.install(dry_run=True)
        self.assertEqual(settings.load_profile(self.home), legacy)
        self.install()
        self.assertEqual(settings.load_profile(self.home)['version'], 2)

    def test_doctor_detects_shadowing_ai_command(self):
        self.install()
        shadow = self.base / 'other-bin/ai'
        shadow.parent.mkdir()
        shadow.write_text('#!/bin/sh\n')
        with patch('builtins.print') as output, \
                patch.object(settings.shutil, 'which', side_effect=self.fake_which(ai=shadow)):
            self.assertFalse(settings.doctor(self.home, root=self.root))
        text = '\n'.join(str(call.args[0]) for call in output.call_args_list)
        self.assertIn('MISMATCH', text)
        settings.install(self.home, self.root, agents=list(settings.AGENTS), coordinator='codex',
                         skip_ai=True)
        with patch.object(settings.shutil, 'which', side_effect=self.fake_which(ai=shadow)):
            self.assertTrue(settings.doctor(self.home, root=self.root))

if __name__ == '__main__':
    unittest.main()
