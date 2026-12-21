// Copyright (c) 2026, Printechs / MAATC
// Filters for "Purchase Report With Landed Costs"

frappe.query_reports["Purchase Report With Landed Costs"] = {
	filters: [
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.add_months(frappe.datetime.get_today(), -1),
			reqd: 0,
			width: "80px",
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 0,
			width: "80px",
		},
		{
			fieldname: "supplier",
			label: __("Supplier"),
			fieldtype: "Link",
			options: "Supplier",
			reqd: 0,
		},
		{
			// NOTE: change fieldtype to "Data" if you don't have a
			// "Shipment Master" doctype, or point `options` at whatever
			// your lcv app actually calls it.
			fieldname: "shipment_number",
			label: __("Shipment Number"),
			fieldtype: "Link",
			options: "Shipment Master",
			reqd: 0,
		},
	],
};
