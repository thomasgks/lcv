# Copyright (c) 2025, PrintTechs and contributors
# For license information, please see license.txt

import json
import frappe
from frappe.utils import flt

# ==================== LCV ====================


@frappe.whitelist()
def get_purchase_receipts_query(shipment_no, allocation_type=None, applies_to_supplier=None):
    """
    Fetch submitted Purchase Receipts (and their Purchase Returns) linked to
    a Shipment Number.

    A document is included if EITHER:
      - its own custom_shipment_no matches the shipment, OR
      - it is a Return (return_against) of a document whose custom_shipment_no
        matches the shipment
    This second condition ensures Purchase Returns are always picked up even
    if custom_shipment_no was not copied onto the return document itself.

    Returns rows for the purchase_receipts child table, including is_return
    (used by the client to set custom_document_category).
    """
    params = {"shipment_no": shipment_no}

    supplier_filter = ""
    if allocation_type == "Supplier Specific" and applies_to_supplier:
        supplier_filter = "AND pr.supplier = %(applies_to_supplier)s"
        params["applies_to_supplier"] = applies_to_supplier

    return frappe.db.sql(
        f"""
        SELECT
            pr.`name`             AS `receipt_document`,
            'Purchase Receipt'    AS `receipt_document_type`,
            pr.`supplier`,
            pr.`grand_total`,
            pr.`posting_date`,
            pr.`is_return`
        FROM `tabPurchase Receipt` AS pr
        WHERE pr.docstatus = 1
          {supplier_filter}
          AND (
                pr.custom_shipment_no = %(shipment_no)s
                OR pr.return_against IN (
                    SELECT name FROM `tabPurchase Receipt`
                    WHERE docstatus = 1 AND custom_shipment_no = %(shipment_no)s
                )
          )
        ORDER BY pr.`posting_date` ASC, pr.`is_return` ASC
        """,
        params,
        as_dict=True,
    )


