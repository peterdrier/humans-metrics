#!/usr/bin/env python3
"""Measure production line survival and hidden coupling at the stored Reforge commits."""
from datetime import timedelta
import json

import coupling
import survival
from snapshot_windows import COMMIT, WINDOWS, ancestry_error, baseline, collect

VERSION = 1


def snapshot(out, day):
    record = json.loads((out / 'reforge' / f'{day}.json').read_bytes())
    if record.get('date') != str(day) or not COMMIT.fullmatch(record.get('commit') or ''):
        raise ValueError(f'Invalid Reforge snapshot identity for {day}')
    return record


def graph_available(head):
    if not isinstance(head.get('edges'), list) or not head.get('rows') or head.get('surface_error'):
        return False
    return not any(row.get('clean') is False or row.get('loadFailures') or
                   row.get('compileErrors') or row.get('unresolvedRefs') for row in head['rows'])


def window(repo, out, dates, day, head, days, settings):
    cohort_day = baseline(dates, day - timedelta(days=days))
    if not cohort_day:
        return {'reason': 'No snapshot near the start of this window.'}
    cohort = snapshot(out, cohort_day)
    error = ancestry_error(repo, cohort_day, cohort['commit'], head['commit'])
    if error:
        return {'reason': error}

    # Co-change uses the history since the cohort was recorded. Its direct-edge
    # exclusions must come from the same commit at which we report the pairs.
    if graph_available(head):
        pairs = coupling.measure(repo, cohort['commit'], head['commit'], head['edges'], settings)
    else:
        pairs = {'reason': 'No complete dependency graph for this snapshot.'}

    # Follow the net additions from the week leading up to the cohort snapshot.
    # An immature cohort should never appear as having zero surviving lines.
    start_day = baseline(dates, cohort_day - timedelta(days=7))
    retention = {'reason': 'No earlier snapshot to identify the added lines.'}
    if start_day:
        start = snapshot(out, start_day)
        error = ancestry_error(repo, start_day, start['commit'], cohort['commit'])
        if error:
            retention = {'reason': error}
        else:
            retention = dict(fromDate=str(start_day), fromCommit=start['commit'],
                             **survival.measure(repo, start['commit'], cohort['commit'], head['commit'], settings))
    return dict(baseDate=str(cohort_day), baseCommit=cohort['commit'], ageDays=(day - cohort_day).days,
                survival=retention, coupling=pairs)


def measure_day(repo, out, dates, day, settings):
    head = snapshot(out, day)
    windows = {str(n): window(repo, out, dates, day, head, n, settings) for n in WINDOWS}
    return dict(date=str(day), commit=head['commit'], collector_version=VERSION,
                reforge_version=head.get('reforge_version'), config_hash=head.get('config_hash'),
                windows=windows)


if __name__ == '__main__':
    collect(__doc__, 'reforge', 'evolution', measure_day)
