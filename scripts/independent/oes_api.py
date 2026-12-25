"""One bounded day of the public OEWS API sweep. No credentials or file writes."""
import datetime as dt
import json
from pathlib import Path
import re
import runpy
import sys
import time
import urllib.request as http

# Share geography, occupation codes and missing-value semantics with the workbook
# collector. This process never calls its HTML or spreadsheet download functions.
schema = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'oes34.py'))
FIPS, SOC, require = (schema[k] for k in ('FIPS', 'SOC', 'require'))
API = 'https://api.bls.gov/publicAPI/v1/timeseries/data/'
STATES_PER_RUN = 4
STATES = list(FIPS)


def series(state, soc, statistic):
    area = 'N0000000' if state == 'US' else 'S' + FIPS[state] + '00000'
    return 'OEU' + area + '000000' + soc.replace('-', '') + statistic


def request(ids, year):
    body = {'seriesid': ids}
    if year:
        body.update(startyear=str(year), endyear=str(year))
    req = http.Request(API, data=json.dumps(body).encode(), headers={
        'Content-Type': 'application/json', 'User-Agent': 'OEWS-annual-reference/1.0'})
    with http.build_opener(schema['NoRedirect']).open(req, timeout=15) as response:
        data = response.read(250001)
        require(response.status == 200 and len(data) <= 250000, 'response size')
    return json.loads(data)


def value(row, year):
    require(row['period'] == 'A01' and row['year'] == str(year), 'not annual')
    notes = row['footnotes']
    if row['value'] == '-':
        require(len(notes) == 1 and isinstance(notes[0].get('text'), str), 'missing legend')
        note = notes[0]
        if note.get('code') == '5' and 'equal to or greater than' in note['text']:
            require(year != 2025 or '$239,200 per year' in note['text'], 'changed bound')
            return '#'
        require('not available' in note['text'].lower() or 'not released' in note['text'].lower(),
                'unknown footnote')
        return '*'
    require(notes in ([], [{}]), 'unexpected annotation')
    schema['amount'](row['value'])
    return row['value']


def batch(ids, year, query):
    require(0 < len(ids) <= 25 and len(set(ids)) == len(ids), 'request size')
    response = query(ids, year)
    require(response['status'] == 'REQUEST_SUCCEEDED', 'API rejected the request')
    rows = response['Results']['series']
    require(len(rows) == len(ids) and {s['seriesID'] for s in rows} == set(ids), 'series mismatch')
    messages = response['message']
    require(all(re.fullmatch(r'(?:Series does not exist for Series OEU\w+|No Data Available for Series OEU\w+ Year: \d{4})', m)
                for m in messages), 'API warning')
    result = {}
    for item in rows:
        code, data = item['seriesID'], item['data']
        if year is None:
            latest = [x for x in data if x.get('latest') == 'true']
            require(len(latest) == 1, 'missing current release')
            current = int(latest[0]['year'])
            result[code] = (current, value(latest[0], current))
        elif not data:
            require(('Series does not exist for Series ' + code) in messages or
                    f'No Data Available for Series {code} Year: {year}' in messages, 'unexplained omission')
            result[code] = '*'
        else:
            require(len(data) == 1, 'unexpected observation count')
            result[code] = value(data[0], year)
    return result


def area_values(state, year, query):
    stats = ['11', '12', '13', '14', '15']
    if state == 'US':
        stats.append('04')
    codes = [series(state, soc, stat) for soc in SOC for stat in stats]
    data = {}
    for start in range(0, len(codes), 25):
        data.update(batch(codes[start:start + 25], year, query))
    if state == 'US':
        years = {v[0] for v in data.values()}
        require(len(years) == 1, 'mixed release')
        year, = years
        data = {k: v[1] for k, v in data.items()}
    result = {}
    for soc, (specialty, _) in SOC.items():
        points = [data[series(state, soc, stat)] for stat in stats]
        pay = schema['anchors'](points[:5])
        if state == 'US':
            require(pay and len(pay) == 5, 'missing national estimates')
            result[specialty] = {'soc': soc, 'mean': schema['amount'](points[5]), 'US': pay}
        else:
            result[specialty] = '#' if points == ['#'] * 5 else pay
    if state != 'US':
        require(any(isinstance(x, list) for x in result.values()), 'no published wages for state')
    return year, result


def advance(today, pending, fetch=request, pause=time.sleep):
    # First day 4 national + 12 state requests. Last day 9 state + 4 national.
    # A normal run never approaches the 25 queries/day limit, even at rollover.
    calls = 0
    def query(ids, year):
        nonlocal calls
        require(calls < 16, 'daily request budget')
        if calls:
            pause(2)
        calls += 1
        return fetch(ids, year)

    if pending and (today - dt.date.fromisoformat(pending['started'])).days >= 28:
        pending = None
    if not pending:
        year, national = area_values('US', None, query)
        require(2025 <= year < today.year, 'invalid release')
        pending = dict(started=today.isoformat(), year=year, national=national, states={})
    states, year = pending['states'], pending['year']
    if states:
        # OEWS can retire the previous release before the next state batch.
        marker = series('US', '29-1223', '04')
        current, mean = batch([marker], None, query)[marker]
        if current != year or int(mean) != pending['national']['Psychiatry']['mean']:
            return {'pending': None, 'requests': calls, 'restart': True}
    require(set(states) == set(STATES[:len(states)]) and len(states) < len(STATES), 'invalid checkpoint')
    for state in STATES[len(states):len(states) + STATES_PER_RUN]:
        _, states[state] = area_values(state, year, query)
    if len(states) < len(STATES):
        return {'pending': pending, 'requests': calls}
    # Never combine states from one edition with a new national release.
    if area_values('US', None, query) != (year, pending['national']):
        return {'pending': None, 'requests': calls, 'restart': True}
    records = {}
    for spec, base in pending['national'].items():
        records[spec] = dict(base, states={s: states[s][spec] for s in STATES
                                          if isinstance(states[s][spec], list)},
                             bounds=[s for s in STATES if states[s][spec] == '#'])
    wages = dict(kind='wages', checked=today.isoformat(), year=year, records=records)
    return {'pending': None, 'requests': calls, 'wages': wages}


if __name__ == '__main__':
    try:
        print(json.dumps(advance(dt.datetime.now(dt.timezone.utc).date(), json.load(sys.stdin)),
                         separators=(',', ':'), sort_keys=True))
    except Exception as exc:
        # Never log external responses.
        stage = str(exc) if type(exc) is ValueError and re.fullmatch('[A-Za-z ]{1,40}', str(exc)) else type(exc).__name__
        sys.exit('OEWS public API update failed: ' + stage)
