"""Collect official OEWS employee wages. python3 -I scripts/oes34.py > wages.json"""
import datetime as dt
import io
import json
import re
import sys
import urllib.request as http
import xml.etree.ElementTree as ET
import zipfile

BASE = "https://www.bls.gov/oes/"
SOC = {
    "29-1223": ("Psychiatry", "Psychiatrists"),
    "29-1215": ("Family medicine", "Family Medicine Physicians"),
    "29-1216": ("Internal medicine (general)", "General Internal Medicine Physicians"),
    "29-1221": ("Pediatrics (general)", "Pediatricians, General"),
    "29-1217": ("Neurology", "Neurologists"),
    "29-1218": ("OB/GYN", "Obstetricians and Gynecologists"),
    "29-1214": ("Emergency medicine", "Emergency Medicine Physicians"),
    "29-1211": ("Anesthesiology", "Anesthesiologists"),
    "29-1212": ("Cardiology", "Cardiologists"),
    "29-1213": ("Dermatology", "Dermatologists"),
    "29-1222": ("Pathology", "Physicians, Pathologists"),
    "29-1224": ("Radiology", "Radiologists"),
    "29-1241": ("Ophthalmology (nonpediatric)", "Ophthalmologists, Except Pediatric"),
    "29-1242": ("Orthopedic surgery (nonpediatric)", "Orthopedic Surgeons, Except Pediatric"),
    "29-1243": ("Pediatric surgery", "Pediatric Surgeons"),
}
# FIPS checks prevent a shift in geography from relabeling an estimate.
FIPS = {code: f"{i:02}" for i, code in enumerate(
    "AL AK - AZ AR CA - CO CT DE DC FL GA - HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT "
    "NE NV NH NJ NM NY NC ND OH OK OR PA - RI SC SD TN TX UT VT VA - WA WV WI WY".split(), 1)
    if code != "-"}
PCTS = ("A_PCT10", "A_PCT25", "A_MEDIAN", "A_PCT75", "A_PCT90")
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


