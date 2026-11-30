"""Negative controls for incomplete but exit-zero CI results."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ci_inventory as ci

class LedgerTests(unittest.TestCase):
    def test_missing_duplicate_unknown_zero(self):
        cases = ci.CONTRACT['suites']['tls']
        for actual in (cases[:-1], cases + cases[:1], cases[:-1] + ['unknown'], []):
            with self.subTest(actual=actual), self.assertRaises(ValueError):
                ci.check_ids('tls', actual)

    def test_extra_skip_among_successes(self):
        text = '\n'.join('PASS '+c for c in ci.CONTRACT['suites']['tls']) + '\nSKIP extra'
        with self.assertRaises(ValueError): ci.read_cases('tls', text)

    def test_unittest_skip_zero_or_missing(self):
        for text in ('Ran 0 tests in 0s\n\nOK', 'test_positive (__main__.LaunchAdmission.test_positive) ... skipped',
                     'Ran 7 tests in 0s\n\nOK (skipped=1)'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                ci.read_cases('preflight', text)

    def test_missing_suite(self):
        with self.assertRaises(ValueError): ci.check_group('windows-prior', {'tls': ci.CONTRACT['suites']['tls']})

    def test_wrong_platform_and_missing_run_identity(self):
        env = dict(GITHUB_ACTIONS='true', GITHUB_JOB='windows', GITHUB_SHA='f'*40,
                   GITHUB_RUN_ID='123', GITHUB_RUN_ATTEMPT='1', RUNNER_OS='Windows')
        self.assertEqual(ci.identity('windows-editor', env, 'win32')['run_id'], '123')
        for key, value in [('GITHUB_RUN_ID',''), ('GITHUB_RUN_ATTEMPT','0'), ('GITHUB_SHA','bad'),
                           ('RUNNER_OS','Linux'), ('GITHUB_JOB','producer')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                ci.identity('windows-editor', dict(env, **{key:value}), 'win32')
        with self.assertRaises(ValueError): ci.identity('windows-editor', env, 'linux')

    def test_frozen_g3_only_and_required_r1_replays(self):
        ci.check_assets({'zip': 'e97a1944b4c4263c352a777772cfad4308dbaae8f79c5916573a522322e64cbb', 'entry': 'ae8c106e072e86f53a33da7e69ce644df43ae76ef09a31f617da4e1075bae66e'})
        with self.assertRaises(ValueError): ci.check_assets({'zip': 'c0da92a93130fbc4b1f3815e9788074cb0a291b6f5615152215061b9a0880e2a', 'entry': 'b0b34ab2f24e7afc8eb8f5953435007b6eb02b06ca7a5fc7b23abe67386800c4'})
        for case in ('R1-exit17', 'R1-exit0', 'R1-stop', 'R1-prior'):
            self.assertIn(case, ci.CONTRACT['suites']['g2-diagnostics'])
            self.assertEqual(ci.CONTRACT['replay_sources'][case], 'G3')

    def test_wrong_generation_either_asset(self):
        good = ci.CONTRACT['assets']
        for key in ('entry','zip'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                ci.check_assets(dict(good, **{key:'0'*64}))

if __name__ == '__main__': unittest.main(verbosity=2)
