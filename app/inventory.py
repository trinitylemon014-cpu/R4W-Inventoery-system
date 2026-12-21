"""Validation and file reading for inventory items (form + CSV / Excel / PDF import)."""
import csv, io, re
from decimal import Decimal, InvalidOperation

UNITS = ["pcs", "roll", "box", "pack", "set", "kg", "litre", "metre", "pair", "bottle"]
CONDITIONS = ["New", "Good", "Fair", "Needs repair"]
MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 2000

ALIASES = {
    "code": ["code", "item code", "inventory code", "sku", "item id", "id"],
    "name": ["name", "item name", "item", "product", "product name", "item description"],
    "category": ["category", "type", "group"],
    "unit": ["unit", "uom", "unit of measure", "unit of measurement"],
    "qty": ["quantity", "qty", "opening stock", "opening quantity", "stock", "available", "balance", "current stock"],
    "min_level": ["min", "minimum", "min level", "minimum level", "minimum stock", "reorder level", "threshold"],
    "location": ["location", "store", "storage location"],
    "supplier": ["supplier", "vendor"],
    "price": ["price", "purchase price", "unit price", "cost", "unit cost"],
    "condition": ["condition", "state"],
    "description": ["description", "details", "notes"],
}
TEMPLATE_HEADER = ["Item Code", "Item Name", "Category", "Unit", "Quantity", "Minimum Level",
                   "Location", "Supplier", "Purchase Price", "Condition", "Description"]
TEMPLATE_ROWS = [["", "Fabric Roll", "Fabric", "roll", "50", "10", "Main store", "ABC Supplies", "35000", "New", "Cotton fabric, 50m"],
                 ["", "Scissors", "Tool", "pcs", "8", "10", "Tailoring room", "", "", "Good", ""]]

class FileProblem(Exception):
    pass

def _norm(v):
    return re.sub(r"[^a-z0-9]+", " ", str(v if v is not None else "").lower()).strip()

def _int(v, label):
    s = str(v if v is not None else "").replace(",", "").strip()
    if s == "":
        return None, "%s is required." % label
    try:
        n = Decimal(s)
    except InvalidOperation:
        return None, "%s must be a whole number." % label
    if n < 0 or n > 10_000_000:
        return None, "%s must be a number of 0 or more." % label
    return (int(n) if n == n.to_integral_value() else round(float(n), 2)), None

def validate_item(raw, from_import=False):
    """Returns (clean, errors) where errors maps field -> message."""
    e, c = {}, {}
    c["name"] = " ".join(str(raw.get("name") or "").split())
    if not 2 <= len(c["name"]) <= 120:
        e["name"] = "Item name must be 2 to 120 characters."
    c["code"] = str(raw.get("code") or "").strip().upper()
    if c["code"] and not re.fullmatch(r"[A-Z0-9][A-Z0-9._-]{1,29}", c["code"]):
        e["code"] = "Code can use letters, numbers, - . _ (2 to 30 characters)."
    cat = " ".join(str(raw.get("category") or "").split())
    if not cat and from_import:
        cat = "Uncategorised"
    c["category"] = cat
    if not (2 <= len(cat) <= 40 and re.search(r"[A-Za-z0-9]", cat)):
        e["category"] = "Choose a category, or create a new one (2 to 40 characters)."
    unit = " ".join(str(raw.get("unit") or "").split()).lower() or "pcs"
    c["unit"] = unit[:20]
    if len(unit) > 20:
        e["unit"] = "Unit is too long."
    q, err = _int(raw.get("qty"), "Quantity" if from_import else "Opening stock")
    c["qty"] = q if err is None else str(raw.get("qty") or "")
    if err:
        e["qty"] = err
    if str(raw.get("min_level") or "").strip() == "":
        c["min_level"] = 0
    else:
        m, err = _int(raw.get("min_level"), "Minimum level")
        c["min_level"] = m if err is None else str(raw.get("min_level"))
        if err:
            e["min_level"] = err
    ps = str(raw.get("price") if raw.get("price") is not None else "").replace(",", "").strip()
    c["price"] = None
    if ps:
        try:
            p = Decimal(ps)
            if p < 0 or p > 1_000_000_000:
                raise InvalidOperation
            c["price"] = float(p)
        except InvalidOperation:
            e["price"] = "Purchase price must be a number of 0 or more."
    cond = " ".join(str(raw.get("condition") or "").split())
    match = next((x for x in CONDITIONS if x.lower() == cond.lower()), None)
    c["condition"] = match or "Good"
    if cond and not match:
        e["condition"] = "Condition must be one of: " + ", ".join(CONDITIONS) + "."
    for k, n in (("location", 80), ("supplier", 80), ("description", 500)):
        c[k] = " ".join(str(raw.get(k) or "").split())
        if len(c[k]) > n:
            e[k] = "Too long (maximum %d characters)." % n
    return c, e

