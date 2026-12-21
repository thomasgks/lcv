# Copyright (c) 2025, PrintTechs and contributors
# For license information, please see license.txt

from . import __version__ as app_version  # noqa

app_name = "lcv"
app_title = "Landed Cost Voucher Customization"
app_publisher = "Printechs"
app_description = "Landed Cost Voucher Customization"
app_email = "thomas@printechs.com"
app_license = "mit"

# ── App Install / Uninstall Hooks ────────────────────────────────────────────
# after_install  : creates all custom fields, marks them system_generated
# after_uninstall: removes all custom fields cleanly

after_install = "lcv.install.after_install"
after_uninstall = "lcv.install.after_uninstall"

# ── DocType JS ───────────────────────────────────────────────────────────────
# Extend standard ERPNext DocType forms with custom JS.
# Files served from lcv/public/js/ — loaded automatically when form opens.

doctype_js = {
    "Landed Cost Voucher": "public/js/landed_cost_voucher.js",
    "Purchase Invoice": "public/js/purchase_invoice.js",
}

# ── Fixtures ─────────────────────────────────────────────────────────────────
# Only DocTypes (Shipment Master + Shipment PO Detail) are exported as fixtures.
# Custom Fields are NOT in fixtures — they are managed entirely by install.py
# and are protected with is_system_generated = 1.

fixtures = [
    {
        "dt": "DocType",
        "filters": [["module", "=", "Landed Cost Voucher Customization"]],
    },
]

# ── Doc Events ───────────────────────────────────────────────────────────────
# Fixes a core ERPNext rounding gap: when one LCV covers several Purchase
# Receipts (this app's normal use), core's own rounding-correction on
# applicable_charges only ever lands on the LAST item row of the whole
# table, leaving every other receipt with a small leftover that fails
# Frappe's per-document Debit == Credit check on submit ("Debit and
# Credit not equal for Purchase Receipt #...."). See api.py for details.
doc_events = {
    "Landed Cost Voucher": {
        "validate": "lcv.api.fix_landed_cost_rounding_per_receipt",
    },
}

# ── Scheduled Tasks ──────────────────────────────────────────────────────────
# scheduler_events = {
#     "daily": ["lcv.tasks.daily"]
# }
