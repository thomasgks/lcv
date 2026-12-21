# Copyright (c) 2026, Printechs / MAATC
# License: MIT
#
# "Purchase Report With Landed Costs" - Script Report
#
# Based on: Purchase Receipt
# Grouped by: Shipment Number + Supplier (one row per supplier per shipment -
#             a shipment with 3 suppliers produces 3 rows, all sharing the
#             same Shipment Number)
#
# ---------------------------------------------------------------------------
# HOW LANDED COST IS ACTUALLY COMPUTED (from the lcv app's own source)
# ---------------------------------------------------------------------------
# A shipment can have MORE THAN ONE Landed Cost Voucher against it:
#   - one "Shared" LCV (custom_allocation_type = "Shared") that pulls in every
#     supplier's Purchase Receipts for the shipment, so its charges get
#     distributed across all of them; and/or
#   - one or more "Supplier Specific" LCVs (custom_allocation_type =
#     "Supplier Specific", custom_applies_to_supplier = <supplier>) that only
#     include that one supplier's receipts, so 100% of their charges belong
#     to that supplier.
#
# Either way, core ERPNext already does the real distribution for us: every
# Landed Cost Item row (the LCV's "items" child table) carries the exact
# `applicable_charges` core allocated to it, tagged with the Purchase Receipt
# it came from (`receipt_document`). Summing `applicable_charges` by
# `receipt_document` - across every LCV linked to the shipment, shared and
# supplier-specific alike - gives the true landed cost per receipt with no
# guessing, and that is what `get_landed_costs_for_shipment()` does.
#
# The individual expense-head columns (Advance customs fees, etc.) are NOT
# stored per item by core - only the combined `applicable_charges` is. To
# still show a per-account breakdown, each Taxes and Charges row's amount is
# split across that LCV's items using the SAME ratio core already baked into
# `applicable_charges` (item.applicable_charges / total applicable_charges in
# that LCV) - so the breakdown is consistent with core's own distribution
# regardless of whether the LCV's "Distribute Charges Based On" was Qty,
# Amount, or Distribute Manually. Total Of Cost is taken directly from
# `applicable_charges` (exact); the per-account columns are this proportional
# breakdown of that same total, so the two will match to the cent bar
# ordinary rounding.
# ---------------------------------------------------------------------------
# OTHER CONFIRMED FIELDS
# ---------------------------------------------------------------------------
# - Purchase Receipt.custom_shipment_no / Landed Cost Voucher.custom_shipment_no
#   (Link -> Shipment Master) - confirmed from the app's fixtures/custom_field.json.
# - "No PO reference" (Quantity ADD) is still checked at Purchase Receipt Item
#   level (item.purchase_order) - the lcv app's own "Get Purchase Receipts"
#   pulls in every submitted receipt for the shipment regardless of whether it
#   has a PO, so ADD receipts are already covered by the cost calculation
#   above; this script only uses the PO-reference check to decide which
#   quantity/amount bucket (received vs ADD vs return) a receipt's own qty
#   goes into, which is a separate, reporting-only distinction.
# ---------------------------------------------------------------------------

import re

import frappe
from frappe import _
from frappe.utils import flt

PR_SHIPMENT_FIELD = "custom_shipment_no"
LCV_SHIPMENT_FIELD = "custom_shipment_no"


def execute(filters=None):
	filters = frappe._dict(filters or {})
	data, expense_columns = get_data(filters)
	columns = get_columns(expense_columns)
	return columns, data


