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

from assessment import check_catalog, evaluation_reason
from routing import (
    AGENTS, REVIEW_FOCUSES, ROLES, SettingsError, make_profile, select_route,
    upgrade_legacy_names, validate_profile,
)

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


def git(path, *args):
    result = subprocess.run(['git', '-C', str(path), *args], text=True,
                            capture_output=True, check=False)
    if result.returncode:
        raise SettingsError(result.stderr.strip() or 'Git command failed')
    return result.stdout.strip()


def state_dir(home):
    return home / '.agents' / 'state' / 'agent-orchestration-guide'


COMMANDS = {'codex': 'codex', 'claude': 'claude', 'antigravity': 'agy'}
BRIDGES = {'codex': '.codex/AGENTS.md', 'claude': '.claude/CLAUDE.md',
           'antigravity': '.gemini/GEMINI.md'}


def profile_path(home):
    return state_dir(home) / 'profile.json'


def load_profile(home):
    path = profile_path(home)
    safe_path(path, home)
    if not path.is_file():
        raise SettingsError('No local profile. Choose your tools in the README installation table '
                            'and preview apply --agents ... --dry-run first.')
    try:
        saved = json.loads(path.read_text())
    except (ValueError, UnicodeError):
        raise SettingsError('Invalid local profile JSON; contents omitted')
    return validate_profile(upgrade_legacy_names(saved))


def recorded_agents(path):
    """Read the saved tool selection; known retired models are allowed so apply --agents can rebuild."""
    try:
        saved = json.loads(path.read_text())
    except (ValueError, UnicodeError):
        raise SettingsError('Invalid local profile JSON; contents omitted')
    return validate_profile(upgrade_legacy_names(saved), allow_retired=True)['agents']


def installed_agents(home, root):
    """Use recorded selection; only a proven pre-profile installation implies all tools."""
    path = profile_path(home)
    safe_path(path, home)
    if path.exists():
        return recorded_agents(path)
    legacy_links = [('.agents/skills/agent-team-guide', 'skills/agent-team-guide'),
                    ('.agents/instructions/agent-orchestration-guide.md', 'instructions/common.md')]
    for relative, source in legacy_links:
        link = home / relative
        safe_path(link, home, allow_leaf_link=True)
        if not link.is_symlink() or link.resolve() != root / source:
            return []
    return list(AGENTS)


def selected_bridges(home, agents):
    configs = [BRIDGES[agent] for agent in agents]
    if 'codex' in agents:
        override = home / '.codex/AGENTS.override.md'
        safe_path(override, home)
        if override.is_file() and override.read_bytes().strip():
            configs.append('.codex/AGENTS.override.md')
    return configs


def route(home, role, blocked_models=(), blocked_agents=(), **options):
    profile = load_profile(home)
    result = select_route(profile, role, blocked_models, blocked_agents, **options)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result['target'] is not None


def assess(home, role, review_focus, confirm, brief=False):
    if role == 'review' and review_focus is None:
        review_focus = 'general'
    profile = load_profile(home)
    report = check_catalog(profile, role, review_focus)
    catalogs = report['catalogs']
    if brief:
        del report['catalogs']
        report['catalog_sizes'] = {tool: len(data['models']) for tool, data in catalogs.items()}
    if report['failed_agents']:
        reason = 'partial' if catalogs else 'unavailable'
        report.update(reason=reason, reassessment_due=True)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        failed = ', '.join(report['failed_agents'])
        raise SettingsError(f'목록 조회 실패 ({failed}). 기존 평가 기록을 유지합니다. '
                            'Orca와 해당 CLI를 확인하고 미확인 도구는 배정에서 제외하세요.')
    name = role if review_focus is None else role + '-' + review_focus
    path = state_dir(home) / 'assessments' / (name + '.json')
    safe_path(path, home)
    now = datetime.now(timezone.utc)
    fingerprint = report['fingerprint']
    reason = evaluation_reason(path, fingerprint, now)
    if confirm is not None:
        if confirm != fingerprint:
            raise SettingsError('Assessment changed. Recheck this role before confirming.')
        record = {'checked_at': now.isoformat(), 'fingerprint': fingerprint}
        with locked(home):
            safe_path(path, home)
            if load_profile(home) != profile:
                raise SettingsError('Profile changed during assessment. Recheck this role.')
            atomic_write(path, (json.dumps(record) + '\n').encode())
        reason = 'confirmed'
    report.update(reason=reason, reassessment_due=reason not in ('current', 'confirmed'))
    print(json.dumps(report, ensure_ascii=False, indent=2))