# ---------------------------- file reading ----------------------------
def read_table(filename, data):
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()
    if not data:
        raise FileProblem("The file is empty.")
    if data.startswith(b"%PDF"):
        return _pdf(data)
    if ext in ("xlsx", "xlsm", "xltx"):
        return _excel(data, _xlsx_sheets)
    if ext == "xls":
        return _excel(data, _xls_sheets)
    if ext == "docx":
        return _docx(data), None
    if ext in ("csv", "tsv", "txt", ""):
        return _csv(data), None
    raise FileProblem("Upload an Excel, CSV, text, Word (.docx) or PDF file. Photos and scans cannot be read.")

def _xlsx_sheets(data):
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    for ws in wb.worksheets:
        if ws.sheet_state == "visible":
            yield ws.title, [list(r) for r, _ in zip(ws.iter_rows(values_only=True), range(MAX_ROWS + 50))]

def _xls_sheets(data):
    import xlrd
    for ws in xlrd.open_workbook(file_contents=data).sheets():
        yield ws.name, [ws.row_values(i) for i in range(min(ws.nrows, MAX_ROWS + 50))]

def _excel(data, sheets):
    """Use the last sheet that has stock in it (daily and monthly reports put the newest last)."""
    try:
        found = list(sheets(data))
    except Exception:
        raise FileProblem("We could not read this Excel file. Check that it is not password protected or damaged.")
    for title, rows in reversed(found):
        try:
            if any(_amount(r["qty"]) not in (None, "0") for r in to_records(rows)):
                note = "Read the sheet “%s”." % title
                return rows, note + (" The file has %d sheets." % len(found) if len(found) > 1 else "")
        except FileProblem:
            pass
    return (found[-1][1] if found else []), None

