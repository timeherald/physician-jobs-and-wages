"""Daily public USAJOBS import. No credentials, search history or workspace input."""
from datetime import datetime, date, timezone
from zoneinfo import ZoneInfo
import json
import re
import sys
import urllib.parse as urls
import urllib.request as http

API = 'https://data.usajobs.gov/api/historicjoa'
STATES = dict(zip("Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|District of Columbia|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming".split('|'),
                  'AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY'.split()))
# Explicit title matches. A generic "primary care physician" could be FM or IM.
TITLES = {
    'Psychiatry':'psychiatr(?:y|ist|ists|ic)',
    'Family medicine':'family (?:medicine|practice|physician)',
    'Internal medicine (general)':'internal medicine|internist',
    'Pediatrics (general)':'pediatric(?:s|ian)',
    'Emergency medicine':'emergency (?:medicine|physician)',
    'OB/GYN':'obstetrics and gynecology|obstetrician|ob[ /-]?gyn',
    'Neurology':'neurolog(?:y|ist)', 'Anesthesiology':'anesthesiolog(?:y|ist)',
    'Cardiology':'cardiolog(?:y|ist)', 'Dermatology':'dermatolog(?:y|ist)',
    'Pathology':'patholog(?:y|ist)', 'Radiology':'radiolog(?:y|ist)',
    'Ophthalmology (nonpediatric)':'ophthalmolog(?:y|ist)',
    'Orthopedic surgery (nonpediatric)':'orthopa?edic (?:surgery|surgeon)',
    'General surgery':'general surg(?:ery|eon)',
    'Gastroenterology':'gastroenterolog(?:y|ist)',
    'Hematology / oncology':'hematolog(?:y|ist)|oncolog(?:y|ist)',
    'Physical medicine & rehabilitation':'physiatrist|physical medicine|pm[ ]?&[ ]?r',
    'Urology':'urolog(?:y|ist)', 'Nephrology':'nephrolog(?:y|ist)',
    'Endocrinology':'endocrinolog(?:y|ist)', 'Pulmonology':'pulmonolog(?:y|ist)|pulmonary medicine',
    'Critical care':'critical care|intensivist', 'Infectious disease':'infectious diseases?',
    'Neurosurgery':'neurosurg(?:ery|eon)', 'Otolaryngology':'otolaryngolog(?:y|ist)',
    'Plastic surgery':'plastic surg(?:ery|eon)', 'Radiation oncology':'radiation oncolog(?:y|ist)',
    'Rheumatology':'rheumatolog(?:y|ist)', 'Vascular surgery':'vascular surg(?:ery|eon)',
    'Cardiothoracic surgery':'cardiothoracic surg(?:ery|eon)', 'Pediatric surgery':'pediatric surg(?:ery|eon)'
}
MATCH = [(spec, re.compile(r'\b(?:'+pattern+r')\b', re.I)) for spec, pattern in TITLES.items()]

def classify(title):
    if re.search(r'\b(?:residents?|residenc(?:y|ies)|fellows?(?:hips?)?|trainees?|nurse practitioners?|physician assistants?|NP|PA-C|podiatr(?:ists?|y))\b', title, re.I):
        return None
    matches = [spec for spec, pattern in MATCH if pattern.search(title)]
    if 'Radiation oncology' in matches:
        matches.remove('Hematology / oncology')
    if len(matches) != 1 or ('nonpediatric' in matches[0] and re.search('pediatric', title, re.I)):
        return None
    return matches[0]

