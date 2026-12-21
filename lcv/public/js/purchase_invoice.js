// Copyright (c) 2025, Printechs and contributors
// For license information, please see license.txt

// ── When header Shipment Number changes → push to all item rows ──────────────
frappe.ui.form.on("Purchase Invoice", {

	custom_shipment_no(frm) {
		const shipment_no = frm.doc.custom_shipment_no;

		(frm.doc.items || []).forEach(function (row) {
			frappe.model.set_value(
				"Purchase Invoice Item",
				row.name,
				"custom_shipment_no",
				shipment_no
			);
		});

		frm.refresh_field("items");

		if (shipment_no) {
			frappe.show_alert({
				message: __("Shipment Number set on all item rows."),
				indicator: "blue"
			});
		}
	}

});


// ── When item_code is set on a new row → inherit shipment from header ────────
frappe.ui.form.on("Purchase Invoice Item", {

	item_code(frm, cdt, cdn) {
		const shipment_no = frm.doc.custom_shipment_no;
		if (shipment_no) {
			frappe.model.set_value(cdt, cdn, "custom_shipment_no", shipment_no);
		}
	}

});