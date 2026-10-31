# Copyright (c) 2025, PrintTechs and contributors
# For license information, please see license.txt

import json
import frappe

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
    filtered by allocation mode, excluding invoices already used in a
    submitted Landed Cost Voucher.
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

    candidate_pi_names = list({r["purchase_invoice_no"] for r in rows})

    already_used = frappe.db.sql(
        """
        SELECT DISTINCT
            lctc.`custom_purchase_invoice_no` AS `purchase_invoice_no`,
            lctc.`parent`                     AS `lcv_name`
        FROM `tabLanded Cost Taxes and Charges` AS lctc
        INNER JOIN `tabLanded Cost Voucher` AS lcv
            ON lctc.parent = lcv.`name`
        WHERE lcv.docstatus = 1
          AND lctc.`custom_purchase_invoice_no` IN ({placeholders})
        """.format(placeholders=", ".join(["%s"] * len(candidate_pi_names))),
        tuple(candidate_pi_names),
        as_dict=True,
    )

    used_pi_map = {r["purchase_invoice_no"]: r["lcv_name"] for r in already_used}
    used_pi_names = set(used_pi_map.keys())

    allowed = [r for r in rows if r["purchase_invoice_no"] not in used_pi_names]
    skipped = [
        {"purchase_invoice_no": pi, "lcv_name": used_pi_map[pi]}
        for pi in used_pi_names
    ]

    return {"items": allowed, "skipped": skipped}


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