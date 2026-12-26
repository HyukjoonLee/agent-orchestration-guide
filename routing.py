"""Model families, profile validation and offline role selection."""

import random


class SettingsError(Exception):
    pass


AGENTS = ('codex', 'claude', 'antigravity')
# These are policy names, not provider launch IDs. Resolve against the current CLI.
V1_MODELS = {
    'codex': ('astra', 'sol'),
    'claude': ('opus', 'sonnet', 'fable'),
    'antigravity': ('hydrogen', 'neon'),
}
MODELS = {**V1_MODELS, 'antigravity': ('helium', 'hydrogen', 'neon', 'carbon')}
# Policy names are model families; each launch resolves the latest official version in the CLI.
# Older profiles saved versioned Claude names; read them as the matching family.
LEGACY_MODEL_NAMES = {'claude': {'opus-5.5': 'opus', 'sonnet-5.5': 'sonnet', 'fable-5.2': 'fable'}}
# Retired policy names that older profiles may still contain; apply --agents rebuilds them.
RETIRED_MODELS = {'antigravity': ('argon',)}


# Each tool contributes one primary per role. Order within a tool is binding.
STARTING_MODELS = {
    'coordinator': {
        'codex': ('astra', 'high'), 'claude': ('opus', 'high'), 'antigravity': ('helium', 'high'),
    },
    'implementation': {
        'codex': ('sol', 'high'), 'claude': ('sonnet', 'medium'), 'antigravity': ('helium', 'high'),
    },
    'design': {
        'codex': ('astra', 'high'), 'claude': ('opus', 'high'), 'antigravity': ('neon', 'high'),
    },
    'analysis': {
        'codex': ('sol', 'high'), 'claude': ('opus', 'medium'), 'antigravity': ('helium', 'high'),
    },
    'review': {
        'codex': ('sol', 'high'), 'claude': ('sonnet', 'high'), 'antigravity': ('helium', 'high'),
    },
    'review_hard': {
        'codex': ('sol', 'high'), 'claude': ('opus', 'high'), 'antigravity': ('neon', 'high'),
    },
}
FALLBACKS = {
    'fable': ('opus', 'sonnet'), 'opus': ('sonnet',), 'astra': ('sol',),
    'neon': ('hydrogen',), 'helium': ('hydrogen',),
}
REVIEW_FOCUSES = ('general', 'hard', 'correctness', 'boundaries')
ROLES = ('coordinator', 'implementation', 'design', 'review', 'analysis')


def family_name(agent, model):
    if not isinstance(agent, str) or not isinstance(model, str):
        return model
    return LEGACY_MODEL_NAMES.get(agent, {}).get(model, model)


def upgrade_legacy_names(profile):
    """Rename versioned Claude models in a saved profile; validation still checks the result."""
    roles = profile.get('roles') if isinstance(profile, dict) else None
    if not isinstance(roles, dict):
        return profile
    for candidates in roles.values():
        if not isinstance(candidates, list):
            continue
        for target in candidates:
            if isinstance(target, dict) and isinstance(target.get('agent'), str):
                target['model'] = family_name(target['agent'], target.get('model'))
    return profile


def validate_profile(profile, allow_retired=False):
    version = profile.get('version') if isinstance(profile, dict) else None
    if type(version) is int and version not in (1, 2):
        raise SettingsError('Profile version ' + str(version) + ' is not supported by this guide version; '
                            'use a compatible guide checkout. The profile was not changed')
    if (not isinstance(profile, dict) or type(version) is not int
            or set(profile) != {'version', 'agents', 'skip_ai', 'roles'}):
        raise SettingsError('Unsupported local profile format; contents omitted. Check the file or restore it '
                            'from the local backup, or move it aside and run apply --agents ...')
    enabled = profile.get('agents')
    if (not isinstance(enabled, list) or not enabled
            or any(not isinstance(agent, str) or agent not in AGENTS for agent in enabled)
            or len(set(enabled)) != len(enabled)):
        raise SettingsError('Profile agents must be a nonempty unique selection')
    if not isinstance(profile.get('skip_ai'), bool):
        raise SettingsError('Profile skip_ai must be boolean')
    roles = profile.get('roles')
    required = set(ROLES)
    if version == 2:
        required.add('review_hard')
    if not isinstance(roles, dict) or set(roles) != required:
        raise SettingsError('Profile must define all supported roles')
    supported = V1_MODELS if version == 1 else MODELS
    for role, candidates in roles.items():
        if not isinstance(candidates, list) or not candidates:
            raise SettingsError('Each role needs at least one candidate: ' + role)
        seen = set()
        for target in candidates:
            if not isinstance(target, dict) or set(target) != {'agent', 'model', 'effort'}:
                raise SettingsError('Invalid role candidate: ' + role)
            agent, model, effort = target['agent'], target['model'], target['effort']
            has_valid_types = all(isinstance(value, str) for value in (agent, model, effort))
            if not has_valid_types or agent not in enabled or effort not in ('medium', 'high'):
                raise SettingsError('Candidate must use an enabled agent and supported policy model')
            is_retired = model in RETIRED_MODELS.get(agent, ())
            if is_retired and not allow_retired:
                raise SettingsError('Retired policy model ' + agent + ':' + model
                                    + '; rebuild the profile with apply --agents ...')
            if not is_retired and model not in supported[agent]:
                raise SettingsError('Candidate must use an enabled agent and supported policy model')
            key = (agent, model)
            if key in seen:
                raise SettingsError('Duplicate role candidate: ' + role)
            if version == 2 and role == 'coordinator' and agent != candidates[0]['agent']:
                raise SettingsError('Coordinator alternatives must use the same agent')
            seen.add(key)
    return profile


