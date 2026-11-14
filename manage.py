#!/usr/bin/env python3
"""Shared agent policy and development tools. macOS/zsh, Python 3.9+."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parent
BEGIN = '<!-- BEGIN agent-orchestration-guide -->'
END = '<!-- END agent-orchestration-guide -->'
PROJECT_RECORDS_RULE = ('- 프로젝트 기록은 각 레포의 기존 로컬 문서만 사용하며 Git에서 추적하지 않는다. '
                        '이 설정 저장소나 공용 노트로 수집·연결하지 않는다.\n')
SHELL_BEGIN = '# BEGIN agent-orchestration-guide'
SHELL_END = '# END agent-orchestration-guide'
SHELL_FRAGMENT = (
    'if [[ -n "${VIRTUAL_ENV:-}" && ":$PATH:" == *":$VIRTUAL_ENV/bin:"* ]]; then\n'
    '  case ":$PATH:" in\n'
    '    *":$HOME/.local/bin:"*) ;;\n'
    '    *) export PATH="$PATH:$HOME/.local/bin" ;;\n'
    '  esac\n'
    'else\n'
    '  case "$PATH" in\n'
    '    "$HOME/.local/bin"|"$HOME/.local/bin":*) ;;\n'
    '    *) export PATH="$HOME/.local/bin:$PATH" ;;\n'
    '  esac\n'
    'fi\n'
)


class SettingsError(Exception):
    pass


def git(path, *args):
    result = subprocess.run(['git', '-C', str(path), *args], text=True,
                            capture_output=True, check=False)
    if result.returncode:
        raise SettingsError(result.stderr.strip() or 'Git command failed')
    return result.stdout.strip()


def state_dir(home):
    return home / '.agents' / 'state' / 'agent-orchestration-guide'


@contextmanager
def locked(home):
    directory = state_dir(home)
    safe_path(directory, home)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_path = directory / 'lock'
    safe_path(lock_path, home)
    with lock_path.open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def safe_path(path, boundary, allow_leaf_link=False):
    """Reject unexpected symlink ancestors rather than following them for writes."""
    try:
        relative = path.relative_to(boundary)
    except ValueError:
        raise SettingsError('Path outside expected directory: ' + str(path))
    current = boundary
    for index, part in enumerate(relative.parts):
        current /= part
        leaf = index == len(relative.parts) - 1
        if current.is_symlink() and not (leaf and allow_leaf_link):
            raise SettingsError('Unexpected symbolic link: ' + str(current))
        if not leaf and current.exists() and not current.is_dir():
            raise SettingsError('Parent is not a directory: ' + str(current))


def merge_block(original, fragment, begin=BEGIN, end_marker=END):
    block = begin + '\n' + fragment.rstrip() + '\n' + end_marker
    if begin not in original and end_marker not in original:
        return original + ('\n\n' if original and not original.endswith('\n') else '\n' if original else '') + block + '\n'
    if original.count(begin) != 1 or original.count(end_marker) != 1:
        raise SettingsError('Incomplete or duplicate agent-orchestration-guide markers')
    start, end = original.index(begin), original.index(end_marker)
    if end < start:
        raise SettingsError('Reversed agent-orchestration-guide markers')
    return original[:start] + block + original[end + len(end_marker):]


def atomic_write(path, content, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.agent-orchestration-guide-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            os.fchmod(stream.fileno(), mode)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def changed_link(path, source):
    if path.is_symlink():
        if path.resolve() == source.resolve():
            return False
        raise SettingsError('Existing link points elsewhere: ' + str(path))
    return True


def apply_plan(home, plan, dry_run=False):
    """Back up all replaced paths locally, and roll back on a failed install."""
    for path, kind, value in plan:
        print(kind + ': ' + str(path))
    if dry_run or not plan:
        return None
    safe_path(state_dir(home) / 'backups', home)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]
    backup = state_dir(home) / 'backups' / stamp
    backup.mkdir(parents=True, mode=0o700)
    entries = []
    try:
        for index, (path, kind, value) in enumerate(plan):
            path.parent.mkdir(parents=True, exist_ok=True)
            old_mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
            saved = backup / str(index)
            existed = path.exists() or path.is_symlink()
            if existed:
                shutil.move(str(path), saved)
            entries.append((path, saved if existed else None))
            if kind == 'link':
                path.symlink_to(value, target_is_directory=value.is_dir())
            elif kind == 'write':
                atomic_write(path, value, old_mode)
            elif kind != 'remove':
                raise SettingsError('Unknown install operation: ' + kind)
        atomic_write(backup / 'manifest.json', (json.dumps([
            {'path': str(path), 'original': str(saved) if saved else None}
            for path, saved in entries], ensure_ascii=False, indent=2) + '\n').encode())
    except BaseException:
        for path, saved in reversed(entries):
            if path.is_symlink() or path.is_file():
                path.unlink()
            elif path.exists():
                shutil.rmtree(path)
            if saved:
                shutil.move(str(saved), path)
        raise
    print('Local backup: ' + str(backup))
    return backup


def install(home, root=ROOT, dry_run=False, skip_ai=False):
    home, root = home.resolve(), root.resolve()
    plan = []
    sources = [
        (home / '.agents/skills/agent-team-guide', root / 'skills/agent-team-guide'),
        (home / '.agents/instructions/agent-orchestration-guide.md', root / 'instructions/common.md'),
        (home / '.claude/skills/agent-team-guide', root / 'skills/agent-team-guide'),
        (home / '.local/bin/ai', root / 'bin/ai'),
    ]
    if skip_ai:
        sources = [(path, source) for path, source in sources if source != root / 'bin/ai']
    for path, source in sources:
        if not source.exists():
            raise SettingsError('Missing shared source: ' + str(source))
        safe_path(path, home, allow_leaf_link=True)
        if source == root / 'bin/ai':
            if not source.is_file() or not os.access(source, os.X_OK):
                raise SettingsError('Shared CLI is not executable: ' + str(source))
            if path.exists() and not path.is_symlink():
                raise SettingsError('Existing ai command is not managed: ' + str(path))
        if path.exists() and not path.is_symlink():
            raise SettingsError('Existing path is not managed: ' + str(path))
        if changed_link(path, source):
            if path.is_dir() and (path / '.git').exists():
                raise SettingsError('Existing skill is a Git checkout: ' + str(path))
            plan.append((path, 'link', source))
    configs = ['.codex/AGENTS.md', '.claude/CLAUDE.md', '.gemini/GEMINI.md']
    override = home / '.codex/AGENTS.override.md'
    safe_path(override, home)
    if override.is_file() and override.read_bytes().strip():
        configs.append('.codex/AGENTS.override.md')
    fragment = ('## 에이전트 팀 운영 가이드\n\n'
                f'- 세션 시작 시 `{home / ".agents/instructions/agent-orchestration-guide.md"}`를 읽고 적용한다.\n'
                '- SS·DD 등 문서를 갱신하기 전에도 그 파일의 기록 작성·정리 정책을 확인한다.\n'
                + PROJECT_RECORDS_RULE +
                f'- 팀 역할·모델 정책의 원본은 `{home / ".agents/skills/agent-team-guide/SKILL.md"}`다.\n'
                '- 이 지침은 공통 운영의 시작점이다. '
                '나머지 기존 개인·회사 지침과 현재 사용자 지시·프로젝트 규칙은 보존한다.\n')
    for relative in configs:
        path = home / relative
        safe_path(path, home)
        if path.exists() and not path.is_file():
            raise SettingsError('Instruction path is not a file: ' + str(path))
        old = path.read_bytes() if path.exists() else b''
        new = merge_block(old.decode('utf-8'), fragment).encode()
        if old != new:
            plan.append((path, 'write', new))
    shell = home / '.zshrc'
    safe_path(shell, home)
    if shell.exists() and not shell.is_file():
        raise SettingsError('Shell configuration is not a file: ' + str(shell))
    old = shell.read_bytes() if shell.exists() else b''
    new = merge_block(old.decode('utf-8'), SHELL_FRAGMENT, SHELL_BEGIN, SHELL_END).encode()
    if old != new:
        plan.append((shell, 'write', new))
    return apply_plan(home, plan, dry_run)


def status(home, root=ROOT, skip_ai=False):
    print('Shared checkout: ' + str(root))
    print(git(root, 'status', '--short', '--branch'))
    valid = True
    for relative, source in [('.agents/skills/agent-team-guide', root / 'skills/agent-team-guide'),
                             ('.agents/instructions/agent-orchestration-guide.md', root / 'instructions/common.md'),
                             ('.claude/skills/agent-team-guide', root / 'skills/agent-team-guide'),
                             ('.local/bin/ai', root / 'bin/ai')]:
        if skip_ai and relative == '.local/bin/ai':
            continue
        path = home / relative
        ok = path.is_symlink() and path.resolve() == source.resolve() and source.exists()
        if relative == '.local/bin/ai':
            ok = ok and source.is_file() and os.access(source, os.X_OK)
        valid = valid and ok
        print(('OK ' if ok else 'MISSING/DIFFERENT ') + str(path))
    shell = home / '.zshrc'
    text = shell.read_text() if shell.is_file() else ''
    block = SHELL_BEGIN + '\n' + SHELL_FRAGMENT.rstrip() + '\n' + SHELL_END
    ok = text.count(SHELL_BEGIN) == text.count(SHELL_END) == 1 and block in text
    valid = valid and ok
    print(('OK ' if ok else 'MISSING/DIFFERENT ') + str(shell) + ' PATH bridge')
    configs = ['.codex/AGENTS.md', '.claude/CLAUDE.md', '.gemini/GEMINI.md']
    override = home / '.codex/AGENTS.override.md'
    if override.is_file() and override.read_bytes().strip():
        configs.append('.codex/AGENTS.override.md')
    for relative in configs:
        path = home / relative
        text = path.read_text() if path.is_file() else ''
        ok = (text.count(BEGIN) == text.count(END) == 1 and text.index(BEGIN) < text.index(END))
        block = text[text.index(BEGIN):text.index(END)] if ok else ''
        ok = ok and all(str(home / p) in block for p in [
            '.agents/instructions/agent-orchestration-guide.md', '.agents/skills/agent-team-guide/SKILL.md'])
        ok = ok and PROJECT_RECORDS_RULE.rstrip() in block and '.agents/notes/' not in block
        valid = valid and ok
        print(('OK ' if ok else 'MISSING/DIFFERENT ') + str(path) + ' instruction bridge')
    return valid


def remove_block(original, begin, end):
    if begin not in original and end not in original:
        return original
    if original.count(begin) != 1 or original.count(end) != 1:
        raise SettingsError('Incomplete or duplicate managed markers')
    start, finish = original.index(begin), original.index(end)
    if finish < start:
        raise SettingsError('Reversed managed markers')
    finish += len(end)
    if original[finish:finish + 1] == '\n':
        finish += 1
    return original[:start] + original[finish:]


def uninstall(home, root=ROOT, dry_run=False):
    """Remove only this checkout's links and named blocks, preserving later edits."""
    home, root = home.resolve(), root.resolve()
    plan = []
    sources = [
        ('.agents/skills/agent-team-guide', 'skills/agent-team-guide'),
        ('.claude/skills/agent-team-guide', 'skills/agent-team-guide'),
        ('.agents/instructions/agent-orchestration-guide.md', 'instructions/common.md'),
        ('.local/bin/ai', 'bin/ai'),
    ]
    for relative, source in sources:
        path = home / relative
        safe_path(path, home, allow_leaf_link=True)
        if path.is_symlink() and path.resolve() == root / source:
            plan.append((path, 'remove', None))
        elif path.exists() or path.is_symlink():
            if relative != '.local/bin/ai':
                raise SettingsError('Policy belongs to another installation; refusing uninstall: ' + str(path))
            print('PRESERVED unmanaged path: ' + str(path))
    configs = ['.codex/AGENTS.md', '.codex/AGENTS.override.md',
               '.claude/CLAUDE.md', '.gemini/GEMINI.md', '.zshrc']
    for relative in configs:
        path = home / relative
        safe_path(path, home)
        if not path.exists():
            continue
        old = path.read_bytes()
        begin, end = (SHELL_BEGIN, SHELL_END) if relative == '.zshrc' else (BEGIN, END)
        new = remove_block(old.decode('utf-8'), begin, end).encode()
        if old != new:
            plan.append((path, 'write', new))
    return apply_plan(home, plan, dry_run)