def get_columns(expense_columns):
	columns = [
		{"label": _("Sr"), "fieldname": "sr", "fieldtype": "Int", "width": 50},
		{"label": _("Date"), "fieldname": "date", "fieldtype": "Date", "width": 95},
		{"label": _("Supplier"), "fieldname": "supplier", "fieldtype": "Data", "width": 150},
		{"label": _("Cost Center"), "fieldname": "cost_center", "fieldtype": "Link", "options": "Cost Center", "width": 110},
		{"label": _("Shipment Number"), "fieldname": "shipment_number", "fieldtype": "Data", "width": 140},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 90},
		{"label": _("Currency"), "fieldname": "currency", "fieldtype": "Data", "width": 80},
		{"label": _("Quantity received"), "fieldname": "qty_received", "fieldtype": "Float", "width": 110},
		{"label": _("amount"), "fieldname": "amount_received", "fieldtype": "Currency", "options": "currency", "width": 110},
		{"label": _("Quantity ADD"), "fieldname": "qty_add", "fieldtype": "Float", "width": 100},
		{"label": _("amount"), "fieldname": "amount_add", "fieldtype": "Currency", "options": "currency", "width": 110},
		{"label": _("Quantity Return"), "fieldname": "qty_return", "fieldtype": "Float", "width": 110},
		{"label": _("amount"), "fieldname": "amount_return", "fieldtype": "Currency", "options": "currency", "width": 110},
		{"label": _("Net Quantity"), "fieldname": "net_qty", "fieldtype": "Float", "width": 100},
		{"label": _("NET Total"), "fieldname": "net_total", "fieldtype": "Currency", "options": "currency", "width": 110},
		{"label": _("Exchange Rate"), "fieldname": "exchange_rate", "fieldtype": "Float", "precision": 4, "width": 100},
		{"label": _("Net Total (Company Currency)"), "fieldname": "net_total_company_currency", "fieldtype": "Currency", "width": 150},
	]

	# one column per expense account actually found in the data (dynamic)
	for fieldname, label in expense_columns:
		columns.append({
			"label": label,
			"fieldname": fieldname,
			"fieldtype": "Currency",
			"width": 150,
		})

	columns += [
		{"label": _("Total Of Cost"), "fieldname": "total_of_cost", "fieldtype": "Currency", "width": 120},
		{"label": _("Grand Total"), "fieldname": "grand_total", "fieldtype": "Currency", "width": 130},
	]
	return columns


def get_data(filters):
	receipts = get_purchase_receipts(filters)
	if not receipts:
		return [], []

	receipt_names = [r.name for r in receipts]
	po_ref_map = get_po_reference_map(receipt_names)

	# group receipts by shipment number
	shipments = frappe._dict()
	for r in receipts:
		shipment_no = r.get(PR_SHIPMENT_FIELD) or r.name  # fall back to PR name if no shipment field set
		shipments.setdefault(shipment_no, []).append(r)

	# --- pass 1: pull each shipment's true landed costs (see module docstring)
	# and track every distinct expense-account label encountered, so we can
	# build a stable, dynamic set of columns for the whole report.
	shipment_cost_data = {}
	label_fieldnames = {}  # label -> fieldname, assigned in first-seen order
	used_fieldnames = set()

	for shipment_no, group in shipments.items():
		receipt_names_in_group = [r.name for r in group]
		receipt_cost_map, receipt_label_map = get_landed_costs_for_shipment(shipment_no, receipt_names_in_group)
		shipment_cost_data[shipment_no] = (receipt_cost_map, receipt_label_map)
		for label_map in receipt_label_map.values():
			for label in label_map:
				if label not in label_fieldnames:
					label_fieldnames[label] = make_fieldname(label, used_fieldnames)

	# --- pass 2: build the actual rows, now that we know every column ---
	rows = []
	sr = 1
	for shipment_no, group in shipments.items():
		receipt_cost_map, receipt_label_map = shipment_cost_data[shipment_no]
		shipment_rows = build_shipment_supplier_rows(
			shipment_no, group, po_ref_map, receipt_cost_map, receipt_label_map, label_fieldnames
		)
		for row in shipment_rows:
			row["sr"] = sr
			sr += 1
			rows.append(row)

	expense_columns = [(fieldname, label) for label, fieldname in label_fieldnames.items()]
	return rows, expense_columns


def make_fieldname(label, used_fieldnames):
	"""Turn an account/description label into a safe, unique report fieldname."""
	base = re.sub(r"[^0-9a-zA-Z]+", "_", (label or "").strip().lower()).strip("_") or "expense"
	fieldname = base
	i = 2
	while fieldname in used_fieldnames:
		fieldname = f"{base}_{i}"
		i += 1
	used_fieldnames.add(fieldname)
	return fieldname


