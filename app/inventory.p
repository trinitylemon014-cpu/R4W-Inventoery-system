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
    if n != n.to_integral_value() or n < 0 or n > 10_000_000:
        return None, "%s must be a whole number of 0 or more." % label
    return int(n), None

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
    if ext == "xls":
        raise FileProblem("Old Excel (.xls) files are not supported. Open it in Excel and save it as .xlsx or .csv.")
    if ext not in ("csv", "xlsx", "pdf"):
        raise FileProblem("Upload a .csv, .xlsx or .pdf file.")
    if not data:
        raise FileProblem("The file is empty.")
    if ext == "xlsx":
        if not data.startswith(b"PK"):
            raise FileProblem("This does not look like a real Excel (.xlsx) file.")
        return _xlsx(data), None
    if ext == "pdf":
        if not data.startswith(b"%PDF"):
            raise FileProblem("This does not look like a real PDF file.")
        return _pdf(data)
    return _csv(data), None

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

def _map_header(row):
    m, used = {}, set()
    norm = [_norm(c) for c in row]
    for key, names in ALIASES.items():
        for i, h in enumerate(norm):
            if i not in used and h in names:
                m[key] = i
                used.add(i)
                break
    return m

def to_records(table):
    hi, m = None, {}
    for i, row in enumerate(table[:15]):
        m = _map_header(row)
        if "name" in m and "qty" in m:
            hi = i
            break
    if hi is None:
        found = [str(c).strip() for c in (table[0] if table else []) if str(c or "").strip()]
        raise FileProblem("We could not find the required columns “Item Name” and “Quantity”. "
                          "Columns we found: %s. Download the template to see the expected layout."
                          % (", ".join(found[:10]) or "none"))
    hdr = [_norm(c) for c in table[hi]]
    recs = []
    for ri, r in enumerate(table[hi + 1:], start=hi + 2):
        if not any(str(c if c is not None else "").strip() for c in r):
            continue
        if [_norm(c) for c in r] == hdr:      # repeated header row (common in PDFs)
            continue
        recs.append({"row": ri, **{k: (r[i] if i < len(r) else None) for k, i in m.items()}})
    if not recs:
        raise FileProblem("The file has column headings but no item rows.")
    if len(recs) > MAX_ROWS:
        raise FileProblem("The file has more than %d rows. Split it into smaller files." % MAX_ROWS)
    return recs

def preview(recs, existing_codes, category_names):
    existing = {c.upper() for c in existing_codes}
    known = {re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-") for n in category_names}
    seen, rows, ok, newcats = set(), [], [], {}
    for rec in recs:
        clean, errs = validate_item(rec, from_import=True)
        code = clean["code"]
        if code and "code" not in errs:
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
            if slug not in known:
                newcats.setdefault(slug, clean["category"])
    return {"rows": rows, "ok": ok, "new_categories": list(newcats.values()),
            "total": len(rows), "ready": len(ok), "problems": len(rows) - len(ok)}