def doctor(home, project=None):
    """Report local paths and allowlisted defaults without running agent CLIs."""
    print('Python: ' + sys.version.split()[0] + ' (' + sys.executable + ')')
    for command in ('git', 'orca', 'ai', 'codex', 'claude', 'agy'):
        print('CLI ' + command + ': ' + (shutil.which(command) or 'MISSING'))

    valid = True
    codex = home / '.codex/config.toml'
    defaults = {}
    if codex.is_file():
        # Only top-level string defaults are needed; never dump TOML or MCP sections.
        for line in codex.read_text().splitlines():
            if line.lstrip().startswith('['):
                break
            match = re.match(r'^\s*(model|model_reasoning_effort|service_tier)\s*=\s*', line)
            if not match:
                continue
            value = line[match.end():].strip()
            try:
                if value.startswith('"'):
                    value, _ = json.JSONDecoder().raw_decode(value)
                elif value.startswith("'") and "'" in value[1:]:
                    value = value.split("'", 2)[1]
                else:
                    raise ValueError('Not a string default')
            except ValueError:
                value = '<unparsed>'
                valid = False
            defaults[match.group(1)] = value
    print('Saved Codex defaults: ' + json.dumps(defaults, ensure_ascii=False))

    paths = [('global', home / '.claude/settings.json')]
    if project is not None:
        project = project.resolve()
        if not project.is_dir():
            raise SettingsError('Project directory does not exist: ' + str(project))
        paths.extend((label, project / '.claude' / name) for label, name in [
            ('project', 'settings.json'), ('project-local', 'settings.local.json')])
    for label, path in paths:
        defaults = {}
        if path.is_file():
            try:
                data = json.loads(path.read_text())
                if not isinstance(data, dict):
                    raise ValueError('Not a settings object')
                for key in ('model', 'effortLevel'):
                    if key in data:
                        defaults[key] = data[key] if isinstance(data[key], str) else '<invalid>'
                        if not isinstance(data[key], str):
                            valid = False
            except ValueError:
                print('INVALID Claude ' + label + ' settings: ' + str(path))
                valid = False
                continue
        print('Saved Claude ' + label + ' defaults: ' + json.dumps(defaults, ensure_ascii=False))
    print('Runtime model/effort/service tier and account access: NOT VERIFIED')
    print('No agent CLI, authentication, API call, or settings write performed.')
    return valid


