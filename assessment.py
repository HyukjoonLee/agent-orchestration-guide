"""Compare an Orca catalog with the last confirmed evaluation of a role."""

from datetime import datetime, timedelta
import hashlib
import json
import os
import subprocess

from routing import SettingsError, role_key


def catalog_for(agent):
    executable = os.environ.get('ORCA_CLI_COMMAND') or 'orca'
    command = [executable, 'agent', 'models', '--agent', agent, '--json']
    try:
        probe = subprocess.run(command, check=True, capture_output=True, timeout=30)
        result = json.loads(probe.stdout)['result']
        if result['agent'] != agent or not isinstance(result['models'], list):
            raise ValueError
        models = {}
        for model in result['models']:
            name = model['id']
            if not isinstance(name, str) or not name.strip() or name in models:
                raise ValueError
            if not isinstance(model['efforts'], list):
                raise ValueError
            efforts = [item['value'] for item in model['efforts']]
            if not all(isinstance(value, str) and value for value in efforts):
                raise ValueError
            models[name] = sorted(efforts)
        if not models:
            raise ValueError
        return {'models': models, 'origin': result.get('origin'), 'fetched_at': result.get('fetchedAt')}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        raise SettingsError('Cannot verify Orca catalog for ' + agent +
                            '. Check the installed Orca CLI and workspace. Previous evaluation preserved.') from None


def check_catalog(profile, role, review_focus):
    key = role_key(profile, role, review_focus)
    targets = profile['roles'][key]
    tools = sorted({target['agent'] for target in targets})
    catalogs = {}
    failures = []
    for tool in tools:
        try:
            catalogs[tool] = catalog_for(tool)
        except SettingsError:
            failures.append(tool)
    report = {'role': role, 'review_focus': review_focus, 'profile_version': profile['version'],
              'candidates': targets, 'catalogs': catalogs, 'failed_agents': failures}
    if failures:
        # A partial catalog cannot identify a completed evaluation.
        return report
    # Observation times change between probes. Compare only IDs, efforts and approved choices.
    snapshot = {
        'version': profile['version'], 'role': role, 'focus': review_focus, 'candidates': targets,
        'models': {tool: catalog['models'] for tool, catalog in catalogs.items()},
    }
    encoded = json.dumps(snapshot, sort_keys=True).encode()
    report['fingerprint'] = hashlib.sha256(encoded).hexdigest()
    return report


def evaluation_reason(path, fingerprint, now):
    if not path.exists():
        return 'missing'
    try:
        record = json.loads(path.read_text())
        checked = datetime.fromisoformat(record['checked_at'])
        age = now - checked
        if age < timedelta(0):
            return 'invalid'
        if record['fingerprint'] != fingerprint:
            return 'changed'
        if age >= timedelta(days=7):
            return 'expired'
    except (ValueError, KeyError, TypeError, OverflowError):
        return 'invalid'
    return 'current'