def get_purchase_receipts(filters):
	conditions = ["pr.docstatus = 1"]
	values = {}

	if filters.get("from_date"):
		conditions.append("pr.posting_date >= %(from_date)s")
		values["from_date"] = filters.from_date
	if filters.get("to_date"):
		conditions.append("pr.posting_date <= %(to_date)s")
		values["to_date"] = filters.to_date
	if filters.get("supplier"):
		conditions.append("pr.supplier = %(supplier)s")
		values["supplier"] = filters.supplier
	if filters.get("shipment_number"):
		conditions.append(f"pr.`{PR_SHIPMENT_FIELD}` = %(shipment_number)s")
		values["shipment_number"] = filters.shipment_number

	where_clause = " and ".join(conditions)

	return frappe.db.sql(f"""
		select
			pr.name, pr.posting_date, pr.supplier, pr.status, pr.currency,
			pr.conversion_rate, pr.is_return, pr.grand_total, pr.base_grand_total,
			pr.`{PR_SHIPMENT_FIELD}` as {PR_SHIPMENT_FIELD},
			pr.cost_center
		from `tabPurchase Receipt` pr
		where {where_clause}
		order by pr.posting_date, pr.name
	""", values, as_dict=True)


def get_po_reference_map(receipt_names):
	"""Return {purchase_receipt_name: True/False} - True if ANY item on that
	receipt references a Purchase Order."""
	if not receipt_names:
		return {}

	item_rows = frappe.db.sql("""
		select parent, purchase_order, qty, amount
		from `tabPurchase Receipt Item`
		where parent in %(names)s
	""", {"names": receipt_names}, as_dict=True)

	po_map = {}
	for item in item_rows:
		has_po = bool(item.purchase_order)
		po_map[item.parent] = po_map.get(item.parent, False) or has_po
	return po_map


def _has_po_reference(receipt_name, po_ref_map):
	return po_ref_map.get(receipt_name, False)


def get_receipt_item_totals(receipt_names):
	"""qty / amount per Purchase Receipt, from Purchase Receipt Item."""
	if not receipt_names:
		return {}

	rows = frappe.db.sql("""
		select parent, sum(qty) as qty, sum(amount) as amount
		from `tabPurchase Receipt Item`
		where parent in %(names)s
		group by parent
	""", {"names": receipt_names}, as_dict=True)

	return {r.parent: r for r in rows}


def build_shipment_supplier_rows(shipment_no, group, po_ref_map, receipt_cost_map, receipt_label_map, label_fieldnames):
	"""One row per supplier within this shipment. All rows share the same
	Shipment Number. Landed cost per row is the exact sum of `applicable_charges`
	(from get_landed_costs_for_shipment) for that supplier's own receipts -
	no proportional guessing needed, since core + the lcv app already worked
	out shared vs supplier-specific allocation per receipt."""

	receipt_names = [r.name for r in group]
	item_totals = get_receipt_item_totals(receipt_names)

	# sub-group this shipment's receipts by supplier
	by_supplier = frappe._dict()
	for r in group:
		by_supplier.setdefault(r.supplier, []).append(r)

	supplier_rows = []
	for supplier, sub_group in by_supplier.items():
		qty_received = amount_received = 0.0
		qty_add = amount_add = 0.0
		qty_return = amount_return = 0.0
		primary_receipt = None  # display fields: cost center / status / currency / exchange rate

		for r in sub_group:
			totals = item_totals.get(r.name)
			qty = flt(totals.qty) if totals else 0.0
			amount = flt(totals.amount) if totals else 0.0

			if r.is_return:
				# Purchase Return - always subtracted regardless of PO reference
				qty_return += abs(qty)
				amount_return += abs(amount)
			elif _has_po_reference(r.name, po_ref_map):
				qty_received += qty
				amount_received += amount
				if primary_receipt is None:
					primary_receipt = r
			else:
				# same shipment number, no PO reference -> "Quantity ADD"
				qty_add += qty
				amount_add += amount

		if primary_receipt is None:
			# no PO-referenced receipt for this supplier - use the first one
			# in the sub-group for header-level display fields
			primary_receipt = sub_group[0]

		net_qty = qty_received + qty_add - qty_return
		net_total = amount_received + amount_add - amount_return
		exchange_rate = flt(primary_receipt.conversion_rate) or 1.0
		net_total_company_currency = net_total * exchange_rate

		row = {
			"date": primary_receipt.posting_date,
			"supplier": supplier,
			"cost_center": primary_receipt.cost_center,
			"shipment_number": shipment_no,
			"status": primary_receipt.status,
			"currency": primary_receipt.currency,
			"qty_received": qty_received,
			"amount_received": amount_received,
			"qty_add": qty_add,
			"amount_add": amount_add,
			"qty_return": qty_return,
			"amount_return": amount_return,
			"net_qty": net_qty,
			"net_total": net_total,
			"exchange_rate": exchange_rate,
			"net_total_company_currency": net_total_company_currency,
		}

		# --- landed cost: sum this supplier's own receipts, no proration ---
		sub_receipt_names = [r.name for r in sub_group]
		label_totals = {}
		for receipt_name in sub_receipt_names:
			for label, amount in receipt_label_map.get(receipt_name, {}).items():
				label_totals[label] = label_totals.get(label, 0.0) + amount

		total_of_cost = 0.0
		for label, fieldname in label_fieldnames.items():
			value = flt(label_totals.get(label, 0.0))
			row[fieldname] = value
			total_of_cost += value

		row["total_of_cost"] = total_of_cost
		row["grand_total"] = net_total_company_currency + total_of_cost

		supplier_rows.append(row)

	return supplier_rows