def main():
    if sys.version_info < (3, 9):
        print('ERROR: Python 3.9+ is required. Use an installed version such as python3.12.',
              file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    apply = sub.add_parser('apply', help='Link shared policy and preserve existing instructions')
    apply.add_argument('--dry-run', action='store_true')
    apply.add_argument('--skip-ai', action='store_true', help='Keep an existing ai command')
    check = sub.add_parser('status')
    check.add_argument('--skip-ai', action='store_true')
    remove = sub.add_parser('uninstall', help='Remove this guide links and blocks, preserving user edits')
    remove.add_argument('--dry-run', action='store_true')
    diagnostic = sub.add_parser('doctor', help='Read local CLI paths and saved model defaults')
    diagnostic.add_argument('--project', type=Path)
    args = parser.parse_args()
    home = Path.home().resolve()
    try:
        if args.command == 'status':
            return 0 if status(home, skip_ai=args.skip_ai) else 1
        elif args.command == 'doctor':
            return 0 if doctor(home, project=args.project) else 1
        else:
            operation = uninstall if args.command == 'uninstall' else install
            options = {} if args.command == 'uninstall' else {'skip_ai': args.skip_ai}
            if args.dry_run:
                operation(home, dry_run=True, **options)
            else:
                with locked(home):
                    operation(home, **options)
        return 0
    except (SettingsError, OSError, ValueError) as error:
        print('ERROR: ' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