def _docx(data):
    import zipfile
    from xml.etree import ElementTree
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        root = ElementTree.fromstring(zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml"))
    except Exception:
        raise FileProblem("We could not read this Word file.")
    return [["".join(t.text or "" for t in c.iter(w + "t")) for c in row.findall(w + "tc")] for row in root.iter(w + "tr")]

def _csv(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return [r for r in csv.reader(io.StringIO(text), dialect)]

def _xlsx(data):
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        rows = []
        for r in wb.worksheets[0].iter_rows(values_only=True):
            rows.append(list(r))
            if len(rows) > MAX_ROWS + 20:
                break
        return rows
    except Exception:
        raise FileProblem("We could not read this Excel file. Check that it is not password protected or damaged.")

def _pdf(data):
    try:
        import fitz
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception:
        raise FileProblem("We could not open this PDF. It may be damaged or password protected.")
    if doc.page_count > 40:
        raise FileProblem("This PDF has more than 40 pages. Split it, or use CSV or Excel.")
    table, text_all = [], ""
    for page in doc:
        text_all += page.get_text()
        try:
            for t in page.find_tables().tables:
                table.extend([[("" if c is None else str(c)) for c in row] for row in t.extract()])
        except Exception:
            pass
    if not text_all.strip():
        raise FileProblem("This PDF has no readable text. It looks like a scanned document, and scanned PDFs need OCR, "
                          "which is not available. Please upload a CSV or Excel file instead.")
    if not table:   # no real table detected: split text lines on tabs, 2+ spaces, or separators
        for line in text_all.splitlines():
            parts = [p for p in re.split(r"\t+|\s{2,}|\s*[;|]\s*", line.strip()) if p != ""]
            if len(parts) >= 2:
                table.append(parts)
    return table, "Read from PDF text. Please check every row below carefully before importing."

# Heading words, best first. "Closing" beats "opening" because it is the current stock.
WORDS = {
    "qty": ["closing", "balance", "current stock", "available", "in stock", "quantity", "qty", "stock", "count", "opening", "number"],
    "name": ["item name", "items", "item", "product", "particulars", "material", "article", "commodity", "name", "description"],
    "unit": ["unit of measure", "uom", "units", "unit"],
    "code": ["item code", "inventory code", "sku", "code"],
    "category": ["category", "group", "type"],
    "min_level": ["minimum", "min level", "reorder", "threshold", "min"],
    "location": ["location"], "supplier": ["supplier", "vendor"], "price": ["price", "cost"],
}

def _map_header(row):
    norm, m = [_norm(c) for c in row], {}
    for key in ("code", "min_level", "price", "unit", "name", "qty", "category", "location", "supplier"):
        for word in WORDS[key]:
            hit = next((i for i, h in enumerate(norm) if i not in m.values() and len(h) < 40
                        and re.search(r"\b%s\b" % word, h)), None)
            if hit is not None:
                m[key] = hit
                break
    return m

def _amount(v):
    """'1,200', '3 pcs', 66.5, '-' or blank -> a plain number as text; None if there is no number."""
    s = str(v if v is not None else "").replace(",", "").strip()
    if s in ("", "-", "nil", "Nil", "NIL"):
        return "0"
    hit = re.match(r"-?\d+(\.\d+)?", s)
    return "%.10g" % round(float(hit.group()), 2) if hit else None

def _guess(table):
    """No usable headings: judge the columns by what is in them."""
    width = max((len(r) for r in table), default=0)
    cols = [[str(r[i]).strip() for r in table if i < len(r) and r[i] not in (None, "")] for i in range(width)]
    words = [len({v for v in c if re.search("[A-Za-z]{2}", v)}) for c in cols]
    nums = [i for i, c in enumerate(cols) if c and sum(bool(re.fullmatch(r"[\d.,]+", v)) for v in c) > len(c) / 2]
    if not words or max(words) < 1 or not nums:
        return {}
    name = words.index(max(words))
    return {"name": name, "qty": nums[-1]}

def to_records(table):
    hi, m = -1, {}
    for i, row in enumerate(table[:30]):
        got = _map_header(row)
        if "name" in got and "qty" in got:
            hi, m = i, got
            break
    if hi < 0:
        m = _guess(table)
    if not m:
        raise FileProblem("We could not find a list of item names with quantities in this file.")
    hdr = [_norm(c) for c in table[hi]] if hi >= 0 else None
    recs, section = [], ""
    for ri, r in enumerate(table[hi + 1:], start=hi + 2):
        cells = [str(c).strip() for c in r if c not in (None, "")]
        rec = {k: (r[i] if i < len(r) else None) for k, i in m.items()}
        name = str(rec.get("name") or "").strip()
        if not name or [_norm(c) for c in r] == hdr or re.match(r"(sub ?|grand )?total", _norm(name)):
            continue
        if len(cells) == 1:          # a lone title inside the list is a section: use it as the category
            section = name.title()
            continue
        rec["category"] = rec.get("category") or section
        number = _amount(rec.get("qty"))
        rec["qty"] = rec.get("qty") if number is None else number
        recs.append({"row": ri, **rec})
    if hi < 0 and len(recs) > 1 and not isinstance(_amount(recs[0]["qty"]), str):
        recs = recs[1:]          # the first line was a heading we did not recognise
    if not recs:
        raise FileProblem("We found the headings but no item rows.")
    if len(recs) > MAX_ROWS:
        raise FileProblem("The file has more than %d rows. Split it into smaller files." % MAX_ROWS)
    return recs

def preview(recs, existing_codes, category_names, items=()):
    by_name = {}
    for i in items:
        by_name.setdefault((_norm(i["name"]), _norm(i["unit"])), []).append(i["code"])
    existing = {c.upper() for c in existing_codes}
    known = {re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-") for n in category_names}
    seen, rows, ok, newcats = set(), [], [], {}
    for rec in recs:
        clean, errs = validate_item(rec, from_import=True)
        same = by_name.get((_norm(clean["name"]), _norm(clean["unit"])))
        if same:
            clean["update"] = same.pop(0)
            clean["code"] = clean["update"]
        code = clean["code"]
        if not same and "update" not in clean and code and "code" not in errs:
            if code in existing:
                errs["code"] = "Code already exists in inventory."
            elif code in seen:
                errs["code"] = "Duplicate code in this file."
            else:
                seen.add(code)
        rows.append({"row": rec["row"], "d": clean, "errors": list(errs.values()), "status": "error" if errs else "ok"})
        if not errs:
            ok.append(clean)
            slug = re.sub(r"[^a-z0-9]+", "-", clean["category"].lower()).strip("-")
            if slug not in known and "update" not in clean:
                newcats.setdefault(slug, clean["category"])
    return {"rows": rows, "ok": ok, "new_categories": list(newcats.values()),
            "total": len(rows), "ready": len(ok), "problems": len(rows) - len(ok)}
