// Copyright (c) 2025, Printechs and contributors
// For license information, please see license.txt


// -- Helper: calculate core total_taxes_and_charges from our taxes rows -----
// Core ERPNext requires this field to be set before Save/Submit. Since we
// populate the taxes table ourselves (bypassing core fetch), we must also
// keep this core field in sync ourselves.
function calculate_total_taxes_and_charges(frm) {
	let total = 0;
	(frm.doc.taxes || []).forEach(row => {
		total += flt(row.amount);
	});
	frm.doc.total_taxes_and_charges = total;
	frm.refresh_field("total_taxes_and_charges");
}

// -- Helper: calculate custom_total (purchase receipts + taxes) --------------
function calculate_total(frm) {
	calculate_total_taxes_and_charges(frm);

	let purchase_receipts_total = 0;
	(frm.doc.purchase_receipts || []).forEach(row => {
		purchase_receipts_total += flt(row.grand_total);
	});

	let total = flt(frm.doc.total_taxes_and_charges) + purchase_receipts_total;
	frm.doc.custom_total = total;
	frm.refresh_field("custom_total");
}

// -- Helper: calculate custom_landed_cost on every item row ------------------
function calculate_landed_cost(frm) {
	(frm.doc.items || []).forEach(function (d) {
		if (d.applicable_charges && d.qty) {
			d.custom_landed_cost = flt(d.rate) + flt(d.applicable_charges / d.qty);
			refresh_field("custom_landed_cost", d.name, "items");
		}
	});
}


