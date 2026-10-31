# Copyright (c) 2025, PrintTechs and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class ShipmentMaster(Document):

    def validate(self):
        self._validate_duplicate_po()

    def _validate_duplicate_po(self):
        seen = []
        for row in self.purchase_orders or []:
            if row.purchase_order in seen:
                frappe.throw(
                    f"Purchase Order <b>{row.purchase_order}</b> is added more than once."
                )
            seen.append(row.purchase_order)