def get_landed_costs_for_shipment(shipment_no, receipt_names):
	"""Return (receipt_cost_map, receipt_label_map):
	  receipt_cost_map:  {receipt_name: total applicable_charges}
	  receipt_label_map: {receipt_name: {expense_label: allocated_amount}}

	Pulls every submitted Landed Cost Voucher linked to this shipment
	(Shared and Supplier Specific alike - custom_allocation_type doesn't
	matter here, since whichever receipts an LCV's "items" table actually
	contains already determines who the cost belongs to), sums
	`applicable_charges` by `receipt_document` for the exact per-receipt
	total, and splits each Taxes and Charges row across the same LCV's items
	using each item's share of that LCV's total applicable_charges (the same
	ratio core used to compute applicable_charges in the first place, so it
	holds regardless of the LCV's Qty / Amount / Distribute Manually setting).
	"""

	lcv_names = frappe.db.sql_list(f"""
		select name from `tabLanded Cost Voucher`
		where docstatus = 1 and `{LCV_SHIPMENT_FIELD}` = %(shipment_no)s
	""", {"shipment_no": shipment_no})

	receipt_cost_map = {}
	receipt_label_map = {}

	if not lcv_names:
		return receipt_cost_map, receipt_label_map

	items = frappe.db.sql("""
		select parent, receipt_document, applicable_charges
		from `tabLanded Cost Item`
		where parent in %(lcv_names)s
	""", {"lcv_names": lcv_names}, as_dict=True)

	taxes = frappe.db.sql("""
		select parent, expense_account, description, amount, base_amount
		from `tabLanded Cost Taxes and Charges`
		where parent in %(lcv_names)s
	""", {"lcv_names": lcv_names}, as_dict=True)

	items_by_lcv = {}
	for item in items:
		items_by_lcv.setdefault(item.parent, []).append(item)
		receipt_cost_map[item.receipt_document] = receipt_cost_map.get(item.receipt_document, 0.0) + flt(item.applicable_charges)

	for tax in taxes:
		lcv_items = items_by_lcv.get(tax.parent) or []
		if not lcv_items:
			continue

		tax_amount = flt(tax.base_amount) or flt(tax.amount)
		label = (tax.expense_account or tax.description or _("Other Charges")).strip()
		total_applicable = sum(flt(i.applicable_charges) for i in lcv_items)
		count = len(lcv_items)

		for item in lcv_items:
			share = (flt(item.applicable_charges) / total_applicable) if total_applicable else (1.0 / count)
			allocated = tax_amount * share
			label_map = receipt_label_map.setdefault(item.receipt_document, {})
			label_map[label] = label_map.get(label, 0.0) + allocated

	return receipt_cost_map, receipt_label_map
