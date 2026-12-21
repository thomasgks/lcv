# Copyright (c) 2025, PrintTechs and contributors
# For license information, please see license.txt

"""
Patch: install_custom_fields
Runs automatically on: bench --site <site> migrate
"""

import frappe


def execute():
    from lcv.install import create_lcv_custom_fields

    create_lcv_custom_fields()
    frappe.db.commit()