// -- Landed Cost Voucher events -----------------------------------------------
frappe.ui.form.on("Landed Cost Voucher", {

	refresh(frm) {
		setTimeout(() => calculate_total(frm), 500);

		// Hide core "Get Items From Purchase Receipts" button — replaced by
		// our own "Get Items (Net of Returns)" button which correctly
		// deducts Purchase Return quantities.
		frm.set_df_property("get_items_from_purchase_receipts", "hidden", 1);
		frm.refresh_field("get_items_from_purchase_receipts");
	},

	// Clear supplier when switching back to Shared
	custom_allocation_type(frm) {
		if (frm.doc.custom_allocation_type !== "Supplier Specific") {
			frm.set_value("custom_applies_to_supplier", null);
		}
	},

	// "Get Purchase Receipts" custom Button field trigger
	get_purchase_receipts(frm) {
		let shipment_no         = frm.doc.custom_shipment_no;
		let allocation_type     = frm.doc.custom_allocation_type || "Shared";
		let applies_to_supplier = frm.doc.custom_applies_to_supplier;

		if (!shipment_no) {
			frappe.msgprint({
				title: __("Shipment Number Missing"),
				message: __("Please set the <b>Shipment Number</b> field before fetching."),
				indicator: "orange"
			});
			return;
		}

		if (allocation_type === "Supplier Specific" && !applies_to_supplier) {
			frappe.msgprint({
				title: __("Supplier Missing"),
				message: __("Allocation Type is <b>Supplier Specific</b> — please select the <b>Applies To Supplier</b> before fetching."),
				indicator: "orange"
			});
			return;
		}

		// -- 1. Purchase Receipts (and their Returns) -----------------------
		frappe.call({
			method: "lcv.api.get_purchase_receipts_query",
			args: {
				shipment_no: shipment_no,
				allocation_type: allocation_type,
				applies_to_supplier: applies_to_supplier
			}
		}).done(function (r) {
			if (!r.message || !r.message.length) {
				frappe.msgprint({
					title: __("No Receipts Found"),
					message: allocation_type === "Supplier Specific"
						? __("No submitted Purchase Receipts found for Shipment <b>{0}</b> and Supplier <b>{1}</b>.", [shipment_no, applies_to_supplier])
						: __("No submitted Purchase Receipts found for Shipment: <b>{0}</b>", [shipment_no]),
					indicator: "orange"
				});
				return;
			}

			frm.doc.purchase_receipts = [];
			$.each(r.message, function (_i, e) {
				let entry = frm.add_child("purchase_receipts");
				entry.receipt_document_type   = e.receipt_document_type;
				entry.receipt_document        = e.receipt_document;
				entry.supplier                = e.supplier;
				entry.grand_total             = e.grand_total;
				entry.posting_date            = e.posting_date;
				entry.custom_document_category = e.is_return ? "Purchase Return" : "Purchase Receipt";
			});
			refresh_field("purchase_receipts");
			calculate_total(frm);

			let receiptCount = r.message.filter(e => !e.is_return).length;
			let returnCount  = r.message.filter(e => e.is_return).length;
			let msg = __("{0} Purchase Receipt(s) loaded.", [receiptCount]);
			if (returnCount) {
				msg += " " + __("{0} Purchase Return(s) also listed for reference.", [returnCount]);
			}
			frappe.show_alert({ message: msg, indicator: "green" });
		});

		// -- 2. Service Invoice Items -> taxes table --------------------------
		frappe.call({
			method: "lcv.api.get_purchase_invoice_items_query",
			args: {
				shipment_no: shipment_no,
				allocation_type: allocation_type,
				applies_to_supplier: applies_to_supplier
			}
		}).done(function (r) {
			if (!r.message) return;

			const allowed = r.message.items   || [];
			const skipped = r.message.skipped || [];

			if (allowed.length) {
				frm.doc.taxes = [];
				$.each(allowed, function (_i, e) {
					let entry = frm.add_child("taxes");
					entry.custom_purchase_invoice_no   = e.purchase_invoice_no;
					entry.custom_purchase_invoice_item = e.purchase_invoice_item;
					entry.custom_item_code           = e.item_code;
					entry.custom_item_name           = e.item_name;
					entry.description                = e.item_name;
					entry.expense_account            = e.expense_account;
					entry.account_currency           = e.currency;
					entry.exchange_rate              = e.exchange_rate;
					entry.amount                     = e.amount;
					entry.base_amount                = e.base_amount;
				});
				refresh_field("taxes");
				setTimeout(() => calculate_total(frm), 300);

				frappe.show_alert({
					message: __("{0} service charge(s) loaded ({1}).", [allowed.length, allocation_type]),
					indicator: "green"
				});
			} else {
				frappe.msgprint({
					title: __("No Service Charges Found"),
					message: allocation_type === "Supplier Specific"
						? __("No eligible <b>{0}</b>-specific service invoice items found for Shipment: <b>{1}</b>", [applies_to_supplier, shipment_no])
						: __("No eligible <b>Shared</b> service invoice items found for Shipment: <b>{0}</b>", [shipment_no]),
					indicator: "orange"
				});
			}

			if (skipped.length) {
				let rows = skipped.map(function (s) {
					return `<tr>
						<td style="padding:4px 8px;">${s.purchase_invoice_no}</td>
						<td style="padding:4px 8px;">${s.item_name || ""}</td>
						<td style="padding:4px 8px;">
							<a href="/app/landed-cost-voucher/${s.lcv_name}" target="_blank">
								${s.lcv_name}
							</a>
						</td>
					</tr>`;
				}).join("");

				frappe.msgprint({
					title: __("Some Invoice Line(s) Already Used in LCV"),
					message: `
						<p>The following Purchase Invoice line(s) were <b>skipped</b> because they are
						already included in a submitted Landed Cost Voucher. Other lines on the same
						invoice (e.g. for a different supplier) may still have been loaded below.</p>
						<table style="width:100%;border-collapse:collapse;margin-top:8px;">
							<thead>
								<tr style="background:#f5f5f5;">
									<th style="padding:4px 8px;text-align:left;">Purchase Invoice</th>
									<th style="padding:4px 8px;text-align:left;">Item</th>
									<th style="padding:4px 8px;text-align:left;">Already in LCV</th>
								</tr>
							</thead>
							<tbody>${rows}</tbody>
						</table>`,
					indicator: "red"
				});
			}
		});
	},

	// "Get Items (Net of Returns)" custom Button field trigger
	// Strategy: call ERPNext's own core method to populate the items table
	// first (guarantees all internal reference fields core requires are set
	// correctly, avoiding "Item must be added using..." validation errors),
	// then post-process the resulting rows to net out Purchase Return qty.
	custom_get_items_net_of_returns(frm) {
		let receiptRows = (frm.doc.purchase_receipts || []).filter(
			row => row.custom_document_category !== "Purchase Return"
				&& row.receipt_document_type === "Purchase Receipt"
				&& row.receipt_document
		);

		if (!receiptRows.length) {
			frappe.msgprint({
				title: __("No Purchase Receipts"),
				message: __("Click <b>Get Purchase Receipts</b> first to populate the Purchase Receipts table, then use this button to fetch items."),
				indicator: "orange"
			});
			return;
		}

		let purchase_receipts = receiptRows.map(row => row.receipt_document);

		frappe.dom.freeze(__("Fetching items..."));

		// Step 1 -- let core populate frm.doc.items exactly as its own
		// button would, so all hidden/internal fields are set correctly.
		frappe.call({
			doc: frm.doc,
			method: "get_items_from_purchase_receipts"
		}).then(function () {
			frm.refresh_field("items");

			// Step 2 -- fetch return_qty per (item_code, rate, qty) so we
			// can net it out without needing to know core's internal
			// reference field names.
			return frappe.call({
				method: "lcv.api.get_return_qty_map",
				args: { purchase_receipts: purchase_receipts }
			});
		}).then(function (r) {
			let map = {};
			(r.message || []).forEach(function (row) {
				let key = row.item_code + "|" + flt(row.rate) + "|" + flt(row.qty);
				map[key] = flt(row.return_qty);
			});

			let deduct = frm.doc.custom_deduct_return_qty;
			let removeNames = [];
			let adjustedCount = 0;

			(frm.doc.items || []).forEach(function (d) {
				let key = d.item_code + "|" + flt(d.rate) + "|" + flt(d.qty);
				let return_qty = map[key] || 0;
				let received_qty = flt(d.qty);
				let net_qty = deduct ? (received_qty - return_qty) : received_qty;

				d.custom_received_qty = received_qty;
				d.custom_return_qty   = return_qty;
				d.custom_net_qty      = net_qty;

				if (deduct && return_qty > 0) {
					d.qty    = net_qty;
					d.amount = net_qty * flt(d.rate);
					adjustedCount++;
				}

				if (net_qty <= 0) {
					removeNames.push(d.name);
				}
			});

			if (removeNames.length) {
				frm.doc.items = (frm.doc.items || []).filter(d => !removeNames.includes(d.name));
			}

			refresh_field("items");
			frappe.dom.unfreeze();

			let msg = __("{0} item row(s) loaded.", [(frm.doc.items || []).length]);
			if (deduct && adjustedCount) {
				msg += " " + __("Return quantity deducted from {0} row(s).", [adjustedCount]);
			}
			if (removeNames.length) {
				msg += " " + __("{0} fully-returned row(s) excluded.", [removeNames.length]);
			}
			frappe.show_alert({ message: msg, indicator: "green" });
		}).catch(function () {
			frappe.dom.unfreeze();
		});
	},

	before_save(frm) {
		calculate_total_taxes_and_charges(frm);
		calculate_landed_cost(frm);
	},

	before_submit(frm) {
		calculate_total_taxes_and_charges(frm);
		calculate_landed_cost(frm);
	},

	after_save(frm) {
		// Do NOT call frm.save() here -- causes infinite save loop
		frm.refresh();
		calculate_landed_cost(frm);
	}

});