@frappe.whitelist()
def get_purchase_invoice_items_query(shipment_no, allocation_type=None, applies_to_supplier=None):
    """
    Fetch Purchase Invoice service line items for a Shipment Number,
    filtered by allocation mode, excluding individual invoice ITEM ROWS
    already used in a submitted Landed Cost Voucher.

    NOTE: "already used" is tracked per Purchase Invoice Item row
    (via `purchase_invoice_item`, the row's own docname), not per
    Purchase Invoice. A single invoice can carry service lines for
    several suppliers (one row each, distinguished by
    custom_applies_to_supplier) -- e.g. a shared commission invoice
    split across AMY / DEZHOU DODO / GUANGDONG KEVIN. Excluding the
    whole invoice as soon as ONE of its rows is consumed by one
    supplier's LCV would wrongly hide the still-unused rows that
    belong to every other supplier. Row-level tracking lets each
    supplier's own line be picked up independently.
    """

    conditions = [
        "pi.docstatus = 1",
        "item.custom_include_item_in_lcv = 1",
        "pitem.stock_uom = 'SERVICE'",
        "pitem.custom_shipment_no = %(shipment_no)s",
    ]
    params = {"shipment_no": shipment_no}

    if allocation_type == "Supplier Specific" and applies_to_supplier:
        conditions.append("pitem.custom_applies_to_supplier = %(applies_to_supplier)s")
        params["applies_to_supplier"] = applies_to_supplier
    else:
        conditions.append(
            "(pitem.custom_applies_to_supplier IS NULL OR pitem.custom_applies_to_supplier = '')"
        )

    rows = frappe.db.sql(
        f"""
        SELECT
            pi.`name`               AS `purchase_invoice_no`,
            pitem.`name`            AS `purchase_invoice_item`,
            pitem.`item_code`       AS `item_code`,
            pitem.`item_name`       AS `item_name`,
            pitem.`expense_account` AS `expense_account`,
            pi.`currency`           AS `currency`,
            pi.`conversion_rate`    AS `exchange_rate`,
            pitem.`amount`          AS `amount`,
            pitem.`base_amount`     AS `base_amount`
        FROM `tabPurchase Invoice Item` AS pitem
        INNER JOIN `tabPurchase Invoice` AS pi
            ON pitem.parent = pi.`name`
        INNER JOIN `tabItem` AS item
            ON pitem.item_code = item.`name`
        WHERE {' AND '.join(conditions)}
        ORDER BY pi.`name`, pitem.`idx` ASC
        """,
        params,
        as_dict=True,
    )

    if not rows:
        return {"items": [], "skipped": []}

    candidate_item_names = list({r["purchase_invoice_item"] for r in rows})

    already_used = frappe.db.sql(
        """
        SELECT DISTINCT
            lctc.`custom_purchase_invoice_item` AS `purchase_invoice_item`,
            lctc.`custom_purchase_invoice_no`   AS `purchase_invoice_no`,
            lctc.`parent`                       AS `lcv_name`
        FROM `tabLanded Cost Taxes and Charges` AS lctc
        INNER JOIN `tabLanded Cost Voucher` AS lcv
            ON lctc.parent = lcv.`name`
        WHERE lcv.docstatus = 1
          AND lctc.`custom_purchase_invoice_item` IN ({placeholders})
        """.format(placeholders=", ".join(["%s"] * len(candidate_item_names))),
        tuple(candidate_item_names),
        as_dict=True,
    )

    used_map = {r["purchase_invoice_item"]: r for r in already_used if r["purchase_invoice_item"]}
    used_item_names = set(used_map.keys())

    allowed = [r for r in rows if r["purchase_invoice_item"] not in used_item_names]

    rows_by_item_name = {r["purchase_invoice_item"]: r for r in rows}
    skipped = [
        {
            "purchase_invoice_no": rows_by_item_name[pi_item]["purchase_invoice_no"],
            "item_name": rows_by_item_name[pi_item]["item_name"],
            "lcv_name": used_map[pi_item]["lcv_name"],
        }
        for pi_item in used_item_names
        if pi_item in rows_by_item_name
    ]

    return {"items": allowed, "skipped": skipped}


# ==================== Rounding fix (Debit != Credit on submit) ====================


def fix_landed_cost_rounding_per_receipt(doc, method=None):
    """
    doc_events["Landed Cost Voucher"]["validate"] handler.

    Root cause of "Debit and Credit not equal for Purchase Receipt #...":

    Core ERPNext's own charge distribution
    (erpnext/stock/doctype/landed_cost_voucher/landed_cost_voucher.py,
    set_applicable_charges_on_item) rounds every item row's
    applicable_charges to currency precision, then reconciles the
    rounding drift by adding the leftover diff to the LAST row of
    self.get("items") -- the last row of the WHOLE table, irrespective
    of which Purchase Receipt it belongs to:

        if total_charges != self.total_taxes_and_charges:
            diff = self.total_taxes_and_charges - total_charges
            self.get("items")[item_count - 1].applicable_charges += diff

    This app deliberately pulls every Purchase Receipt under a Shipment
    into one Landed Cost Voucher, so an LCV routinely covers several
    receipts. Core's fix-up only ever lands on whichever receipt
    happens to own the last item row -- every OTHER receipt keeps its
    own small per-item rounding leftover (a few cents, growing with the
    number of item rows, e.g. the observed 0.72 across ~40 rows).
    Frappe checks Debit == Credit separately for each source document
    when posting GL entries, so that other receipt fails to submit.

    Fix: re-run the same reconciliation, but scoped to each
    receipt_document group instead of the whole table, so every
    individual receipt's own applicable_charges subtotal ties out to
    the cent. Groups still partition the same total_taxes_and_charges
    core already computed, so the voucher-level total is unaffected.

    Runs on `validate`, which Frappe always calls after the DocType
    controller's own validate() (and therefore after core has already
    set the per-item applicable_charges) and always before on_submit()
    builds the GL entries -- for both Save and Submit.
    """
    if doc.doctype != "Landed Cost Voucher":
        return

    if doc.get("distribute_charges_based_on") == "Distribute Manually":
        return

    items = doc.get("items") or []
    if not doc.get("taxes") or not items:
        return

    total_taxes_and_charges = flt(doc.get("total_taxes_and_charges"))
    if not total_taxes_and_charges:
        return

    based_on_field = frappe.scrub(doc.distribute_charges_based_on)  # "qty" or "amount"

    total_item_cost = sum(flt(item.get(based_on_field)) for item in items)
    if not total_item_cost:
        return

    groups = {}
    for item in items:
        key = (item.get("receipt_document_type"), item.get("receipt_document"))
        groups.setdefault(key, []).append(item)

    for key, group_items in groups.items():
        if key == (None, None):
            continue

        precision = group_items[-1].precision("applicable_charges")
        group_basis = sum(flt(item.get(based_on_field)) for item in group_items)

        target = flt(
            group_basis * total_taxes_and_charges / total_item_cost,
            precision,
        )
        actual = flt(sum(flt(item.applicable_charges) for item in group_items), precision)
        diff = flt(target - actual, precision)

        if diff:
            group_items[-1].applicable_charges = flt(
                flt(group_items[-1].applicable_charges) + diff, precision
            )


