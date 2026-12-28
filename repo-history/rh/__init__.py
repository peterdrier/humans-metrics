"""repo-history: snapshot metrics over a git repo's whole life. See ../README.md."""
# Each producer has its own record version: bump one when that producer's record shape or meaning changes, and only
# that producer's records are recomputed. Records written before the split carry `version: 4`, the old shared
# number, so every producer's counter starts from 4: a producer still at 4 treats those records as current.
VERSIONS = {'files': 5, 'churn': 5, 'roslyn': 6, 'coverage': 1}
VERSION = 4   # the old shared number; kept in run.json for reference

def current(rec, producer):
    """True when rec was written by this producer's current version."""
    return bool(rec) and rec.get('version') == VERSIONS[producer]
