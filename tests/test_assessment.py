from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import assessment
import manage


class AssessmentTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.profile = manage.profile_path(self.home)
        self.profile.parent.mkdir(parents=True)
        self.profile.write_text(json.dumps(manage.make_profile(['claude'])))
        self.response = {'agent': 'claude', 'origin': 'probe', 'fetchedAt': 1,
                         'models': [{'id': 'example-a', 'efforts': [{'value': 'high'}]},
                                    {'id': 'example-b', 'efforts': []}],
                         'other': 'do-not-print'}
        self.record = self.profile.parent / 'assessments/implementation.json'

    def check(self, role='implementation', focus=None, confirm=None):
        probe = subprocess.CompletedProcess([], 0, json.dumps({'result': self.response}))
        with patch('assessment.subprocess.run', return_value=probe) as run, patch('builtins.print') as output:
            manage.assess(self.home, role, focus, confirm)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0][1:], ['agent', 'models', '--agent', 'claude', '--json'])
        text = output.call_args.args[0]
        self.assertNotIn('do-not-print', text)
        return json.loads(text)

    def test_only_explicit_confirmation_records_an_evaluation(self):
        before = self.profile.read_bytes()
        report = self.check()
        self.assertEqual(report['reason'], 'missing')
        self.assertTrue(report['reassessment_due'])
        self.assertFalse(self.record.parent.exists())
        self.check(confirm=report['fingerprint'])
        self.assertEqual(set(json.loads(self.record.read_text())), {'fingerprint', 'checked_at'})
        self.response['models'].reverse()
        self.response['fetchedAt'] = 100
        self.assertEqual(self.check()['reason'], 'current')
        self.assertFalse(self.check()['reassessment_due'])
        self.assertTrue(self.check('coordinator')['reassessment_due'])
        self.assertTrue(self.check('design')['reassessment_due'])
        self.assertEqual(before, self.profile.read_bytes())

    def test_new_models_efforts_and_profile_changes_invalidate_confirmation(self):
        token = self.check()['fingerprint']
        self.check(confirm=token)
        old = self.record.read_bytes()
        self.response['models'][0]['efforts'].append({'value': 'medium'})
        self.assertEqual(self.check()['reason'], 'changed')
        self.response['models'][0]['efforts'].pop()
        self.response['models'][0]['id'] = 'example-new'
        with self.assertRaises(manage.SettingsError):
            self.check(confirm=token)
        self.response['models'][0]['id'] = 'example-a'
        profile = json.loads(self.profile.read_text())
        profile['roles']['implementation'][0]['effort'] = 'high'
        self.profile.write_text(json.dumps(profile))
        self.assertEqual(self.check()['reason'], 'changed')
        self.assertEqual(old, self.record.read_bytes())

    def test_expiry_and_bad_records(self):
        now = datetime.now(timezone.utc)
        self.record.parent.mkdir()
        for days, expected in [(6, 'current'), (7, 'expired'), (-1, 'invalid')]:
            stamp = (now - timedelta(days=days)).isoformat()
            self.record.write_text(json.dumps({'checked_at': stamp, 'fingerprint': 'token'}))
            self.assertEqual(assessment.evaluation_reason(self.record, 'token', now), expected)
        self.record.write_text('invalid')
        self.assertEqual(self.check()['reason'], 'invalid')

    def test_review_decisions_are_separate(self):
        token = self.check('review', 'boundaries')['fingerprint']
        self.check('review', 'boundaries', token)
        self.assertTrue(self.check('review', 'correctness')['reassessment_due'])
        self.assertTrue(self.check('review')['reassessment_due'])

    def test_policy_version_changes_identity_even_with_identical_candidates(self):
        token = self.check()['fingerprint']
        self.check(confirm=token)
        profile = json.loads(self.profile.read_text())
        del profile['roles']['review_hard']
        profile['version'] = 1
        self.profile.write_text(json.dumps(profile))
        self.assertEqual(self.check()['reason'], 'changed')
        with self.assertRaises(manage.SettingsError):
            self.check(confirm=token)

    def test_partial_probe_reports_remaining_tools_and_never_confirms(self):
        profile = manage.make_profile(['claude', 'codex', 'antigravity'], 'claude')
        self.profile.write_text(json.dumps(profile))
        catalog = {'models': {'example-a': ['high']}}
        with patch('assessment.catalog_for', return_value=catalog), patch('builtins.print') as output:
            manage.assess(self.home, 'implementation', None, None)
            token = json.loads(output.call_args.args[0])['fingerprint']
            manage.assess(self.home, 'implementation', None, token)
        before = self.record.read_bytes()

        def probe(tool):
            if tool == 'claude':
                raise manage.SettingsError('private provider error')
            return catalog

        for confirm in (None, token):
            with patch('assessment.catalog_for', side_effect=probe), patch('builtins.print') as output:
                with self.assertRaises(manage.SettingsError):
                    manage.assess(self.home, 'implementation', None, confirm)
            report = json.loads(output.call_args.args[0])
            self.assertEqual(report['reason'], 'partial')
            self.assertNotIn('fingerprint', report)
            self.assertEqual(report['failed_agents'], ['claude'])
            self.assertEqual(set(report['catalogs']), {'antigravity', 'codex'})
            self.assertEqual(before, self.record.read_bytes())

    def test_bad_or_missing_catalog_preserves_prior_confirmation(self):
        token = self.check()['fingerprint']
        self.check(confirm=token)
        old = self.record.read_bytes()
        for bad in [None, {}, {'agent': 'codex', 'models': []},
                    {'agent': 'claude', 'models': [{'id': 'example-a', 'efforts': None}]}]:
            self.response = bad
            with self.assertRaises(manage.SettingsError):
                self.check(confirm=token)
        with patch('assessment.subprocess.run', side_effect=FileNotFoundError), patch('builtins.print') as output:
            with self.assertRaises(manage.SettingsError):
                manage.assess(self.home, 'implementation', None, token)
        self.assertEqual(json.loads(output.call_args.args[0])['reason'], 'unavailable')
        self.assertEqual(self.record.read_bytes(), old)

    def test_symlinked_evaluation_directory_is_refused(self):
        (self.profile.parent / 'assessments').symlink_to(self.home)
        with self.assertRaises(manage.SettingsError):
            self.check()