// -- Landed Cost Purchase Receipt child table events --------------------------
frappe.ui.form.on("Landed Cost Purchase Receipt", {
	grand_total(frm)              { calculate_total(frm); },
	purchase_receipts_remove(frm) { calculate_total(frm); }
});


// -- Landed Cost Taxes and Charges child table events --------------------------
frappe.ui.form.on("Landed Cost Taxes and Charges", {
	amount(frm)       { setTimeout(() => calculate_total(frm), 300); },
	taxes_remove(frm) { setTimeout(() => calculate_total(frm), 300); }
});







frappe.ui.form.on('Landed Cost Voucher', {
    custom_allocation_type(frm) {
        let shipment_number = frm.doc.shipment_no || frm.doc.custom_shipment_no;
        
        if (frm.doc.custom_allocation_type === 'Shared') {
            if (!shipment_number) {
                frappe.msgprint(__('الرجاء اختيار رقم الشحنة أولاً.'));
                return;
            }
            
            frappe.call({
                method: 'lcv.api.get_shipment_suppliers',
                args: { shipment_no: shipment_number },
                callback: function(r) {
                    if (r.message && r.message.length > 0) {
                        // تعيين القيمة المباشرة للموردين كقائمة للمجلد المتعدد
                        let suppliers_list = r.message.map(supplier_name => {
                            return { supplier: supplier_name };
                        });
                        
                        frm.set_value('applicable_suppliers', suppliers_list);
                        frm.refresh_field('applicable_suppliers');
                        
                        // تحديث إضافي لإجبار الواجهة على إظهار القيم في الـ MultiSelect
                        if (frm.fields_dict['applicable_suppliers'] && frm.fields_dict['applicable_suppliers'].refresh) {
                            frm.fields_dict['applicable_suppliers'].refresh();
                        }
                    } else {
                        frappe.msgprint(__('لم يتم العثور على موردين مرتبطين برقم هذه الشحنة.'));
                    }
                }
            });
        } else {
            frm.set_value('applicable_suppliers', []);
            frm.refresh_field('applicable_suppliers');
        }
    }
});
