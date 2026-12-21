# Copyright (c) 2025, PrintTechs and contributors
# For license information, please see license.txt

"""
Patch: link_taxes_to_invoice_item
Runs automatically on: bench --site <site> migrate

1. Creates the new "Landed Cost Taxes and Charges.custom_purchase_invoice_item"
   field (fixes the "already used" check in get_purchase_invoice_items_query
   incorrectly excluding a WHOLE multi-supplier Purchase Invoice as soon as
   one supplier's line from it was used in a submitted LCV).

2. Best-effort backfill: for Landed Cost Taxes and Charges rows that
   already exist (created before this fix), fill in
   custom_purchase_invoice_item by matching back to the source Purchase
   Invoice Item on (parent invoice, item_code, amount). This is a
   heuristic -- if an invoice happens to have two lines with the exact
   same item_code AND amount, the match is ambiguous and the first one
   found (by row idx) is used. Rows that can't be matched are left blank;
   they simply won't participate in the new row-level "already used"
   guard (the invoice-level bug they were affected by is gone either way
   going forward, since every row fetched from now on gets this field set
   correctly at fetch time).
"""

import frappe


def execute():
    from lcv.install import create_lcv_custom_fields

    create_lcv_custom_fields()
    frappe.db.commit()

    _backfill_existing_rows()
    frappe.db.commit()


def _backfill_existing_rows():
    rows = frappe.db.sql(
        """
        SELECT lctc.name, lctc.custom_purchase_invoice_no, lctc.custom_item_code, lctc.amount
        FROM `tabLanded Cost Taxes and Charges` AS lctc
        WHERE IFNULL(lctc.custom_purchase_invoice_no, '') != ''
          AND IFNULL(lctc.custom_purchase_invoice_item, '') = ''
        """,
        as_dict=True,
    )

    if not rows:
        return

    updated = 0
    skipped = 0

    for row in rows:
        candidates = frappe.db.sql(
            """
            SELECT pitem.name
            FROM `tabPurchase Invoice Item` AS pitem
            WHERE pitem.parent = %(parent)s
              AND pitem.item_code = %(item_code)s
              AND pitem.amount = %(amount)s
            ORDER BY pitem.idx ASC
            """,
            {
                "parent": row.custom_purchase_invoice_no,
                "item_code": row.custom_item_code,
                "amount": row.amount,
            },
            as_dict=True,
        )

        if not candidates:
            skipped += 1
            continue

        # Ambiguous match (same item_code + amount appears more than once
        # on the same invoice) -- take the first by idx; this only affects
        # the historical guard for old rows, not correctness of new fetches.
        frappe.db.set_value(
            "Landed Cost Taxes and Charges",
            row.name,
            "custom_purchase_invoice_item",
            candidates[0].name,
            update_modified=False,
        )
        updated += 1

    print(f"  custom_purchase_invoice_item backfilled on {updated} row(s); {skipped} left blank (no unique match).")
