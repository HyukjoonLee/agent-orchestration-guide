import itertools
from pathlib import Path
import json
import unittest
from unittest.mock import patch

from routing import AGENTS, ROLES, SettingsError, make_profile, select_route, validate_profile


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.profile = make_profile(AGENTS, 'codex')

    def test_every_nonempty_selection_stays_within_approved_roles(self):
        for count in range(1, len(AGENTS) + 1):
            for tools in itertools.combinations(AGENTS, count):
                for coordinator in tools:
                    profile = make_profile(tools, coordinator)
                    for role in ROLES:
                        with self.subTest(tools=tools, coordinator=coordinator, role=role):
                            result = select_route(profile, role)
                            self.assertIn(result['target'], profile['roles'][role])
                            self.assertIn(result['target']['agent'], tools)
                            self.assertFalse(result['fallback'])
                            self.assertFalse(result['launched'])
                            if role == 'coordinator':
                                self.assertEqual(result['target']['agent'], coordinator)
                            exhausted = select_route(profile, role, blocked_agents=tools)
                            self.assertEqual(exhausted['action'], 'wait')

    def test_one_tool_handles_both_review_perspectives_without_drawing(self):
        with patch('routing.random.choice') as draw:
            for agent in AGENTS:
                profile = make_profile([agent])
                for focus in ('general', 'hard', 'correctness', 'boundaries'):
                    result = select_route(profile, 'review', review_focus=focus, implementer=agent)
                    self.assertEqual(result['target']['agent'], agent)
                    self.assertEqual(result['review_focus'], focus)
                    self.assertTrue(result['independent_session_required'])
            draw.assert_not_called()

    def test_draw_contains_each_eligible_tool_once_without_weighting_fallbacks(self):
        profile = make_profile(AGENTS, 'codex', allow_fallback=True)
        for role in ('implementation', 'design'):
            with patch('routing.random.choice', return_value='antigravity') as draw:
                result = select_route(profile, role)
                draw.assert_called_once_with(list(AGENTS))
                self.assertEqual(result['target']['agent'], 'antigravity')
                self.assertFalse(result['handoff_required'])
        with patch('routing.random.choice', return_value='claude') as draw:
            select_route(profile, 'design', blocked_models=['codex:astra'])
            draw.assert_called_once_with(['claude', 'antigravity'])

    def test_one_remaining_tool_and_same_tool_fallback(self):
        profile = make_profile(AGENTS, 'codex', allow_fallback=True)
        with patch('routing.random.choice') as draw:
            result = select_route(profile, 'implementation', blocked_agents=['codex', 'claude'])
            self.assertEqual(result['target']['model'], 'helium')
            result = select_route(profile, 'design', agent='codex', blocked_models=['codex:astra'])
            self.assertTrue(result['fallback'])
            self.assertEqual(result['target']['model'], 'sol')
            result = select_route(profile, 'design', agent='codex', blocked_agents=['codex'])
            self.assertIsNone(result['target'])
            draw.assert_not_called()

    def test_review_uses_implementer_and_risk(self):
        for tool, focus, model in [('codex', 'general', 'sonnet'), ('codex', 'hard', 'opus'),
                                   ('claude', 'general', 'sol'), ('claude', 'hard', 'sol'),
                                   ('antigravity', 'hard', 'opus'), ('claude', 'correctness', 'opus'),
                                   ('codex', 'boundaries', 'sol')]:
            with self.subTest(tool=tool, focus=focus):
                result = select_route(self.profile, 'review', implementer=tool, review_focus=focus)
                self.assertEqual(result['target']['model'], model)
        with patch('routing.random.choice', return_value='codex') as draw:
            select_route(self.profile, 'review', implementer='antigravity')
            draw.assert_called_once_with(['codex', 'claude'])
        result = select_route(self.profile, 'review', implementer='codex', review_focus='hard',
                              blocked_agents=['claude'])
        self.assertEqual(result['target']['model'], 'sol')

    def test_follows_user_edited_roles_without_adding_missing_tools(self):
        self.profile['roles']['design'] = [{'agent': 'antigravity', 'model': 'carbon', 'effort': 'high'}]
        validate_profile(self.profile)
        before = json.dumps(self.profile)
        result = select_route(self.profile, 'design')
        self.assertEqual(result['target']['model'], 'carbon')
        self.assertIsNone(select_route(self.profile, 'design', agent='claude')['target'])
        self.assertEqual(json.dumps(self.profile), before)

    def test_invalid_role_options_do_not_expand_scope(self):
        profile = make_profile(['claude'])
        for options in [{'agent': 'codex'}, {'implementer': 'claude'}, {'review_focus': 'hard'}]:
            with self.assertRaises(SettingsError):
                select_route(profile, 'implementation', **options)
        with self.assertRaises(SettingsError):
            select_route(profile, 'review', implementer='unknown')
        self.profile['roles']['coordinator'].append(self.profile['roles']['design'][1])
        with self.assertRaises(SettingsError):
            validate_profile(self.profile)

    def test_previous_implementer_is_context_only(self):
        profile = make_profile(['claude'])
        result = select_route(profile, 'review', implementer='codex')
        self.assertEqual(result['target']['agent'], 'claude')
        self.assertFalse(result['same_tool_as_implementer'])
        result = select_route(profile, 'review', implementer='codex', blocked_agents=['claude'])
        self.assertIsNone(result['target'])

    def test_same_tool_review_explains_preference_and_allows_explicit_override(self):
        for tool in ('codex', 'claude'):
            profile = make_profile([tool, 'antigravity'], tool)
            result = select_route(profile, 'review', implementer=tool)
            self.assertEqual(result['selection_reason'], 'review_pool')
            self.assertTrue(result['same_tool_as_implementer'])
            self.assertTrue(result['independent_session_required'])
            result = select_route(profile, 'review', implementer=tool, agent='antigravity')
            self.assertEqual(result['target']['agent'], 'antigravity')
            self.assertFalse(result['same_tool_as_implementer'])

    def test_analysis_prefers_helium_and_allows_an_explicit_choice(self):
        self.assertEqual(select_route(self.profile, 'analysis')['target']['model'], 'helium')
        result = select_route(self.profile, 'analysis', agent='claude')
        self.assertEqual(result['target'], {'agent': 'claude', 'model': 'opus', 'effort': 'medium'})

    def test_installed_skill_table_matches_each_generated_profile(self):
        root = Path(__file__).resolve().parents[1]
        guide = root / 'skills/agent-team-guide/references/runtime-profile.md'
        rows = {}
        for line in guide.read_text().splitlines():
            if line.startswith('| '):
                role, *values = [cell.strip().lower() for cell in line.strip('|').split('|')]
                rows[role] = values
        for column, agent in enumerate(AGENTS):
            profile = make_profile([agent])
            for role, targets in profile['roles'].items():
                target = targets[0]
                self.assertEqual(rows[role][column], target['model'] + ' ' + target['effort'])

    def test_old_profile_cannot_gain_new_model_families_on_update(self):
        profile = make_profile(['antigravity'])
        profile['version'] = 1
        del profile['roles']['review_hard']
        for targets in profile['roles'].values():
            targets[0]['model'] = 'hydrogen'
        validate_profile(profile)
        profile['roles']['implementation'][0]['model'] = 'helium'
        with self.assertRaises(SettingsError):
            validate_profile(profile)