def pages(today):
    # USAJOBS reports remaining counts on subsequent pages, and can omit
    # the paging object entirely on the final page. Check the initial total.
    query = '?PositionSeries=0602&StartPositionCloseDate='+today.strftime('%m-%d-%Y')
    rows, seen = [], set()
    class Direct(http.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None
    client = http.build_opener(Direct)
    for i in range(12):
        if query in seen:
            raise ValueError('duplicate page')
        seen.add(query)
        with client.open(API+query, timeout=60) as resp:
            buffer = resp.read(8_000_001)
        if len(buffer)>8_000_000:
            raise ValueError('large page')
        page = json.loads(buffer)
        if not isinstance(page.get('data'),list) or not page['data']:
            raise ValueError('invalid page')
        paging = page.get('paging') or {}
        if not i:
            total = paging['metadata']['totalCount']
        rows.extend(page['data'])
        nxt = paging.get('next')
        if not nxt:
            if len(rows) == total:
                return rows
            raise ValueError('incomplete response')
        url = urls.urlsplit(nxt)
        args = {k.lower():v for k,v in urls.parse_qsl(url.query)}
        if (url.scheme not in ('','https') or url.netloc not in ('','data.usajobs.gov')
                or url.path.lower()!='/api/historicjoa' or args.get('positionseries')!='0602'
                or args.get('startpositionclosedate') not in (today.isoformat(),today.strftime('%m-%d-%Y'))
                or set(args)-{'positionseries','startpositionclosedate','continuationtoken','pagenumber','pagesize'}):
            raise ValueError('unexpected pagination')
        query = '?'+url.query
    raise ValueError('page limit')

def clean(value):
    return ' '.join((value or '').split())

def normalize(row,today):
    if row.get('positionOpeningStatus')!='Accepting applications':
        return
    def items(k):
        return row.get(k.lower()) or row.get(k) or []
    if not any(x['series']=='0602' for x in items('jobCategories')):
        return
    if not any(x['hiringPath']=='The public' for x in items('hiringPaths')):
        return
    places = items('positionLocations')
    if len(places)!=1 or places[0]['positionLocationCountry']!='United States':
        return
    state = STATES.get(places[0].get('positionLocationState'))
    title = clean(row['positionTitle'])
    spec = classify(title)
    if not state or not spec or not row.get('positionCloseDate') or not row.get('positionOpenDate'):
        return
    start = date.fromisoformat(row['positionOpenDate'][:10])
    end = date.fromisoformat(row['positionCloseDate'][:10])
    expires = row.get('positionExpireDate')
    if expires and expires[:10]!='1900-01-01':
        end = min(end,date.fromisoformat(expires[:10]))
    if not start <= today <= end:
        return
    low, high = row.get('minimumSalary'), row.get('maximumSalary')
    pay = None
    # Exclude unit mismatches and placeholder endpoints. Never annualize by guessing.
    if (row.get('salaryType')=='Per Year' and not re.search(r'fee[ -]basis|per (hour|diem)',title,re.I)
            and all(type(v) is int or type(v) is float and v.is_integer() for v in (low,high))
            and 10000<=low<=high<=2000000):
        pay=[int(low),int(high)]
    setting = [s for s in ['Inpatient','Outpatient'] if re.search(r'\b'+s+r'\b',title,re.I)]
    schedule = clean(row.get('workSchedule'))
    if schedule not in ('Full-time','Part-time','Intermittent','Multiple Schedules'):
        schedule=''
    return dict(number=str(row['usajobsControlNumber']),name=clean(row['hiringAgencyName'])[:100],
                role=title[:110],spec=spec,city=clean(places[0].get('positionLocationCity'))[:80],
                state=state,setting='Mixed' if len(setting)==2 else next(iter(setting),''),
                schedule=schedule,open=start.isoformat(),close=end.isoformat(),pay=pay)

def collect(rows,today,checked):
    keep={}
    for row in rows:
        key = str(row['usajobsControlNumber'])
        item = normalize(row,today)
        if key in keep and keep[key]!=item:
            raise ValueError('conflicting duplicate')
        keep[key]=item
    jobs=sorted((r for r in keep.values() if r),key=lambda r:(r['open'],r['number']),reverse=True)
    if not jobs:
        raise ValueError('no eligible jobs')
    return dict(kind='jobs',checked=checked,eastern=today.isoformat(),items=jobs)

if __name__=='__main__':
    now=datetime.now(timezone.utc)
    day=now.astimezone(ZoneInfo('America/New_York')).date()
    json.dump(collect(pages(day),day,now.date().isoformat()),sys.stdout,separators=(',',':'),allow_nan=False)
