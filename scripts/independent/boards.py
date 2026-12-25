"""Publish independent daily physician search samples with Python 3.11+."""
import csv
import io
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

NOTICES = {
    "headcount": (
        "Filtered physician subset from Headcount Labs (https://headcountlabs.com), "
        "remote-healthcare-jobs and pay-transparency-jobs. This database is licensed "
        "under ODbL 1.0 https://opendatacommons.org/licenses/odbl/1-0/ and provider "
        "values under DbCL 1.0 https://opendatacommons.org/licenses/dbcl/1-0/. "
        "Job locations from GeoNames https://www.geonames.org/ (CC BY 4.0 "
        "https://creativecommons.org/licenses/by/4.0/). Company details © "
        "OpenStreetMap contributors https://www.openstreetmap.org/copyright and "
        "Overture Maps https://overturemaps.org/. Employer descriptions excluded."
    ),
    "yubhub": (
        "Data by YubHub (https://yubhub.co), CC BY 4.0 "
        "https://creativecommons.org/licenses/by/4.0/. Filtered US physician "
        "subset with selected fields only. Employer descriptions excluded."
    )
}
SEARCHES = ("psychiatrist", "hospitalist", "physician", "pediatrician",
            "anesthesiologist", "cardiologist", "neurologist", "radiologist",
            "dermatologist", "oncologist", "gastroenterologist", "endocrinologist")
PHYSICIAN = re.compile(
    r"\b(?:physician|hospitalist|nocturnist|psychiatrist|surgeon|pediatrician|"
    r"internist|cardiologist|nephrologist|neurologist|neonatologist|ophthalmologist|"
    r"oncologist|gastroenterologist|anesthesiologist|dermatologist|urologist|"
    r"radiologist|endocrinologist|rheumatologist|pulmonologist|geriatrician|"
    r"obstetrician|gynecologist|neurosurgeon|intensivist|ob[ /-]?gyn)s?\b", re.I)
EXCLUDE = re.compile(
    r"\b(?:assistants?|assoc(?:iate)?s?|asst|advanced practice|midlevel|nurs\w+|"
    r"np|pa|aprn|app|crna|rn|lpn|cna|fnp|pharmacist|dentist|veterinar\w*|"
    r"psychologist|scribe|technician|tech|liaison|recruit\w*|support|relations|"
    r"managers?|executives?|sonograph\w*|fellows?(?:hip)?|trainees?|residents?(?! faculty)|"
    r"coordinator|representative|administration|administrative|analyst|"
    r"coding|coder|billing|sales|strategy|legal|review\w*|trainer|ai|llm|"
    r"artificial intelligence|evaluation|data annotation|veterans affairs|army|navy|air force)\b", re.I)
# Restrict outgoing links to recognizable recruitment platforms.
ATS = re.compile(
    r"https://(?:(?:[a-z0-9-]+\.)+(?:myworkdayjobs|applytojob)\.com|"
    r"[a-z0-9-]+\.fa\.[a-z0-9-]+\.oraclecloud\.com/hcmUI/CandidateExperience|"
    r"jobs\.ashbyhq\.com|jobs\.lever\.co|apply\.workable\.com|"
    r"(?:job-)?boards\.greenhouse\.io|jobs\.smartrecruiters\.com)"
    r"/[a-zA-Z0-9._~/-]+")
UNSAFE = re.compile(r"[<>@\\\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]|https?://|(?:\d[ .()-]*){10}", re.I)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def download(url):
    request = Request(url, headers={"User-Agent": "DailyPhysicianListings/1.0"})
    with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=12) as r:
        content = r.read(1_000_001)
        if r.status != 200 or len(content) > 1_000_000:
            raise ValueError("response")
        return content.decode("utf-8-sig")


def field(value, limit):
    if not isinstance(value, str) or len(value) > limit or UNSAFE.search(value):
        raise ValueError("text")
    return " ".join(value.split())


