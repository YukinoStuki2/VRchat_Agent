"""Acceptance ledger independent of fixture discovery and of package-generated metadata."""
import json
from pathlib import Path
import re

MANIFEST = Path(__file__).resolve().parent/'ci-support/required-g2-cases.json'
CONTRACT = json.loads(MANIFEST.read_bytes())
GROUPS = {'windows-prior': ('preflight', 'owner-order', 'owner-start', 'tls'),
          'windows-editor': ('editor-diagnostics',), 'producer-owner': ('owner-diagnostics',),
          'producer-g2': ('g2-diagnostics',)}

def require(condition, reason):
    if not condition: raise ValueError(reason)

def check_assets(observed):
    require(observed == CONTRACT['assets'], 'not the frozen G2 asset pair')

def check_ids(suite, actual):
    expected = CONTRACT['suites'][suite]
    require(expected and len(set(expected)) == len(expected) and sorted(actual) == sorted(expected),
            f'{suite} case inventory mismatch: expected {expected}, observed {actual}')
    return actual

def check_group(group, suites):
    require(sorted(name for names in GROUPS.values() for name in names) == sorted(CONTRACT['suites']),
            'schedule does not cover every contracted suite exactly once')
    require(list(suites) == list(GROUPS[group]), 'missing or unexpected required suite')
    for name, ids in suites.items(): check_ids(name, ids)

def identity(group, env, platform):
    job = group.split('-')[0]
    expected = ('windows','Windows','win32') if job == 'windows' else ('producer','Linux','linux')
    require(env.get('GITHUB_ACTIONS') == 'true' and
            (env.get('GITHUB_JOB'),env.get('RUNNER_OS'),platform) == expected, 'wrong job or platform')
    result = {'sha':env.get('GITHUB_SHA',''), 'run_id':env.get('GITHUB_RUN_ID',''),
              'run_attempt':env.get('GITHUB_RUN_ATTEMPT','')}
    require(re.fullmatch('[0-9a-f]{40}',result['sha']) and
            all(re.fullmatch('[1-9][0-9]*',result[k]) for k in ('run_id','run_attempt')), 'missing run identity')
    return result

def read_cases(suite, text):
    require(not re.search(r'^(?:SKIP(?:PED)?|FAIL(?:ED)?|ERROR)\b', text, re.I | re.M),
            'non-passing fixture result: '+suite)
    if suite in ('preflight','owner-diagnostics'):
        rows = re.findall(r'^test_\w+ \(__main__\.(\w+\.test_\w+)\) \.\.\. ok$', text, re.M)
        require(re.findall(r'^Ran (\d+) tests? in ',text,re.M) == [str(len(rows))] and
                text.rstrip().endswith('\nOK') and not re.search(r'\.\.\. (skipped|expected failure|unexpected success)',text),
                'incomplete unittest run: '+suite)
    elif suite == 'owner-order':
        rows = [row['case_id'] for row in json.loads(text)]
    else:
        rows = re.findall(r'^PASS (\S+)$',text,re.M)
        if suite == 'owner-start':
            # The .7 wrapper prints the actual child stdout once in a group and then echoes it.
            sections = text.split('::group::owner-start test stdout\n')
            require(len(sections) == 2, 'missing owner-start child stdout')
            child, separator, echo = sections[1].partition('::endgroup::\n')
            child_ids = re.findall(r'^PASS (\S+)$',child,re.M)
            require(separator and rows == child_ids*2 and echo.splitlines() == ['PASS '+c for c in child_ids],
                    'owner-start child/echo mismatch')
            rows = child_ids
    return check_ids(suite,rows)
