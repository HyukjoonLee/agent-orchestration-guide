import os
import json
import shutil
import sys
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'bin/ai'


class AiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.log = self.directory / 'calls'
        self.home = self.directory / 'home'
        self.home.mkdir()
        (self.directory / 'python3').symlink_to(sys.executable)
        self.select('claude', 'codex', 'antigravity')

    def select(self, *agents):
        import importlib.util
        spec = importlib.util.spec_from_file_location('settings_ai', SCRIPT.parents[1] / 'manage.py')
        settings = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(settings)
        profile = settings.make_profile(agents, coordinator=agents[0])
        path = settings.profile_path(self.home)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(profile))

    def tool(self, name, exit_code=0):
        command = self.directory / name
        command.write_text('#!/bin/zsh -f\n'
                           f'printf "{name} %s\\n" "$@" >> "$AI_TEST_LOG"\n'
                           f'exit {exit_code}\n')
        command.chmod(0o755)

    def run_ai(self, *args):
        env = dict(os.environ, PATH=str(self.directory), HOME=str(self.home), AI_TEST_LOG=str(self.log))
        env.pop('ORCA_CLI_COMMAND', None)
        return subprocess.run([str(SCRIPT), *args], env=env, text=True, capture_output=True)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_assess_and_confirm_only_probe_selected_role(self):
        self.select('claude')
        probe = self.directory / 'orca'
        probe.write_text(
            '#!/bin/zsh -f\n'
            'print -r -- "$*" >> "$AI_TEST_LOG"\n'
            """print -r -- '{"result":{"agent":"claude","models":[{"id":"sample","efforts":[]}]}}'\n"""
        )
        probe.chmod(0o755)
        args = ('assess', '--role', 'review', '--review-focus', 'hard')
        first = self.run_ai(*args)
        self.assertEqual(first.returncode, 0, first.stderr)
        report = json.loads(first.stdout)
        self.assertTrue(report['reassessment_due'])
        confirmed = self.run_ai(*args, '--brief', '--confirm', report['fingerprint'])
        self.assertEqual(confirmed.returncode, 0, confirmed.stderr)
        summary = json.loads(confirmed.stdout)
        self.assertEqual(summary['reason'], 'confirmed')
        self.assertNotIn('catalogs', summary)
        self.assertEqual(summary['catalog_sizes'], {'claude': 1})
        self.assertEqual(self.calls(), ['agent models --agent claude --json'] * 2)
        result = self.run_ai('route', '--role', 'review', '--review-focus', 'hard',
                             '--implementer', 'claude')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['target']['model'], 'opus')
        self.assertEqual(len(self.calls()), 2)

    def test_updates_installed_tools_and_reports_success(self):
        for name in ('claude', 'codex', 'agy'):
            self.tool(name)
        result = self.run_ai('update')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), ['claude update', 'codex update', 'agy update'])
        self.assertIn('3개 완료, 0개 실패, 0개 건너뜀', result.stdout)

    def test_skips_missing_tools(self):
        self.tool('codex')
        result = self.run_ai('update')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), ['codex update'])
        self.assertIn('1개 완료, 0개 실패, 2개 건너뜀', result.stdout)

    def test_continues_after_failure_and_returns_nonzero(self):
        self.tool('claude', exit_code=9)
        self.tool('codex')
        self.tool('agy', exit_code=1)
        result = self.run_ai('update')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.calls(), ['claude update', 'codex update', 'agy update'])
        self.assertIn('1개 완료, 2개 실패, 0개 건너뜀', result.stdout)
        self.assertIn('실패: claude, agy', result.stderr)

    def test_no_installed_tools_is_not_reported_as_success(self):
        result = self.run_ai('update')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.calls(), [])
        self.assertIn('업데이트할 CLI가 없습니다.', result.stderr)

    def test_installed_unselected_tools_are_never_called(self):
        self.select('claude')
        for name in ('claude', 'codex', 'agy'):
            self.tool(name)
        result = self.run_ai('update')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), ['claude update'])

    def test_missing_or_invalid_profile_never_calls_tools(self):
        self.tool('claude')
        path = self.home / '.agents/state/agent-orchestration-guide/profile.json'
        for content in ('{}', None):
            if content is None:
                path.unlink()
            else:
                path.write_text(content)
            result = self.run_ai('update')
            self.assertEqual(result.returncode, 1)
            self.assertEqual(self.calls(), [])

    def test_help_and_invalid_arguments_do_not_invoke_tools(self):
        self.tool('claude')
        for args, code in [(('--help',), 0), (('-h',), 0), ((), 2),
                           (('unknown',), 2), (('update', 'extra'), 2)]:
            with self.subTest(args=args):
                result = self.run_ai(*args)
                self.assertEqual(result.returncode, code)
                self.assertIn('Usage: ai update' if args != ('update', 'extra') else 'usage:', result.stdout + result.stderr)
        self.assertEqual(self.calls(), [])


    def interpreter_directory(self, *names):
        """PATH with an unsupported python3 and only the named versioned interpreters."""
        directory = Path(tempfile.mkdtemp(prefix='interpreters-', dir=self.directory))
        old = directory / 'python3'
        old.write_text('#!/bin/zsh -f\nexit 1\n')
        old.chmod(0o755)
        for name in names:
            (directory / name).symlink_to(sys.executable)
        return directory

    def run_profile(self, command, path):
        env = dict(os.environ, PATH=str(path), HOME=str(self.home))
        return subprocess.run([str(command), 'profile'], env=env, text=True, capture_output=True)

    def test_finds_newer_versioned_python_when_python3_is_unsupported(self):
        for name in ('python3.15', 'python3.20'):
            with self.subTest(interpreter=name):
                directory = self.interpreter_directory(name)
                result = self.run_profile(SCRIPT, directory)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)['agents'], ['claude', 'codex', 'antigravity'])

    def test_unsupported_python_only_reports_requirement(self):
        result = self.run_profile(SCRIPT, self.interpreter_directory())
        self.assertEqual(result.returncode, 1)
        self.assertIn('Python 3.9+ is required', result.stderr)

    def test_linked_command_runs_checkout_with_spaces_and_shell_characters(self):
        checkout = self.directory / 'guide $(touch injected) checkout'
        (checkout / 'bin').mkdir(parents=True)
        shutil.copy2(SCRIPT, checkout / 'bin/ai')
        for module in ('manage.py', 'routing.py', 'assessment.py'):
            shutil.copy2(SCRIPT.parents[1] / module, checkout / module)
        link = self.home / '.local/bin/ai'
        link.parent.mkdir(parents=True)
        link.symlink_to(checkout / 'bin/ai')
        result = self.run_profile(link, self.interpreter_directory('python3.15'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['version'], 2)
        self.assertEqual(list(self.directory.glob('injected')), [])
        self.assertFalse((Path.cwd() / 'injected').exists())

if __name__ == '__main__':
    unittest.main()
