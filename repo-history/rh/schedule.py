"""Snapshot dates: every `step_weeks` weeks for the most recent `weekly_weeks` weeks, monthly (month ends) before
that, back to the month of the first commit; weekly_weeks = 0 keeps the weekly rhythm all the way back, no monthly part. Each date maps to the last commit on or before it (UTC)."""
import datetime as dt
from . import gitx

DAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']

def dates(first, to, weekly_weeks=52, week_day='sunday', step_weeks=1):
    """Oldest first. first/to are date objects."""
    wd = DAYS.index(week_day.lower())
    anchor = to - dt.timedelta(days=(to.weekday() - wd) % 7)     # latest week_day on or before `to`
    step = max(1, int(step_weeks or 1))
    if not weekly_weeks:   # the whole history at one rhythm, anchored on the latest week_day
        weekly, d = [], anchor
        while d >= first: weekly.append(d); d -= dt.timedelta(weeks=step)
        return sorted(weekly)
    weekly = [anchor - dt.timedelta(weeks=k) for k in range(0, weekly_weeks, step)]
    weekly = [d for d in weekly if d >= first]
    oldest_weekly = min(weekly) if weekly else to
    monthly = []
    m = dt.date(oldest_weekly.year, oldest_weekly.month, 1) - dt.timedelta(days=1)   # month end before the weekly run
    while m >= first:
        monthly.append(m)
        m = dt.date(m.year, m.month, 1) - dt.timedelta(days=1)
    out = sorted(set(weekly + monthly))
    if not out or out[0] > first:   # the first month's end may predate nothing; make sure the start is covered
        fm_end = (dt.date(first.year, first.month, 28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
        if fm_end < (out[0] if out else to + dt.timedelta(days=1)): out.insert(0, fm_end)
    return out

def plan(repo, ref, cfg, d_from=None, d_to=None):
    """[(date, commit)] oldest first; dates with no commit yet are dropped."""
    first = dt.date.fromisoformat(cfg['start'] or gitx.first_commit_date(repo, ref))
    to = dt.date.fromisoformat(d_to) if d_to else dt.datetime.now(dt.timezone.utc).date()
    out = []
    for d in dates(first, to, cfg['weekly_weeks'], cfg['week_day'], cfg.get('step_weeks', 1)):
        if d_from and d.isoformat() < d_from: continue
        r = next((o['ref'] for o in cfg.get('ref_until') or [] if d.isoformat() <= str(o['until'])), ref)
        c = gitx.commit_at(repo, r, d.isoformat(), cfg['first_parent'])
        if c: out.append((d.isoformat(), c))
    return out
