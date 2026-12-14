"""Rebuild the iWave Global YouTube report (index.html) with fresh data.

Two ways to run it:

  1. Automatically (GitHub Actions) - pulls the last REPORT_DAYS days straight from
     the YouTube Analytics API and the YouTube Data API. Needs three secrets:
     YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN (see README.md).

         python scripts/update.py

  2. From a YouTube Studio export (.xlsx with the sheets "Table data" and "Totals",
     or a folder with "Table data.csv" and "Totals.csv"):

         python scripts/update.py --from-export "Untitled spreadsheet.xlsx"

The page itself (charts, filters, layout) lives in template.html; this script only
fills in the numbers and the dates.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
MONTH_LONG = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
              'September', 'October', 'November', 'December']


# ----------------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------------
def num(x):
    if x is None:
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if f != f else f  # NaN -> None


def hms(seconds):
    if seconds is None:
        return '—'
    s = int(round(seconds))
    return f'{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}'


def studio_date(d):
    """2026-02-25 -> 'Feb 25, 2026' (the format YouTube Studio exports use)."""
    return f'{MON[d.month - 1]} {d.day}, {d.year}'


def iso_duration_seconds(s):
    m = re.fullmatch(r'P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?', s or '')
    if not m:
        return None
    d, h, mi, se = (int(g or 0) for g in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


# ----------------------------------------------------------------------------------
# Build the data object the page reads (same shape for both sources)
# ----------------------------------------------------------------------------------
def build_data(daily, videos, tot, start, end):
    """daily: list of (YYYY-MM-DD, engaged_views); videos: list of dicts; tot: dict."""
    daily = sorted(daily)
    vals = [v for _, v in daily]
    rows = []
    for i, (d, v) in enumerate(daily):
        avg = round(sum(vals[i - 6:i + 1]) / 7, 1) if i >= 6 else None
        rows.append([d, int(v), avg])

    months, prev = [], None
    for k in sorted({d[:7] for d, _ in daily}):
        g = [v for d, v in daily if d.startswith(k)]
        pd_ = round(sum(g) / len(g), 1)
        months.append({'k': k, 'm': MON[int(k[5:]) - 1], 'ev': int(sum(g)), 'days': len(g), 'pd': pd_,
                       'ch': None if prev in (None, 0) else round((pd_ / prev - 1) * 100, 1)})
        prev = pd_

    start_d = dt.date.fromisoformat(start)
    for v in videos:
        v['n'] = bool(v.get('_pub') and v['_pub'] >= start_d)
        v.pop('_pub', None)
    videos.sort(key=lambda v: -(v.get('ev') or 0))

    te = tot['ev'] or 0
    evs = sorted((v.get('ev') or 0 for v in videos), reverse=True)
    new = [v for v in videos if v['n']]
    return {
        'tot': tot,
        'daily': rows,
        'months': months,
        'vids': videos,
        'perday': round(te / len(daily), 1) if daily else 0,
        'top3': round(sum(evs[:3]) / te * 100, 1) if te else 0,
        'newn': len(new),
        'newsh': round(sum(v.get('ev') or 0 for v in new) / te * 100, 1) if te else 0,
        'period': {'start': start, 'end': end, 'days': len(daily)},
    }


def video_row(vid, title, pub, duration, ev, views, wt_hours, apv, subs, im=None, ctr=None):
    return {
        't': title, 'p': studio_date(pub) if pub else '', 'ts': int(dt.datetime(pub.year, pub.month, pub.day).timestamp()) if pub else 0,
        'ev': ev, 'v': views, 'wt': wt_hours, 'apv': apv, 'im': im, 'ctr': ctr, 's': subs,
        'du': duration, 'y': pub.year if pub else None, 'mo': pub.month if pub else None, '_pub': pub, 'id': vid,
    }


# ----------------------------------------------------------------------------------
# Source 1: YouTube APIs
# ----------------------------------------------------------------------------------
def from_api(days, lag):
    import requests

    for k in ('YT_CLIENT_ID', 'YT_CLIENT_SECRET', 'YT_REFRESH_TOKEN'):
        if not os.environ.get(k):
            sys.exit(f'Missing {k}. Add it under Settings -> Secrets and variables -> Actions (see README.md).')

    r = requests.post('https://oauth2.googleapis.com/token', timeout=30, data={
        'client_id': os.environ['YT_CLIENT_ID'], 'client_secret': os.environ['YT_CLIENT_SECRET'],
        'refresh_token': os.environ['YT_REFRESH_TOKEN'], 'grant_type': 'refresh_token'})
    if r.status_code != 200:
        sys.exit(f'Could not get an access token from Google ({r.status_code}): {r.text[:300]}\n'
                 'If the refresh token expired, make a new one (README step 4) and update YT_REFRESH_TOKEN.')
    H = {'Authorization': 'Bearer ' + r.json()['access_token']}

    end = dt.date.today() - dt.timedelta(days=lag)
    start = end - dt.timedelta(days=days - 1)
    S, E = start.isoformat(), end.isoformat()

    def report(metrics, dimensions=None, sort=None, max_results=None, start_index=None):
        p = {'ids': 'channel==MINE', 'startDate': S, 'endDate': E, 'metrics': ','.join(metrics)}
        if dimensions: p['dimensions'] = dimensions
        if sort: p['sort'] = sort
        if max_results: p['maxResults'] = max_results
        if start_index: p['startIndex'] = start_index
        resp = requests.get('https://youtubeanalytics.googleapis.com/v2/reports', params=p, headers=H, timeout=60)
        if resp.status_code != 200:
            sys.exit(f'YouTube Analytics API error {resp.status_code} for {metrics} / {dimensions}: {resp.text[:500]}')
        j = resp.json()
        cols = [h['name'] for h in j.get('columnHeaders', [])]
        return [dict(zip(cols, row)) for row in (j.get('rows') or [])]

    M = ['engagedViews', 'views', 'estimatedMinutesWatched', 'averageViewDuration',
         'averageViewPercentage', 'subscribersGained', 'subscribersLost']

    t = report(M)
    t = t[0] if t else {k: 0 for k in M}
    tot = {
        'ev': num(t['engagedViews']), 'v': num(t['views']),
        'wt': round((num(t['estimatedMinutesWatched']) or 0) / 60, 4),
        's': (num(t['subscribersGained']) or 0) - (num(t['subscribersLost']) or 0),
        'im': None, 'ctr': None,  # thumbnail impressions/CTR are not in the Analytics API
        'avd': hms(num(t['averageViewDuration'])), 'apv': num(t['averageViewPercentage']),
        'nv': None, 'rv': None, 'uv': None, 'ret': None, 'cv': None,
    }

    daily = [(row['day'], num(row['engagedViews']) or 0) for row in report(['engagedViews'], 'day', 'day')]

    rows, idx = [], 1
    while True:  # top-videos report: 200 rows a page
        page = report(M, 'video', '-views', 200, idx)
        rows += page
        if len(page) < 200 or idx > 1000:
            break
        idx += 200

    meta = {}
    ids = [row['video'] for row in rows]
    for i in range(0, len(ids), 50):
        resp = requests.get('https://www.googleapis.com/youtube/v3/videos', headers=H, timeout=60, params={
            'part': 'snippet,contentDetails', 'id': ','.join(ids[i:i + 50]), 'maxResults': 50})
        if resp.status_code != 200:
            sys.exit(f'YouTube Data API error {resp.status_code}: {resp.text[:500]}')
        for it in resp.json().get('items', []):
            meta[it['id']] = it

    videos = []
    for row in rows:
        it = meta.get(row['video'], {})
        sn = it.get('snippet', {})
        pub = dt.date.fromisoformat(sn['publishedAt'][:10]) if sn.get('publishedAt') else None
        videos.append(video_row(
            row['video'], sn.get('title', row['video']), pub,
            iso_duration_seconds(it.get('contentDetails', {}).get('duration')),
            num(row['engagedViews']), num(row['views']),
            round((num(row['estimatedMinutesWatched']) or 0) / 60, 4), num(row['averageViewPercentage']),
            (num(row['subscribersGained']) or 0) - (num(row['subscribersLost']) or 0)))

    return build_data(daily, videos, tot, S, E)


# ----------------------------------------------------------------------------------
# Source 2: a YouTube Studio export
# ----------------------------------------------------------------------------------
def from_export(path):
    import pandas as pd

    p = Path(path)
    if p.is_dir():
        table, totals = pd.read_csv(p / 'Table data.csv'), pd.read_csv(p / 'Totals.csv')
    else:
        table, totals = pd.read_excel(p, 'Table data'), pd.read_excel(p, 'Totals')

    totals['Date'] = pd.to_datetime(totals['Date']).dt.strftime('%Y-%m-%d')
    daily = [(r.Date, num(r['Engaged views']) or 0) for _, r in totals.iterrows()]
    t = table.iloc[0]
    if str(t['Content']) != 'Total':
        sys.exit('The first row of "Table data" should be the Total row.')
    g = lambda col: num(t[col]) if col in table.columns else None
    tot = {'ev': g('Engaged views'), 'v': g('Views'), 'wt': g('Watch time (hours)'), 's': g('Subscribers'),
           'im': g('Thumbnail impressions'), 'ctr': g('Thumbnail click-through rate (%)'),
           'avd': str(t['Average view duration']), 'apv': g('Average percentage viewed (%)'),
           'nv': g('New viewers'), 'rv': g('Regular viewers'), 'uv': g('Unique viewers'),
           'ret': g('Returning viewers'), 'cv': g('Casual viewers')}

    videos = []
    for _, r in table.iloc[1:].iterrows():
        pub = pd.to_datetime(r['Video publish time'], errors='coerce')
        pub = None if pd.isna(pub) else pub.date()
        videos.append(video_row(r['Content'], r['Video title'], pub, None if pd.isna(r['Duration']) else int(r['Duration']),
                                num(r['Engaged views']), num(r['Views']), num(r['Watch time (hours)']),
                                num(r['Average percentage viewed (%)']), num(r['Subscribers']),
                                num(r.get('Thumbnail impressions')), num(r.get('Thumbnail click-through rate (%)'))))
    return build_data(daily, videos, tot, min(d for d, _ in daily), max(d for d, _ in daily))


# ----------------------------------------------------------------------------------
# Write index.html and data.json
# ----------------------------------------------------------------------------------
def write_page(D, prepared, source):
    s, e = dt.date.fromisoformat(D['period']['start']), dt.date.fromisoformat(D['period']['end'])
    short = (f'{s.day} {MON[s.month - 1]} – {e.day} {MON[e.month - 1]} {e.year}' if s.year == e.year
             else f'{s.day} {MON[s.month - 1]} {s.year} – {e.day} {MON[e.month - 1]} {e.year}')
    tokens = {
        '%%PERIOD_SHORT%%': short,
        '%%PERIOD_LONG%%': f'{s.day} {MONTH_LONG[s.month - 1]} {s.year} to {e.day} {MONTH_LONG[e.month - 1]} {e.year}',
        '%%PERIOD_FROM_TO%%': f'{s.day} {MON[s.month - 1]} {s.year} to {e.day} {MON[e.month - 1]} {e.year}',
        '%%START_SHORT%%': f'{s.day} {MON[s.month - 1]} {s.year}',
        '%%PREPARED%%': f'{prepared.day} {MON[prepared.month - 1]} {prepared.year}',
        '%%DAYS%%': str(D['period']['days']),
        '%%SOURCE%%': source,
    }
    for v in D['vids']:
        v.pop('id', None)
    html = (ROOT / 'template.html').read_text(encoding='utf-8')
    for k, v in tokens.items():
        html = html.replace(k, v)
    data = json.dumps(D, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    html = html.replace('%%DATA%%', data)
    (ROOT / 'index.html').write_text(html, encoding='utf-8')
    (ROOT / 'data.json').write_text(json.dumps(D, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'Report rebuilt for {short}: {int(D["tot"]["ev"] or 0):,} engaged views, {len(D["vids"])} videos.')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--from-export', help='YouTube Studio export (.xlsx, or a folder with the CSV files)')
    ap.add_argument('--days', type=int, default=int(os.environ.get('REPORT_DAYS', 90)))
    ap.add_argument('--lag', type=int, default=int(os.environ.get('REPORT_LAG_DAYS', 2)),
                    help='days to leave out at the end, since YouTube data arrives a day or two late')
    args = ap.parse_args()
    D = from_export(args.from_export) if args.from_export else from_api(args.days, args.lag)
    write_page(D, dt.date.today(), 'Exported from YouTube Studio' if args.from_export else 'Updated automatically from the YouTube Analytics API')
