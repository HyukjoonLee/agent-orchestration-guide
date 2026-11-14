import os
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

    def tool(self, name, exit_code=0):
        command = self.directory / name
        command.write_text('#!/bin/zsh -f\n'
                           f'printf "{name} %s\\n" "$@" >> "$AI_TEST_LOG"\n'
                           f'exit {exit_code}\n')
        command.chmod(0o755)

    def run_ai(self, *args):
        env = dict(os.environ, PATH=str(self.directory), AI_TEST_LOG=str(self.log))
        return subprocess.run([str(SCRIPT), *args], env=env, text=True, capture_output=True)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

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

    def test_help_and_invalid_arguments_do_not_invoke_tools(self):
        self.tool('claude')
        for args, code in [(('--help',), 0), (('-h',), 0), ((), 2),
                           (('unknown',), 2), (('update', 'extra'), 2)]:
            with self.subTest(args=args):
                result = self.run_ai(*args)
                self.assertEqual(result.returncode, code)
                self.assertIn('Usage: ai update', result.stdout + result.stderr)
        self.assertEqual(self.calls(), [])


if __name__ == '__main__':
    unittest.main()