def make_profile(agents, coordinator=None, coordinator_model=None, allow_fallback=False,
                 skip_ai=False):
    enabled = list(agents)
    if not enabled or any(agent not in AGENTS for agent in enabled) or len(set(enabled)) != len(enabled):
        raise SettingsError('Select unique agents from codex, claude, antigravity')
    if coordinator is None:
        if len(enabled) != 1:
            raise SettingsError('Multiple agents require --coordinator')
        coordinator = enabled[0]
    if coordinator not in enabled:
        raise SettingsError('Coordinator must be an enabled agent')
    primary = STARTING_MODELS['coordinator'][coordinator][0]
    if coordinator_model is not None:
        primary = family_name(coordinator, coordinator_model)
    if primary not in MODELS[coordinator]:
        raise SettingsError('Unsupported coordinator policy model')

    roles = {}
    for role, defaults in STARTING_MODELS.items():
        targets = []
        for agent, (model, effort) in defaults.items():
            if agent not in enabled:
                continue
            if role == 'coordinator' and agent != coordinator:
                continue
            if role == 'coordinator':
                model = primary
            targets.append(candidate(agent, model, effort))
            if allow_fallback:
                for alternate in FALLBACKS.get(model, ()):
                    targets.append(candidate(agent, alternate, 'high'))
        roles[role] = targets
    return validate_profile({'version': 2, 'agents': enabled, 'skip_ai': skip_ai, 'roles': roles})


def candidate(agent, model, effort):
    return {'agent': agent, 'model': model, 'effort': effort}


def role_key(profile, role, review_focus):
    if role not in ROLES:
        raise SettingsError('Unknown role')
    if review_focus is None:
        return role
    if role != 'review' or review_focus not in REVIEW_FOCUSES:
        raise SettingsError('Use --review-focus only with --role review')
    if profile['version'] == 2 and review_focus != 'general':
        return 'review_hard'
    return 'review'


def blocked_pairs(enabled, blocked_models):
    pairs = set()
    for value in blocked_models:
        agent, separator, model = value.partition(':')
        model = family_name(agent, model)
        if not separator or agent not in enabled or model not in MODELS[agent]:
            raise SettingsError('Use an enabled agent:policy-model for --blocked-model')
        pairs.add((agent, model))
    return pairs


def review_tools(available, implementer, focus):
    if focus == 'correctness':
        preferred = 'claude'
    elif focus == 'boundaries':
        preferred = 'codex'
    elif implementer == 'claude':
        preferred = 'codex'
    elif implementer == 'codex' or focus == 'hard':
        preferred = 'claude'
    elif implementer == 'antigravity':
        preferred = None
    else:
        preferred = 'codex'
    if preferred in available:
        return [preferred], 'review_preference'
    reviewers = [tool for tool in available if tool in ('codex', 'claude')]
    if reviewers:
        return reviewers, 'review_pool'
    return available, 'remaining_reviewers'


def choose_tool(available, role, implementer, focus):
    """Choose between equally suitable tools only after exclusions."""
    if len(available) == 1:
        return available[0], 'only_eligible'
    if role == 'analysis' and 'antigravity' in available:
        return 'antigravity', 'analysis_preference'
    reason = 'equal_draw'
    if role == 'review':
        available, reason = review_tools(available, implementer, focus)
    if len(available) == 1:
        return available[0], reason
    return random.choice(available), 'equal_draw'


def select_route(profile, role, blocked_models=(), blocked_agents=(), *,
                 agent=None, implementer=None, review_focus=None):
    """Calculate a proposal. Never launch, probe accounts or change the saved policy."""
    enabled = profile['agents']
    if agent is not None and agent not in enabled:
        raise SettingsError('Requested agent is not enabled')
    # Historical context only. The user may have removed the tool since implementation.
    if implementer is not None and (role != 'review' or implementer not in AGENTS):
        raise SettingsError('Use a known --implementer only with --role review')
    if any(tool not in enabled for tool in blocked_agents):
        raise SettingsError('Blocked agent is not enabled')
    blocked = blocked_pairs(enabled, blocked_models)
    key = role_key(profile, role, review_focus)
    candidates = profile['roles'][key]
    result = {'role': role, 'target': None, 'launch_id_verified': False, 'launched': False}
    if role == 'review':
        result['review_focus'] = review_focus or 'general'
        result['implementer'] = implementer
        result['independent_session_required'] = True

    # v1 was a single ordered list, even for user-edited cross-tool alternatives.
    # v2 considers all primary candidates before any same-tool fallback.
    seen = set()
    eligible = {}
    for index, target in enumerate(candidates):
        tool = target['agent']
        fallback = tool in seen
        seen.add(tool)
        if agent is not None and agent != tool:
            continue
        if tool in blocked_agents or (tool, target['model']) in blocked:
            continue
        if profile['version'] == 1:
            result['selection_reason'] = 'legacy_order'
            return selected(result, target, index > 0)
        eligible.setdefault(tool, (target, fallback))

    if not eligible:
        result.update(action='wait', reason='No permitted available candidate')
        return result
    primary = [tool for tool, (_, alternative) in eligible.items() if not alternative]
    available = primary or list(eligible)
    chosen, reason = choose_tool(available, role, implementer, review_focus or 'general')
    result['selection_reason'] = reason
    target, alternative = eligible[chosen]
    return selected(result, target, alternative)


def selected(result, target, fallback):
    if result.get('implementer') is not None:
        result['same_tool_as_implementer'] = target['agent'] == result['implementer']
    result.update(target=target, fallback=fallback, handoff_required=fallback,
                  important_decisions_require_review=fallback)
    return result
