# Copyright (c) 2025, PrintTechs and contributors
# For license information, please see license.txt

"""
install.py -- Creates all LCV custom fields on app install.

Fields are marked is_system_generated = 1 intentionally: users cannot
delete them from the ERPNext UI. They can only be removed by uninstalling
the lcv app.

Called automatically on: bench --site <site> install-app lcv
Run manually with:       bench --site <site> execute lcv.install.after_install
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

PROTECTED_FIELD_NAMES = [
    "Purchase Receipt-custom_shipment_no",
    "Purchase Invoice-custom_shipment_no",
    "Purchase Invoice Item-custom_shipment_no",
    "Purchase Invoice Item-custom_applies_to_supplier",
    "Landed Cost Voucher-custom_shipment_no",
    "Landed Cost Voucher-custom_allocation_type",
    "Landed Cost Voucher-custom_applies_to_supplier",
    "Landed Cost Voucher-get_purchase_receipts",
    "Landed Cost Voucher-custom_section_break_y3zup",
    "Landed Cost Voucher-custom_total",
    "Landed Cost Voucher-custom_deduct_return_qty",
    "Landed Cost Voucher-custom_get_items_net_of_returns",
    "Item-custom_include_item_in_lcv",
    "Landed Cost Item-custom_landed_cost",
    "Landed Cost Item-custom_received_qty",
    "Landed Cost Item-custom_return_qty",
    "Landed Cost Item-custom_net_qty",
    "Landed Cost Taxes and Charges-custom_purchase_invoice_no",
    "Landed Cost Taxes and Charges-custom_purchase_invoice_item",
    "Landed Cost Taxes and Charges-custom_item_code",
    "Landed Cost Taxes and Charges-custom_item_name",
    "Landed Cost Purchase Receipt-custom_document_category",
]


def after_install():
    create_lcv_custom_fields()
    _apply_doctype_flags()
    frappe.db.commit()
    frappe.clear_cache()
    print("LCV custom fields installed successfully.")


def after_uninstall():
    """Remove all LCV custom fields when app is uninstalled."""
    for field_name in PROTECTED_FIELD_NAMES:
        if frappe.db.exists("Custom Field", field_name):
            frappe.db.set_value("Custom Field", field_name, "is_system_generated", 0)
            frappe.delete_doc("Custom Field", field_name, ignore_permissions=True)
            print(f"  Removed {field_name}")

    frappe.db.commit()
    frappe.clear_cache()
    print("LCV custom fields removed.")


def _apply_doctype_flags():
    """Apply DocType-level flags that may not be picked up from JSON on reload."""
    frappe.db.set_value("DocType", "Shipment Master", "allow_import", 1)
    print("  Shipment Master: allow_import enabled.")


def create_lcv_custom_fields():
    custom_fields = {

        # -- Purchase Receipt --------------------------------------------------
        "Purchase Receipt": [
            {
                "fieldname": "custom_shipment_no",
                "fieldtype": "Link",
                "options": "Shipment Master",
                "label": "Shipment Number",
                "insert_after": "supplier",
                "module": "Landed Cost Voucher Customization",
                "in_standard_filter": 1,
                "search_index": 1,
                "bold": 0,
                "print_hide": 0,
                "reqd": 0,
            }
        ],

        # -- Purchase Invoice --------------------------------------------------
        "Purchase Invoice": [
            {
                "fieldname": "custom_shipment_no",
                "fieldtype": "Link",
                "options": "Shipment Master",
                "label": "Shipment Number",
                "insert_after": "supplier",
                "module": "Landed Cost Voucher Customization",
                "in_standard_filter": 1,
                "search_index": 1,
                "bold": 0,
                "print_hide": 0,
                "reqd": 0,
            }
        ],

        # -- Purchase Invoice Item (child table) -------------------------------
        "Purchase Invoice Item": [
            {
                "fieldname": "custom_shipment_no",
                "fieldtype": "Link",
                "options": "Shipment Master",
                "label": "Shipment Number",
                "insert_after": "purchase_order",
                "module": "Landed Cost Voucher Customization",
                "fetch_from": "parent.custom_shipment_no",
                "fetch_if_empty": 1,
                "in_list_view": 0,
                "search_index": 1,
                "read_only": 0,
                "print_hide": 1,
                "reqd": 0,
            },
            {
                "fieldname": "custom_applies_to_supplier",
                "fieldtype": "Link",
                "options": "Supplier",
                "label": "Applies To Supplier (LCV)",
                "insert_after": "custom_shipment_no",
                "module": "Landed Cost Voucher Customization",
                "search_index": 1,
                "print_hide": 1,
                "reqd": 0,
                "description": "Leave blank for shared shipment expenses. Set the goods supplier if this charge applies only to that supplier's items.",
            },
        ],

        # -- Landed Cost Voucher -------------------------------------------------
        "Landed Cost Voucher": [
            {
                "fieldname": "custom_shipment_no",
                "fieldtype": "Link",
                "options": "Shipment Master",
                "label": "Shipment Number",
                "insert_after": "company",
                "module": "Landed Cost Voucher Customization",
                "in_standard_filter": 1,
                "search_index": 1,
                "bold": 1,
                "print_hide": 0,
                "reqd": 0,
            },
            {
                "fieldname": "custom_allocation_type",
                "fieldtype": "Select",
                "options": "Shared\nSupplier Specific",
                "default": "Shared",
                "label": "Allocation Type",
                "insert_after": "custom_shipment_no",
                "module": "Landed Cost Voucher Customization",
                "in_standard_filter": 1,
                "print_hide": 0,
                "reqd": 0,
            },
            {
                "fieldname": "custom_applies_to_supplier",
                "fieldtype": "Link",
                "options": "Supplier",
                "label": "Applies To Supplier",
                "insert_after": "custom_allocation_type",
                "module": "Landed Cost Voucher Customization",
                "depends_on": "eval:doc.custom_allocation_type=='Supplier Specific'",
                "mandatory_depends_on": "eval:doc.custom_allocation_type=='Supplier Specific'",
                "search_index": 1,
                "print_hide": 0,
                "reqd": 0,
            },
            {
                "fieldname": "get_purchase_receipts",
                "fieldtype": "Button",
                "label": "Get Purchase Receipts",
                "insert_after": "custom_applies_to_supplier",
                "module": "Landed Cost Voucher Customization",
                "print_hide": 1,
                "reqd": 0,
            },
            {
                # NEW: controls whether item-fetch subtracts returned_qty
                "fieldname": "custom_deduct_return_qty",
                "fieldtype": "Check",
                "label": "Deduct Purchase Return Qty",
                "default": "1",
                "insert_after": "get_purchase_receipts",
                "module": "Landed Cost Voucher Customization",
                "description": "When checked, item quantities fetched for cost distribution are net of any Purchase Return qty (qty - returned_qty). Uncheck to distribute across the full received quantity.",
                "print_hide": 0,
                "reqd": 0,
            },
            {
                # NEW: our own controlled item-fetch, net of returns
                "fieldname": "custom_get_items_net_of_returns",
                "fieldtype": "Button",
                "label": "Get Items (Net of Returns)",
                "insert_after": "custom_deduct_return_qty",
                "module": "Landed Cost Voucher Customization",
                "print_hide": 1,
                "reqd": 0,
            },
            {
                "fieldname": "custom_section_break_y3zup",
                "fieldtype": "Section Break",
                "label": "",
                "insert_after": "amended_from",
                "module": "Landed Cost Voucher Customization",
                "print_hide": 0,
                "reqd": 0,
            },
            {
                "fieldname": "custom_total",
                "fieldtype": "Currency",
                "label": "Total",
                "insert_after": "custom_section_break_y3zup",
                "module": "Landed Cost Voucher Customization",
                "read_only": 0,
                "print_hide": 0,
                "reqd": 0,
            },
        ],

        # -- Item Master ---------------------------------------------------------
        "Item": [
            {
                "fieldname": "custom_include_item_in_lcv",
                "fieldtype": "Check",
                "label": "Include Item in LCV",
                "insert_after": "is_stock_item",
                "module": "Landed Cost Voucher Customization",
                "default": "0",
                "print_hide": 1,
                "reqd": 0,
            }
        ],

        # -- Landed Cost Item (items child table on LCV) --------------------------
        "Landed Cost Item": [
            {
                "fieldname": "custom_landed_cost",
                "fieldtype": "Currency",
                "label": "Landed Cost",
                "insert_after": "applicable_charges",
                "module": "Landed Cost Voucher Customization",
                "read_only": 1,
                "in_list_view": 1,
                "print_hide": 0,
                "reqd": 0,
            },
            {
                # NEW: original received qty, before return deduction
                "fieldname": "custom_received_qty",
                "fieldtype": "Float",
                "label": "Received Qty",
                "insert_after": "qty",
                "module": "Landed Cost Voucher Customization",
                "read_only": 1,
                "in_list_view": 0,
                "print_hide": 1,
                "reqd": 0,
            },
            {
                # NEW: requested "Return Qty" column
                "fieldname": "custom_return_qty",
                "fieldtype": "Float",
                "label": "Return Qty",
                "insert_after": "custom_received_qty",
                "module": "Landed Cost Voucher Customization",
                "read_only": 1,
                "in_list_view": 1,
                "print_hide": 0,
                "reqd": 0,
            },
            {
                # NEW: requested "Net Qty" column
                "fieldname": "custom_net_qty",
                "fieldtype": "Float",
                "label": "Net Qty",
                "insert_after": "custom_return_qty",
                "module": "Landed Cost Voucher Customization",
                "read_only": 1,
                "in_list_view": 1,
                "print_hide": 0,
                "reqd": 0,
            },
        ],

        # -- Landed Cost Taxes and Charges (taxes child table on LCV) -----------
        "Landed Cost Taxes and Charges": [
            {
                "fieldname": "custom_purchase_invoice_no",
                "fieldtype": "Link",
                "options": "Purchase Invoice",
                "label": "Purchase Invoice No",
                "insert_after": "description",
                "module": "Landed Cost Voucher Customization",
                "in_list_view": 1,
                "search_index": 1,
                "read_only": 0,
                "print_hide": 0,
                "reqd": 0,
            },
            {
                "fieldname": "custom_item_code",
                "fieldtype": "Link",
                "options": "Item",
                "label": "Item Code",
                "insert_after": "custom_purchase_invoice_no",
                "module": "Landed Cost Voucher Customization",
                "in_list_view": 1,
                "search_index": 0,
                "read_only": 0,
                "print_hide": 0,
                "reqd": 0,
            },
            {
                "fieldname": "custom_item_name",
                "fieldtype": "Data",
                "label": "Item Name",
                "insert_after": "custom_item_code",
                "module": "Landed Cost Voucher Customization",
                "fetch_from": "custom_item_code.item_name",
                "in_list_view": 1,
                "read_only": 1,
                "print_hide": 0,
                "reqd": 0,
            },
            {
                # NEW: the source Purchase Invoice Item row's own docname
                # (pitem.name), not just the parent invoice. Lets
                # get_purchase_invoice_items_query() track "already used"
                # per invoice LINE instead of per whole invoice, so a
                # multi-supplier invoice's still-unused lines stay
                # available to other suppliers' LCVs. Mirrors core's own
                # Landed Cost Item.purchase_receipt_item field, which is
                # also a plain Data row-reference, not a Link.
                "fieldname": "custom_purchase_invoice_item",
                "fieldtype": "Data",
                "label": "Purchase Invoice Item Row",
                "insert_after": "custom_item_name",
                "module": "Landed Cost Voucher Customization",
                "hidden": 1,
                "read_only": 1,
                "print_hide": 1,
                "reqd": 0,
            },
        ],

        # -- Landed Cost Purchase Receipt (purchase_receipts child table) -------
        "Landed Cost Purchase Receipt": [
            {
                # NEW: distinguishes normal receipts vs return documents
                "fieldname": "custom_document_category",
                "fieldtype": "Select",
                "options": "Purchase Receipt\nPurchase Return",
                "label": "Type",
                "insert_after": "receipt_document",
                "module": "Landed Cost Voucher Customization",
                "read_only": 1,
                "in_list_view": 1,
                "print_hide": 0,
                "reqd": 0,
            }
        ],
    }

    create_custom_fields(custom_fields, update=True)

    # -- Protect all fields: users cannot delete from UI -----------------------
    names_sql = ", ".join([f"'{n}'" for n in PROTECTED_FIELD_NAMES])
    frappe.db.sql(f"""
        UPDATE `tabCustom Field`
        SET is_system_generated = 1
        WHERE name IN ({names_sql})
    """)

    frappe.db.commit()
    print(f"  All {len(PROTECTED_FIELD_NAMES)} custom fields created and protected.")