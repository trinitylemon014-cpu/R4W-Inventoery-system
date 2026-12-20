"""Sample rows used only when UI_PREVIEW=1, so the design can be reviewed
before the Turso queries are connected. Production returns empty data."""
import os

PREVIEW = os.environ.get("UI_PREVIEW", "0") == "1"

def _p(v, empty):
    return v if PREVIEW else empty

def items():
    return _p([
        ("RF001", "Sewing Machine", "Equipment", 12, "In Stock"),
        ("RF002", "Fabric Roll", "Fabric", 50, "In Stock"),
        ("RF003", "Thread Spools", "Material", 200, "In Stock"),
        ("RF004", "Scissors", "Tool", 8, "Low Stock"),
        ("RF005", "Measuring Tape", "Tool", 0, "Out of Stock"),
    ], [])

def stats():
    return _p({"total": 1250, "available": 987, "issued": 245, "low": 18,
               "workers": 24, "pending": 6}, {"total": 0, "available": 0, "issued": 0, "low": 0, "workers": 0, "pending": 0})

def movement():
    labels = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
    return {"labels": labels,
            "received": _p([60, 85, 70, 95, 80, 110], [0]*6),
            "issued": _p([40, 55, 62, 70, 58, 90], [0]*6)}

def distribution():
    return _p([("Available", 68), ("Issued", 20), ("Damaged", 7), ("Other", 5)], [])

def categories():
    return _p([("Equipment", 35), ("Materials", 30), ("Supplies", 20), ("Other", 15)], [])

def top_items():
    return _p([("Fabric", 120), ("Thread", 100), ("Tools", 75), ("Others", 50)], [])

def damaged():
    return _p([("Sewing Machine", 1, "Physical Damage", "24/03/2025", "Pending"),
               ("Fabric Roll", 2, "Water Damage", "23/03/2025", "Approved"),
               ("Thread Spools", 5, "Defective", "22/03/2025", "Approved")], [])

def returns():
    return _p([("Fabric Roll", 3, "Good", "23/03/2025", "Approved"),
               ("Thread Spools", 1, "Damaged", "22/03/2025", "Under Review")], [])

def users():
    return _p([("Admin User", "admin@rfw.org", "Admin", "Active"),
               ("Grace Wanjiru", "grace@rfw.org", "Worker", "Active"),
               ("Mary Njeri", "mary@rfw.org", "Worker", "Active")], [])

def audit():
    return _p([("Admin", "Added inventory item", "24/03/2025 10:45 AM"),
               ("Sarah", "Requested 5 rolls of Fabric", "24/03/2025 09:12 AM"),
               ("Admin", "Approved request #123", "24/03/2025 08:50 AM")], [])

def requests():
    return _p([("#123", "Fabric Roll", 5, "Tailoring class", "Kampala training centre", "Approved"),
               ("#124", "Thread Spools", 10, "Workshop", "Mukono outreach site", "Pending")], [])

def activity():
    return _p([("Your request for Sewing Thread was approved", "Today, 10:24 AM"),
               ("You collected 5 rolls of Fabric", "Today, 09:15 AM")], [])

def worker_stats():
    return _p({"available": 120, "requests": 2, "issued": 15, "returns": 1},
              {"available": 0, "requests": 0, "issued": 0, "returns": 0})
