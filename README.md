# Ride for a Woman – Inventory (UI layer)
    pip install -r requirements.txt
    UI_PREVIEW=1 python run.py      # sample rows, for design review only
    python run.py                   # real mode: pages show empty states
Admin view: /switch/admin · Worker view: /switch/worker.
Design: app/static/css/app.css (tokens in :root). Breakpoints: 1199 / 991 (sidebar becomes drawer) / 767 (tables become cards) / 479.