def update_agents(home):
    profile = load_profile(home)
    completed, failed, skipped = [], [], []
    for agent in profile['agents']:
        command = COMMANDS[agent]
        executable = shutil.which(command)
        if not executable:
            skipped.append(command)
            print(command + ' 없음, 건너뜀', flush=True)
            continue
        print(command + ' 업데이트 중...', flush=True)
        try:
            result = subprocess.run([executable, 'update'], check=False)
        except OSError:
            failed.append(command)
            print(command + ' 실행 실패', file=sys.stderr)
            continue
        (completed if result.returncode == 0 else failed).append(command)
    print(f'요약: {len(completed)}개 완료, {len(failed)}개 실패, {len(skipped)}개 건너뜀')
    if failed:
        print('실패: ' + ', '.join(failed), file=sys.stderr)
    if not completed:
        print('업데이트할 CLI가 없습니다.' if not failed else '성공한 업데이트가 없습니다.', file=sys.stderr)
    return bool(completed) and not failed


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


def managed_span(text, begin, end):
    """Recognize entire LF or CRLF lines only, excluding the final line ending."""
    pattern = rf'^(?:{re.escape(begin)}|{re.escape(end)})(?=\r?$)'
    markers = list(re.finditer(pattern, text, re.MULTILINE))
    if not markers:
        return None
    if len(markers) != 2 or markers[0].group() != begin or markers[1].group() != end:
        raise SettingsError('Incomplete, duplicate or reversed managed markers')
    return markers[0].start(), markers[1].end()


def merge_block(original, fragment, begin=BEGIN, end_marker=END):
    block = begin + '\n' + fragment.rstrip() + '\n' + end_marker
    span = managed_span(original, begin, end_marker)
    if span is None:
        separator = '\n' if original and not original.endswith('\n') else ''
        return original + separator + block + '\n'
    start, finish = span
    return original[:start] + block + original[finish:]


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


def preview_change(home, path, kind, value):
    if kind == 'link':
        print('  -> ' + str(value))
        return
    if kind != 'write' or path.parent == state_dir(home):
        return
    begin, end = BEGIN, END
    if path == home / '.zshrc':
        begin, end = SHELL_BEGIN, SHELL_END
    # Show only the generated block. The surrounding file may contain secrets.
    text = value.decode('utf-8')
    span = managed_span(text, begin, end)
    if span is None:
        print('  관리 블록만 제거합니다.')
        return
    start, finish = span
    print(text[start:finish])


def apply_plan(home, plan, dry_run=False):
    """Back up all replaced paths locally, and roll back on a failed install."""
    for path, kind, value in plan:
        print(kind + ': ' + str(path))
        if dry_run:
            preview_change(home, path, kind, value)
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


def unmanaged_ai_marker(home):
    # Older installs wrote a PATH block even with --skip-ai.
    path = state_dir(home) / 'ai-unmanaged'
    safe_path(path, home)
    if path.exists() and (not path.is_file() or path.read_bytes() != b'skipped\n'):
        raise SettingsError('Unexpected ai ownership marker: ' + str(path))
    return path


