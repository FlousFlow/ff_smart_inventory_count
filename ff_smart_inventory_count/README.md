# Flous Flow Smart Inventory Count

The standard Stock report includes a **Reserved Quantity** column beside
**Free to Use**. It is calculated from Odoo's stock quantities in the active
location, warehouse, date, and company context (`On Hand - Free to Use`). Users
can hide or show it through the report's standard column selector.

Odoo 20 Community addon for controlled physical inventory counting. It keeps
counting separate from Odoo stock until a supervisor approves a consolidated
result, then uses the standard `stock.quant` inventory adjustment engine.

The addon depends on `stock_account` so automated stock valuation moves use
the selected inventory-variance reason accounts.

During approval, the module applies quantities through Odoo's standard
inventory adjustment flow. For automated valuation, Odoo creates one native
stock valuation journal entry for the whole approval batch, with the stock
valuation account against the selected variance account. Opening inventory
uses the configured Opening Inventory Account directly. For manual valuation,
the addon creates one summarized journal entry for the batch, grouped by
account and direction. No separate reclassification entry is added.

The module intentionally does not zero uncounted products: only products
actually submitted by counting sheets are consolidated and adjusted.

## Operating policy

- Odoo's standard Physical Inventory menu is hidden when this addon is
  installed. Manual `stock.quant` inventory adjustments are rejected unless
  they carry the controlled Smart Inventory Count approval context.
- Count sheets are generated from sessions; standalone sheets are blocked.
- For a first count, select the warehouse, choose **Selected Locations** or
  **Whole Warehouse**, and select one counting user. With one user selected,
  the module automatically creates the location assignments and count sheets.
- Arabic translations are included for the Smart Inventory Count interface.
- While a sheet is in Counting state, use **Import Lines** to import a CSV/XLSX
  file with `Barcode` and `Counted Qty` columns, or map `Product / External ID`
  through Odoo's standard import field selector. Product name and internal
  reference can also be used for matching through the standard many-to-one
  import options. The selected sheet and count location are supplied
  automatically; the list also shows on-hand quantity for review.
- Use **Download Count Template** on an active sheet to download a UTF-8 CSV
  containing the products and quants in the sheet location, including product
  external ID, name, internal reference, barcode, lot/package, on-hand quantity,
  and a blank counted-quantity column.
- For each session, assign every location to one or more counting users. A
  separate sheet is generated for every user/location assignment.
- Configure the variance accounts from Inventory → Configuration → Settings
  before approving variances. Configure the inventory count journal for
  products with manual valuation. Automated valuation uses Odoo's Stock
  Valuation Journal. Each product category must have a Stock Valuation Account.
- Consolidation displays non-zero variances for review. The supervisor selects
  Damaged Products, Employee Loss, or Recognize Cost of Goods Sold; approval
  applies the stock quantity and posts a single batch entry for the applicable
  valuation mode.
- Set **Default Variance Reason** on the session to fill all unassigned
  variance lines. Any line with a manually selected reason is preserved.
- Session setup fields are locked automatically after the count starts, so the
  warehouse, scope, locations, assignments, and movement policy cannot drift
  after sheets are created.
- Consolidated quantities are system-generated. Supervisors can review the
  variance status/reason, while product, location, theoretical, and counted
  quantities remain protected.
- Session and sheet lists include filters and grouping by state, warehouse,
  location, assigned user, and scheduled date.
- On-hand computation reuses repeated product/location reads, and consolidation
  uses Odoo's quant cache plus batched result creation for larger counts.
- Computed on-hand values remain readable after a sheet is submitted without
  bypassing the sheet ownership and edit protections.
- In an active editable count sheet, use Arrow Up/Down to move through the
  same column, Arrow Left/Right to move across the row, and Enter to advance
  to the next editable field or row. Product autocomplete keeps priority when
  its suggestion list is open.
- The same keyboard navigation is available in Quick Inventory Adjustments.

## Permissions

- Smart Count User: can access and work only on sheets assigned to that user.
- Smart Count Supervisor: can create sessions, assign locations/users,
  consolidate, approve, apply adjustments, and close sessions.

## Testing

The addon includes Odoo 20 transaction tests for assignment coverage, sheet and
line lifecycle rules, deletion protection, and accounting move creation. Run
the focused suite on a disposable database with:

```bash
odoo-bin -d <disposable_db> -u ff_smart_inventory_count \
  --test-enable --test-tags /ff_smart_inventory_count --stop-after-init
```

Physical barcode hardware, production load, and Odoo Apps review are not
covered by the local automated suite.

Normal receipts, deliveries, transfers, and other stock movements remain
available. The restriction applies to manual quantity adjustments only.