class NoRedirect(http.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("unexpected BLS redirect")


def get(path, limit):
    with http.build_opener(NoRedirect).open(BASE + path, timeout=35) as reply:
        data = reply.read(limit + 1)
        require(reply.status == 200 and 0 < len(data) <= limit, "unexpected BLS download")
        return data


def release(index, today):
    headings = list(re.finditer(r"<h2\b[^>]*>\s*May\s+(20[0-9]{2})\s*</h2>", index, re.I))
    require(headings, "OEWS release not found")
    year = int(headings[0][1])
    require(2025 <= year <= today.year and all(int(h[1]) < year for h in headings[1:]),
            "unexpected release order")
    section = index[headings[0].end():headings[1].start() if len(headings) > 1 else None]
    paths = [f"special-requests/oesm{year % 100:02}{level}.zip" for level in ("nat", "st")]
    for path in paths:
        require(re.search(r"""href=["'](?:https://www\.bls\.gov)?/oes/""" + re.escape(path) +
                          r"""["']""", section), "missing matching national and state files")
    return year, paths


def member(z, name, limit):
    info = z.getinfo(name)
    require(0 < info.file_size <= limit, "bad archive member size")
    return z.read(info)


def rows(blob, year, national):
    """Only read the specified XLSX members in memory. Never extract archive paths."""
    level = "nat" if national else "st"
    table = ("national" if national else "state") + f"_M{year}_dl"
    with zipfile.ZipFile(io.BytesIO(blob)) as outer:
        path = f"oesm{year % 100:02}{level}/{table}.xlsx"
        require([p for p in outer.namelist() if not p.endswith("/")] == [path], "unexpected workbook")
        xlsx = member(outer, path, 24_000_000)
    with zipfile.ZipFile(io.BytesIO(xlsx)) as z:
        require(len(z.namelist()) == len(set(z.namelist())) <= 80, "unexpected XLSX layout")
        workbook = ET.fromstring(member(z, "xl/workbook.xml", 200_000))
        require(workbook.find(".//" + NS + "sheet").get("name") == table, "wrong worksheet")
        strings = ["".join(i.itertext()) for i in ET.fromstring(member(z, "xl/sharedStrings.xml", 2_000_000))]
        require(f"May {year} OEWS Estimates" in strings and
                any(s.startswith("# ") and "wage equal to or greater than" in s for s in strings),
                "unrecognized release or wage legend")
        sheet = z.getinfo("xl/worksheets/sheet1.xml")
        require(0 < sheet.file_size <= 80_000_000, "unexpected worksheet size")
        with z.open(sheet) as stream:
            number = 0
            for _, row in ET.iterparse(stream):
                if row.tag != NS + "row":
                    continue
                number += 1
                require(row.get("r") == str(number) and number <= 60_000, "bad worksheet row")
                cells = {}
                for cell in row:
                    col = cell.attrib["r"].rstrip("0123456789")
                    require(col not in cells, "duplicate cell")
                    cells[col] = cell
                if number == 1:
                    columns = {strings[int(c.findtext(NS + "v"))]: col for col, c in cells.items()}
                    required = ("AREA", "AREA_TYPE", "PRIM_STATE", "OCC_CODE", "OCC_TITLE",
                                "O_GROUP", "NAICS", "OWN_CODE", "A_MEAN", *PCTS)
                    require(len(columns) == len(cells) and set(required) <= columns.keys(), "changed columns")
                else:
                    def read(field):
                        cell = cells[columns[field]]
                        require(cell.get("t", "n") in ("n", "s") and cell.find(NS + "f") is None,
                                "unexpected data cell")
                        raw = cell.findtext(NS + "v")
                        require(raw and (cell.get("t") != "s" or raw.isdigit()), "missing value")
                        return strings[int(raw)] if cell.get("t") == "s" else raw
                    code = read("OCC_CODE")
                    if code in SOC or code == "00-0000":
                        yield {k: read(k) for k in required if k != "A_MEAN" or national}
                row.clear()


def amount(value):
    require(re.fullmatch(r"[1-9][0-9]{0,6}", value), "invalid annual wage")
    return int(value)


def anchors(values):
    # The workbook legend distinguishes unavailable (*) from an open upper interval (#).
    parsed = [None if v in ("*", "#") else amount(v) for v in values]
    known = [x for x in parsed if x is not None]
    require(known == sorted(known), "reversed wage percentiles")
    if None not in parsed:
        return parsed
    if None not in parsed[::2] and "#" not in values:
        return parsed[::2]
    return None


def collect(national, states, year, today):
    records = {}
    seen = set()
    areas = set()
    for is_us, source in ((True, national), (False, states)):
        if not is_us:
            require(len(records) == len(SOC), "incomplete national data")
        for row in source:
            st, code = row["PRIM_STATE"], row["OCC_CODE"]
            if not is_us and st in ("PR", "GU", "VI", "AS", "MP"):
                continue
            require(row["AREA_TYPE"] == ("1" if is_us else "2") and
                    (st == "US" and row["AREA"] == "99" if is_us else FIPS.get(st) == row["AREA"]),
                    "invalid geography")
            require(row["NAICS"] == "000000" and row["OWN_CODE"] == "1235", "not cross-industry")
            require((st, code) not in seen, "duplicate geography and occupation")
            seen.add((st, code))
            if code == "00-0000":
                areas.add(st)
                continue
            specialty, title = SOC[code]
            require(row["OCC_TITLE"] == title and row["O_GROUP"] == "detailed", "changed occupation")
            values = [row[p] for p in PCTS]
            pay = anchors(values)
            if is_us:
                require(pay and len(pay) == 5, "incomplete national series")
                records[specialty] = dict(soc=code, mean=amount(row["A_MEAN"]), US=pay, bounds=[], states={})
            elif pay:
                records[specialty]["states"][st] = pay
            elif values == ["#"] * 5:
                records[specialty]["bounds"].append(st)
    require(areas == set(FIPS) | {"US"} and
            all(v["states"] for v in records.values()), "incomplete geographic or specialty coverage")
    return dict(kind="wages", checked=today.isoformat(), year=year, records=records)


def main():
    today = dt.datetime.now(dt.timezone.utc).date()
    year, paths = release(get("tables.htm", 2_000_000).decode("utf-8"), today)
    national, states = [get(p, 20_000_000) for p in paths]
    data = collect(rows(national, year, True), rows(states, year, False), year, today)
    print(json.dumps(data, separators=(",", ":"), sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit("OEWS refresh failed: " + type(exc).__name__)