def install(home, root=ROOT, dry_run=False, skip_ai=None, agents=None, coordinator=None,
            coordinator_model=None, allow_fallback=None):
    home, root = home.resolve(), root.resolve()
    previous_agents = installed_agents(home, root)
    if agents is None:
        if coordinator is not None or coordinator_model is not None or allow_fallback is not None:
            raise SettingsError('Changing routing requires --agents to rebuild the profile explicitly')
        profile = load_profile(home)
        if skip_ai is not None:
            profile['skip_ai'] = skip_ai
    else:
        profile = make_profile(agents, coordinator, coordinator_model, bool(allow_fallback), bool(skip_ai))
    skip_ai = profile['skip_ai']
    print('선택한 CLI의 사용자 지침은 다른 프로젝트에도 적용됩니다.')
    print('Local selection: ' + json.dumps(profile, ensure_ascii=False))
    plan = []
    marker = unmanaged_ai_marker(home)
    if skip_ai and not previous_agents and not marker.exists():
        plan.append((marker, 'write', b'skipped\n'))
    elif not skip_ai and marker.exists():
        plan.append((marker, 'remove', None))
    local_profile = profile_path(home)
    safe_path(local_profile, home)
    payload = (json.dumps(profile, ensure_ascii=False, indent=2) + '\n').encode()
    if not local_profile.exists() or local_profile.read_bytes() != payload:
        plan.append((local_profile, 'write', payload))
    sources = [
        (home / '.agents/skills/agent-team-guide', root / 'skills/agent-team-guide'),
        (home / '.agents/instructions/agent-orchestration-guide.md', root / 'instructions/common.md'),
        (home / '.claude/skills/agent-team-guide', root / 'skills/agent-team-guide'),
        (home / '.local/bin/ai', root / 'bin/ai'),
    ]
    if 'claude' not in profile['agents']:
        sources = [(path, source) for path, source in sources if path != home / '.claude/skills/agent-team-guide']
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
    configs = selected_bridges(home, profile['agents'])
    fragment = ('## 에이전트 팀 운영 가이드\n\n'
                f'- 세션 시작 시 `{home / ".agents/instructions/agent-orchestration-guide.md"}`를 읽고 적용한다.\n'
                f'- 배정 전에 로컬 선택 설정 `{profile_path(home)}`을 읽고 허용된 도구·역할별 후보만 사용한다. 설정이 없거나 잘못되면 배정을 멈춘다.\n'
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
    removed_agents = [agent for agent in previous_agents if agent not in profile['agents']]
    for agent in removed_agents:
        for relative in managed_bridges(agent):
            plan.extend(block_removal(home, relative, BEGIN, END))
    if 'claude' in removed_agents:
        path = home / '.claude/skills/agent-team-guide'
        safe_path(path, home, allow_leaf_link=True)
        if path.is_symlink() and path.resolve() == root / 'skills/agent-team-guide':
            plan.append((path, 'remove', None))
        elif path.exists() or path.is_symlink():
            raise SettingsError('Previously managed Claude skill changed; refusing cleanup: ' + str(path))
    if skip_ai:
        return apply_plan(home, plan, dry_run)
    shell = home / '.zshrc'
    safe_path(shell, home)
    if shell.exists() and not shell.is_file():
        raise SettingsError('Shell configuration is not a file: ' + str(shell))
    old = shell.read_bytes() if shell.exists() else b''
    new = merge_block(old.decode('utf-8'), SHELL_FRAGMENT, SHELL_BEGIN, SHELL_END).encode()
    if old != new:
        plan.append((shell, 'write', new))
    return apply_plan(home, plan, dry_run)


def status(home, root=ROOT, skip_ai=None):
    profile = load_profile(home)
    skip_ai = profile['skip_ai'] if skip_ai is None else skip_ai
    print('Enabled agents: ' + ', '.join(profile['agents']))
    print('Shared checkout: ' + str(root))
    print(git(root, 'status', '--short', '--branch'))
    valid = True
    for relative, source in [('.agents/skills/agent-team-guide', root / 'skills/agent-team-guide'),
                             ('.agents/instructions/agent-orchestration-guide.md', root / 'instructions/common.md'),
                             ('.claude/skills/agent-team-guide', root / 'skills/agent-team-guide'),
                             ('.local/bin/ai', root / 'bin/ai')]:
        if relative == '.claude/skills/agent-team-guide' and 'claude' not in profile['agents']:
            continue
        if skip_ai and relative == '.local/bin/ai':
            continue
        path = home / relative
        ok = path.is_symlink() and path.resolve() == source.resolve() and source.exists()
        if relative == '.local/bin/ai':
            ok = ok and source.is_file() and os.access(source, os.X_OK)
        valid = valid and ok
        print(('OK ' if ok else 'MISSING/DIFFERENT ') + str(path))
    if not skip_ai:
        shell = home / '.zshrc'
        text = shell.read_text() if shell.is_file() else ''
        block = SHELL_BEGIN + '\n' + SHELL_FRAGMENT.rstrip() + '\n' + SHELL_END
        span = managed_span(text, SHELL_BEGIN, SHELL_END)
        ok = span is not None and text[span[0]:span[1]] == block
        valid = valid and ok
        print(('OK ' if ok else 'MISSING/DIFFERENT ') + str(shell) + ' PATH bridge')
    configs = selected_bridges(home, profile['agents'])
    for relative in configs:
        path = home / relative
        text = path.read_text() if path.is_file() else ''
        span = managed_span(text, BEGIN, END)
        block = text[span[0]:span[1]] if span else ''
        ok = all(str(home / p) in block for p in [
            '.agents/instructions/agent-orchestration-guide.md', '.agents/skills/agent-team-guide/SKILL.md'])
        ok = ok and str(profile_path(home)) in block
        ok = ok and PROJECT_RECORDS_RULE.rstrip() in block and '.agents/notes/' not in block
        valid = valid and ok
        print(('OK ' if ok else 'MISSING/DIFFERENT ') + str(path) + ' instruction bridge')
    return valid


def remove_block(original, begin, end):
    span = managed_span(original, begin, end)
    if span is None:
        return original
    start, finish = span
    if original.startswith('\r\n', finish):
        finish += 2
    elif original.startswith('\n', finish):
        finish += 1
    return original[:start] + original[finish:]


def managed_bridges(agent):
    """Instruction files this guide may have written for one selected tool."""
    relatives = [BRIDGES[agent]]
    if agent == 'codex':
        relatives.append('.codex/AGENTS.override.md')
    return relatives


def block_removal(home, relative, begin, end):
    """Plan removal of a managed block; a changed previously managed path is an error."""
    path = home / relative
    safe_path(path, home)
    if not path.exists():
        return []
    if not path.is_file():
        raise SettingsError('Previously managed instruction is not a file; refusing cleanup: ' + str(path))
    old = path.read_bytes()
    new = remove_block(old.decode('utf-8'), begin, end).encode()
    if new == old:
        return []
    return [(path, 'write', new)]


def uninstall(home, root=ROOT, dry_run=False):
    """Remove only this checkout's links and named blocks, preserving later edits."""
    home, root = home.resolve(), root.resolve()
    agents = installed_agents(home, root)
    plan = []
    marker = unmanaged_ai_marker(home)
    clean_ai = bool(agents) and not marker.exists()
    if marker.exists():
        plan.append((marker, 'remove', None))
    sources = [
        ('.agents/skills/agent-team-guide', 'skills/agent-team-guide'),
        ('.claude/skills/agent-team-guide', 'skills/agent-team-guide'),
        ('.agents/instructions/agent-orchestration-guide.md', 'instructions/common.md'),
        ('.local/bin/ai', 'bin/ai'),
    ]
    if 'claude' not in agents:
        sources = [(relative, source) for relative, source in sources
                   if relative != '.claude/skills/agent-team-guide']
    for relative, source in sources:
        if relative == '.local/bin/ai' and not clean_ai:
            continue
        path = home / relative
        safe_path(path, home, allow_leaf_link=True)
        if path.is_symlink() and path.resolve() == root / source:
            plan.append((path, 'remove', None))
        elif path.exists() or path.is_symlink():
            if relative != '.local/bin/ai':
                raise SettingsError('Policy belongs to another installation; refusing uninstall: ' + str(path))
            print('PRESERVED unmanaged path: ' + str(path))
    for agent in agents:
        for relative in managed_bridges(agent):
            plan.extend(block_removal(home, relative, BEGIN, END))
    if clean_ai:
        plan.extend(block_removal(home, '.zshrc', SHELL_BEGIN, SHELL_END))
    local_profile = profile_path(home)
    safe_path(local_profile, home)
    if local_profile.exists():
        plan.append((local_profile, 'remove', None))
    return apply_plan(home, plan, dry_run)


def doctor(home, project=None, root=ROOT):
    """Report local paths and allowlisted defaults without running agent CLIs."""
    print('Python: ' + sys.version.split()[0] + ' (' + sys.executable + ')')
    profile = load_profile(home)
    valid = True
    commands = ['git', 'orca'] + ([] if profile['skip_ai'] else ['ai'])
    commands.extend(COMMANDS[agent] for agent in profile['agents'])
    for command in commands:
        found = shutil.which(command)
        print('CLI ' + command + ': ' + (found or 'MISSING (selected/required)'))
        valid = valid and bool(found)
        if command == 'ai' and found and Path(found).resolve() != (root / 'bin/ai').resolve():
            print('MISMATCH: PATH ai is not this guide command')
            valid = False
    for agent in AGENTS:
        if agent not in profile['agents']:
            print('DISABLED: ' + agent)
    codex = home / '.codex/config.toml'
    defaults = {}
    if 'codex' in profile['agents'] and codex.is_file():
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

    paths = [('global', home / '.claude/settings.json')] if 'claude' in profile['agents'] else []
    if project is not None:
        project = project.resolve()
        if not project.is_dir():
            raise SettingsError('Project directory does not exist: ' + str(project))
        if 'claude' in profile['agents']:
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
    apply.add_argument('--skip-ai', action='store_true', default=None, help='Keep an existing ai command')
    apply.add_argument('--agents', nargs='+', choices=AGENTS)
    apply.add_argument('--coordinator', choices=AGENTS)
    apply.add_argument('--coordinator-model', help='Policy model name, not a launch ID')
    apply.add_argument('--allow-fallback', action='store_true', default=None)
    check = sub.add_parser('status')
    check.add_argument('--skip-ai', action='store_true', default=None)
    remove = sub.add_parser('uninstall', help='Remove this guide links and blocks, preserving user edits')
    remove.add_argument('--dry-run', action='store_true')
    diagnostic = sub.add_parser('doctor', help='Read local CLI paths and saved model defaults')
    diagnostic.add_argument('--project', type=Path)
    routing = sub.add_parser('route', help='Select an allowed target; does not launch or change sessions')
    routing.add_argument('--role', choices=ROLES, required=True)
    routing.add_argument('--blocked-model', action='append', default=[])
    routing.add_argument('--blocked-agent', action='append', choices=AGENTS, default=[])
    routing.add_argument('--agent', choices=AGENTS, help='Restrict to one approved tool')
    routing.add_argument('--implementer', choices=AGENTS, help='Tool used for the change under review')
    routing.add_argument('--review-focus', choices=REVIEW_FOCUSES, help='Review scope for a new independent session')
    assessment = sub.add_parser('assess', help='Check selected Orca model catalogs for changes')
    assessment.add_argument('--role', choices=ROLES, required=True)
    assessment.add_argument('--review-focus', choices=REVIEW_FOCUSES)
    assessment.add_argument('--brief', action='store_true', help='Show counts instead of full model catalogs')
    assessment.add_argument('--confirm', metavar='FINGERPRINT', help='Record a completed evaluation locally')
    sub.add_parser('update', help='Update only selected agent CLIs')
    sub.add_parser('profile', help='Show local selection and authorized candidates')
    args = parser.parse_args()
    home = Path.home().resolve()
    try:
        if args.command == 'profile':
            print(json.dumps(load_profile(home), ensure_ascii=False, indent=2))
            return 0
        if args.command == 'assess':
            assess(home, args.role, args.review_focus, args.confirm, args.brief)
            return 0
        if args.command == 'route':
            selected = route(home, args.role, args.blocked_model, args.blocked_agent,
                             agent=args.agent, implementer=args.implementer, review_focus=args.review_focus)
            return 0 if selected else 1
        if args.command == 'update':
            return 0 if update_agents(home) else 1
        if args.command == 'status':
            return 0 if status(home, skip_ai=args.skip_ai) else 1
        elif args.command == 'doctor':
            return 0 if doctor(home, project=args.project) else 1
        else:
            operation = uninstall if args.command == 'uninstall' else install
            options = {} if args.command == 'uninstall' else {
                'skip_ai': args.skip_ai, 'agents': args.agents, 'coordinator': args.coordinator,
                'coordinator_model': args.coordinator_model, 'allow_fallback': args.allow_fallback}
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