@frappe.whitelist()
def get_return_qty_map(purchase_receipts):
    """
    For the given Purchase Receipt(s), return each item line's
    (item_code, rate, qty, returned_qty) so the client can match it against
    rows already fetched by ERPNext's own 'Get Items From Purchase Receipts'
    logic (matched on item_code + rate + qty, which mirrors what core copies
    onto the Landed Cost Item row untouched) and net out return quantity
    client-side, without needing to know core's internal reference fields.

    Args:
        purchase_receipts: JSON list of Purchase Receipt names (actual
            receipts only, not Return documents).

    Returns: list of dicts: item_code, rate, qty, return_qty
    """
    if isinstance(purchase_receipts, str):
        purchase_receipts = json.loads(purchase_receipts)

    if not purchase_receipts:
        return []

    placeholders = ", ".join(["%s"] * len(purchase_receipts))
    return frappe.db.sql(
        f"""
        SELECT
            pri.`item_code`  AS `item_code`,
            pri.`rate`       AS `rate`,
            pri.`qty`        AS `qty`,
            IFNULL(pri.`returned_qty`, 0) AS `return_qty`
        FROM `tabPurchase Receipt Item` AS pri
        INNER JOIN `tabPurchase Receipt` AS pr
            ON pri.parent = pr.`name`
        WHERE pr.docstatus = 1
          AND pr.is_return = 0
          AND pri.parent IN ({placeholders})
        """,
        tuple(purchase_receipts),
        as_dict=True,
    )



import frappe

@frappe.whitelist()
def get_shipment_suppliers(shipment_no):
    if not shipment_no:
        return []
    
    # جلب الموردين من إيصالات الاستلام المرتبطة بالشحنة في Landed Cost Purchase Receipt
    suppliers = frappe.db.sql("""
        SELECT DISTINCT tpr.supplier 
        FROM `tabPurchase Receipt` tpr
        JOIN `tabLanded Cost Purchase Receipt` lpr ON tpr.name = lpr.receipt_document
        WHERE lpr.parent = %s AND tpr.supplier IS NOT NULL
    """, (shipment_no,), as_dict=True)
    
    # محاولة بديلة آمنة عبر الحقل المخصص إن وجد دون حدوث خطأ
    if not suppliers:
        try:
            suppliers = frappe.db.sql("""
                SELECT DISTINCT supplier 
                FROM `tabPurchase Receipt` 
                WHERE custom_shipment_no = %s AND docstatus < 2 AND supplier IS NOT NULL
            """, (shipment_no,), as_dict=True)
        except Exception:
            pass
        
    return [s.supplier for s in suppliers if s and s.get("supplier")]