def listing(row, today, headcount):
    if not headcount and (
        any(row.get(k) for k in ("expired","stale","closed","is_expired","is_stale","is_closed"))
        or row.get("active") is False or row.get("is_active") is False
        or str(row.get("status", "")).lower() in {"expired","stale","closed","inactive","removed"}
    ):
        return None
    title, company = field(row["title"], 180), field(row["company"], 120)
    location = field(row["locations" if headcount else "location"] or "", 200)
    if location.count("(") != location.count(")"):
        location = ""
    url = row["apply_url" if headcount else "source_url"]
    if not company or not PHYSICIAN.search(title) or EXCLUDE.search(title) or re.search(
            r"\b(?:veterans affairs|army|navy|air force|department of|state of|county of)\b", company, re.I):
        return None
    if not isinstance(url, str) or len(url) > 700:
        return None
    if not ATS.fullmatch(url) or {"", ".", ".."} & set(url[8:].rstrip("/").split("/")):
        return None
    posted = None
    if headcount:
        posted = date.fromisoformat(row["posted"])
        checked = datetime.strptime(row["last_checked"], "%Y-%m-%dT%H:%MZ").date()
        if not (0 <= (today-posted).days <= 30 and 0 <= (today-checked).days <= 3):
            return None
        posted = posted.isoformat()
    # YubHub enrichment timestamps are not original posting dates.
    return dict(title=title, company=company, location=location or None,
                url=url, posted=posted)


def headcount(fetch, today):
    recent = {(today - timedelta(days=i)).isoformat() for i in range(4)}
    for name in ("remote-healthcare-jobs", "pay-transparency-jobs"):
        url = f"https://raw.githubusercontent.com/HeadcountLabs/{name}/main/data/jobs.csv"
        rows = list(csv.DictReader(io.StringIO(fetch(url)), strict=True))
        if not rows or not all({"title", "company", "locations", "apply_url",
                                "posted", "last_checked"} <= row.keys() for row in rows):
            raise ValueError("CSV schema")
        if not any(str(r["last_checked"])[:10] in recent for r in rows):
            raise ValueError("stale")
        yield from rows


def yubhub(fetch, today):
    for specialty in SEARCHES:
        url = f"https://api.yubhub.co/search?q={specialty}&country=US&perPage=50"
        data = json.loads(fetch(url))["data"]
        rows = data["jobs"]
        if not isinstance(rows, list) or not all(
                isinstance(row, dict) and {"title", "company", "location", "source_url"}
                <= row.keys() for row in rows):
            raise ValueError("JSON schema")
        if not rows and data.get("count") != 0:
            raise ValueError("missing results")
        yield from rows


def run(folder, today, fetch=download):
    folder.mkdir(exist_ok=True, parents=True)
    status = 0
    for name, provider in (("headcount", headcount), ("yubhub", yubhub)):
        try:
            unique = {}
            for row in provider(fetch, today):
                required = ("title", "company", "apply_url" if name == "headcount" else "source_url")
                place = row.get("locations" if name == "headcount" else "location")
                if not all(isinstance(row[k], str) for k in required) or (
                        place is not None and not isinstance(place, str)):
                    raise ValueError("listing schema")
                try:
                    item = listing(row, today, name == "headcount")
                except (ValueError, TypeError, AttributeError):
                    continue
                if item and len(unique) < 200:
                    unique.setdefault(item["url"], item)
            data = dict(source=name, checked=today.isoformat(), notice=NOTICES[name],
                        items=list(unique.values()))
            temp = folder / (name + ".tmp")
            temp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")),
                            encoding="utf-8")
            temp.replace(folder / (name + ".json"))
            print(name, "listings", len(unique))
        except Exception as e:
            print(name, "unavailable", type(e).__name__, getattr(e, "code", ""), file=sys.stderr)
            status = 2
    return status


if __name__ == "__main__":
    sys.exit(run(Path("editions"), datetime.now(timezone.utc).date()))
