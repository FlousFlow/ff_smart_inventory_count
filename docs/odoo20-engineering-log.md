# Odoo 20 Engineering Log

## 2026-12-05 — Keyboard navigation for quick adjustments

- Reused the scoped keyboard grid handler for quick adjustment lines: Enter advances across editable cells and then to the next product row; Arrow keys move by row or column without changing standard Odoo lists. When Enter creates a new final row, focus moves to its first field automatically.

## 2026-12-05 — Preserve product autocomplete arrow navigation

- Product autocomplete now receives ArrowUp/ArrowDown and Enter while its dropdown is open; the grid shortcut handler resumes after a product is selected.

## 2026-12-05 — Bind Arabic translations to variance selections

- Added field-selection translation references so the default variance reason dropdown renders Arabic labels instead of English source labels.

## 2026-12-05 — Arabic variance reasons and generic stock adjustment

- Added the generic `Inventory Adjustment` reason (`تسوية مخزنية`) to sessions, consolidated results, and quick adjustments.
- The generic reason resolves to the standard inventory-adjustment location valuation account, preserving accounting validation.

## 2026-12-05 — Hide internal location assignments from session form

- Removed the internal assignment one2many from the user-facing session form; generated assignments remain in the model and start-count workflow.

## 2026-12-04 — Keyboard navigation in count sheets

- **Module/version:** `ff_smart_inventory_count` 20.0.1.0.49
- **Change:** Extended the count-sheet keyboard handler so Arrow Up/Down moves through the same editable column, Arrow Left/Right moves across the current row (mirrored for RTL), and Enter advances to the next editable field/row. Product autocomplete keeps priority when its dropdown is open.
- **Safety:** The handler is scoped to `.o_ff_inventory_count_lines` only; standard Odoo list navigation elsewhere is unchanged.
- **Boundary:** Browser verification requires an in-progress editable count sheet; submitted sheets are intentionally read-only.

## 2026-11-25 — Reserved quantity in Stock report

- Module: `ff_smart_inventory_count`, version `20.0.1.0.36`.
- Finding: the standard Odoo 20 Stock report shows `qty_available` and `free_qty`; it has no reserved quantity column. Odoo defines free quantity as on-hand less reserved.
- Change: added a non-stored `product.product.reserved_qty` computed from the standard quantities and inherited `stock.product_product_stock_tree` to add a visible, optional column and total.
- Context: the computed field follows the stock quantity context dependencies for location, warehouse, dates, lot, package, owner, company, and storable state.
- Safety: no quant, move, reservation, or inventory record is created or changed; Odoo core remains untouched.
- Verification/deployment: upgraded training database `al_yamen_test` successfully; module reports `20.0.1.0.36` and `installed`; the Arabic Stock report UI shows the new `الكمية المحجوزة` column between free quantity and unit cost.
- Reservation proof: created standard outgoing picking `مدينه - التام/OUT/00002` for 3 units of product `921001`; it remains in Assigned state and has not been validated. The report displays On Hand `496`, Free to Use `493`, Reserved `3`; the source-location quant reports `500` on hand and `3` reserved. This test reservation remains open in training so the user can inspect it.
- Backup: database and matching filestore were saved under `/var/backups/odoo/stock_report_reserved_qty_20261125/` before upgrade.
- Scope: production database `al_yamen` was not changed.
## 2026-12-04 — Allow tracking activation without a stock adjustment

- **Module/version:** `ff_smart_inventory_count` 20.0.1.0.48
- **Problem:** Enabling a product's stock tracking could initialize a zero-quantity quant through Odoo's product quantity inverse, and the manual-adjustment guard rejected that no-op path.
- **Evidence:** Odoo's standard `product.product._inverse_qty_available` creates an inventory-mode quant and calls `_apply_inventory`; the addon guard previously rejected every apply call regardless of whether quantity changed.
- **Solution:** Compare requested inventory quantity with the current quant using Odoo 20's UoM comparison APIs. Only non-zero quantity changes require the Smart Inventory Count approval context; harmless zero/equal-quantity initialization is allowed. Odoo's own historical-move reconciliation during the storable transition is tagged with a dedicated context, while user adjustments remain blocked. Added regression tests for zero initialization, tracking reset, and toggling `is_storable`.
- **Boundary:** Real browser verification and database upgrade are performed on the training databases before production rollout.

# 2026-12-04 — Quick adjustment product isolation tests

- Added real `action_apply()` transaction tests for one-product and multi-product quick adjustments.
- Each test seeds multiple products in the same warehouse location and verifies that only selected products change; one case intentionally sets the selected product to zero while unselected stock remains unchanged.
- Local Odoo 20 run: 36 tests executed; both new isolation tests passed. Two existing unrelated tests remain failing (`test_consolidation_keeps_lot_and_package_identity` and `test_opening_count_sets_reason_during_consolidation`).

# 2026-12-04 — Full-session missing product zero-count regression

- Added a consolidation test proving that a product with positive stock but no submitted count line is added with `counted_qty = 0` and remains pending for supervisor approval.
- This behavior is limited to sessions where every assigned sheet is submitted; partial sessions never create implicit zero lines.

# 2026-12-05 — Consolidation regression cleanup

- Updated the lot/package test to assert the exact counted identity instead of assuming no other zero-count identity lines exist in a complete session.
- Updated the opening-count test to validate every consolidated line, including automatically generated missing-product lines, receives the `opening` reason.

# 2026-12-05 — Warehouse-scoped count locations

- Count session location selection now loads only internal locations under the selected warehouse.
- Added a computed warehouse-location list, onchange cleanup, view domain, and regression coverage for the warehouse filter.
