#!/usr/bin/env python3
"""Delete superseded workflow artifacts so the repository stays under its storage quota.

Keeps the artifacts of the newest workflow run on `main` and on the head branch of every open
pull request, plus the review slide shows (review-*.html) of older runs of open pull requests, which
the PR comment's history links; deletes all other unexpired artifacts (merged or closed pull requests, superseded
commits). Every deleted artifact can be rebuilt by re-running CI on its commit.

Environment: GITHUB_TOKEN (needs `actions: write`), GITHUB_REPOSITORY (owner/name).
Usage: prune_artifacts.py [--dry-run]
"""
import collections
import json
import os
import sys
import urllib.request

API = 'https://api.github.com/repos/' + os.environ['GITHUB_REPOSITORY']
HEADERS = {'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'],
           'Accept': 'application/vnd.github+json'}


def call(url, method='GET'):
    req = urllib.request.Request(url, headers=HEADERS, method=method)
    with urllib.request.urlopen(req) as r:
        body = r.read()
        return json.loads(body) if body else None


def paged(url, key):
    page, out = 1, []
    while True:
        batch = call(f'{url}{"&" if "?" in url else "?"}per_page=100&page={page}')
        items = batch[key] if key else batch
        out += items
        if len(items) < 100:
            return out
        page += 1


artifacts = [a for a in paged(f'{API}/actions/artifacts', 'artifacts') if not a['expired']]
keep_branches = {'main'} | {p['head']['ref'] for p in paged(f'{API}/pulls?state=open', None)}

by_branch = collections.defaultdict(list)
for a in artifacts:
    by_branch[(a.get('workflow_run') or {}).get('head_branch')].append(a)

delete = []
for branch, items in by_branch.items():
    if branch in keep_branches:
        newest = max((a.get('workflow_run') or {}).get('id', 0) for a in items)
        # Older runs' review slide shows stay (until they expire after 7 days): the PR comment's
        # history of slide shows links them. Everything else of an older run goes.
        delete += [a for a in items if (a.get('workflow_run') or {}).get('id') != newest
                   and not (branch != 'main' and a['name'].startswith('review-') and a['name'].endswith('.html'))]
    else:
        delete += items

size = sum(a['size_in_bytes'] for a in delete) / 1e6
print(f'{len(artifacts)} live artifacts; deleting {len(delete)} ({size:.1f} MB)')
if '--dry-run' not in sys.argv:
    for a in delete:
        call(f"{API}/actions/artifacts/{a['id']}", method='DELETE')
    print('done')
