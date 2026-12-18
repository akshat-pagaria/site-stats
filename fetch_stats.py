#!/usr/bin/env python3
"""Daily visit counts for the owner's three sites, in one small file for the iPhone widget "Site Pulse".

Writes stats.json (visit counts only: no pages, referrers or other detail):
  {"at": ..., "sites": [{"id", "name", "domain", "connected", "fetched_at", "days": [{"d": "YYYY-MM-DD", "v": n}, ...30],
                         "today", "visits7", "prev7", "visits30"}]}

Sources, per site:
  - GoatCounter's API with a read-only key: env GOATCOUNTER_TOKEN_<ID> (ID = FGA, ARCHI, ROK), else GOATCOUNTER_TOKEN.
  - FGA only, when its key is missing or GoatCounter fails: the public daily.csv that the FGA site repo already saves
    every 6 hours on its analytics-data branch.
A site that cannot be read keeps the numbers saved last time, with "connected": false only if it never had any.
Runs every 6 hours from .github/workflows/stats.yml.

    python3 fetch_stats.py --out stats.json
"""
import argparse, csv, datetime as dt, io, json, os, time, urllib.error, urllib.parse, urllib.request

SITES = [
    {'id': 'fga', 'name': 'Find Great Architecture', 'domain': 'findgreatarchitecture.com', 'code': 'akshatpagaria'},
    {'id': 'archi', 'name': 'Archi Studio', 'domain': 'archistudioai.com', 'code': 'archistudio'},
    {'id': 'rok', 'name': 'ReadOnKindle', 'domain': 'readonkindle.com', 'code': 'readonkindle'},
]
FGA_DAILY = 'https://raw.githubusercontent.com/discoverarchitecture/discoverarchitecture.github.io/analytics-data/daily.csv'
DAYS = 30


def token_for(site):
    return os.environ.get('GOATCOUNTER_TOKEN_' + site['id'].upper()) or os.environ.get('GOATCOUNTER_TOKEN')


def goatcounter_days(site, start, end):
    """{day: visits} from GoatCounter's stats/total, or raises."""
    url = f"https://{site['code']}.goatcounter.com/api/v0/stats/total?" + urllib.parse.urlencode({'start': start, 'end': end})
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + token_for(site), 'Accept': 'application/json',
                                               'Content-Type': 'application/json', 'User-Agent': 'site-stats'})
    last = None
    for wait in (0, 15, 45):
        time.sleep(wait)
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                data = json.load(r)
            days = {}
            for e in data.get('stats') or []:
                if e.get('day'):
                    v = e.get('daily')
                    days[e['day'][:10]] = int(v) if v is not None else sum(int(h or 0) for h in e.get('hourly') or [])
            if not days:
                raise ValueError('no days in the answer')
            return days
        except urllib.error.HTTPError as e:
            last = f'HTTP {e.code}'
            if e.code in (401, 403):
                break
        except (urllib.error.URLError, OSError, ValueError) as e:
            last = str(e)
    raise RuntimeError(last)


def fga_public_days():
    with urllib.request.urlopen(urllib.request.Request(FGA_DAILY, headers={'User-Agent': 'site-stats'}), timeout=30) as r:
        rows = csv.DictReader(io.StringIO(r.read().decode()))
        return {row['day']: int(row['visits']) for row in rows}


def summary(days, today):
    window = [(today - dt.timedelta(days=i)).isoformat() for i in range(DAYS - 1, -1, -1)]
    series = [{'d': d, 'v': days.get(d, 0)} for d in window]
    v = [s['v'] for s in series]
    prev7 = [(today - dt.timedelta(days=i)).isoformat() for i in range(13, 6, -1)]
    return {'days': series, 'today': v[-1], 'visits7': sum(v[-7:]), 'prev7': sum(days.get(d, 0) for d in prev7),
            'visits30': sum(v)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='stats.json')
    args = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc)
    today = now.date()
    start = (today - dt.timedelta(days=DAYS + 13)).strftime('%Y-%m-%dT00:00:00Z')
    end = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    try:
        with open(args.out) as f:
            before = {s['id']: s for s in json.load(f).get('sites', [])}
    except (OSError, ValueError):
        before = {}

    out = []
    for site in SITES:
        entry = {k: site[k] for k in ('id', 'name', 'domain')}
        days, why = None, None
        if token_for(site):
            try:
                days = goatcounter_days(site, start, end)
            except RuntimeError as e:
                why = f'GoatCounter: {e}'
        else:
            why = 'no GoatCounter key'
        if days is None and site['id'] == 'fga':
            try:
                days = fga_public_days()
                why = None
            except Exception as e:  # noqa: BLE001 - any failure falls back to the saved numbers
                why = f'{why}; public FGA data: {e}'
        if days is not None:
            entry.update(connected=True, fetched_at=now.isoformat(timespec='seconds'), **summary(days, today))
            print(f"{site['id']}: {entry['visits7']} visits in 7 days, {entry['today']} today")
        elif before.get(site['id'], {}).get('connected'):
            entry = before[site['id']]
            print(f"::warning::{site['id']}: {why}; keeping the numbers from {entry.get('fetched_at')}")
        else:
            entry.update(connected=False, fetched_at=None, days=[], today=0, visits7=0, prev7=0, visits30=0)
            print(f"::warning::{site['id']}: {why}; not connected yet")
        out.append(entry)

    with open(args.out, 'w') as f:
        json.dump({'at': now.isoformat(timespec='seconds'), 'sites': out}, f, separators=(',', ':'))


if __name__ == '__main__':
    main()
