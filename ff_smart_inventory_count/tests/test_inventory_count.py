from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestSmartInventoryCount(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(su=True)
        cls.warehouse = cls.env["stock.warehouse"].search([], limit=1)
        cls.location = cls.warehouse.lot_stock_id
        cls.product = cls.env["product.product"].create({
            "name": "Smart Count Test Product",
            "is_storable": True,
            "standard_price": 10.0,
        })

    def _session(self, assignments=None):
        session = self.env["ff.inventory.count.session"].create({
            "warehouse_id": self.warehouse.id,
            "location_ids": [(6, 0, [self.location.id])],
        })
        for user, location in assignments or [(self.env.user, self.location)]:
            self.env["ff.inventory.count.assignment"].create({
                "session_id": session.id,
                "assigned_user_id": user.id,
                "location_id": location.id,
            })
        return session

    def _account(self, code, name, account_type):
        company = self.warehouse.company_id
        account = self.env["account.account"].search([
            ("company_ids", "in", [company.id]),
            ("code", "=", code),
        ], limit=1)
        if not account:
            account = self.env["account.account"].with_company(company).create({
                "name": name,
                "code": code,
                "account_type": account_type,
            })
        return account

    def _journal(self):
        company = self.warehouse.company_id
        journal = self.env["account.journal"].search([
            ("company_id", "=", company.id), ("type", "=", "general")
        ], limit=1)
        if not journal:
            journal = self.env["account.journal"].create({
                "name": "Smart Count Test Journal",
                "code": "SCNT1",
                "type": "general",
                "company_id": company.id,
            })
        return journal

    def test_start_creates_one_sheet_per_location_assignment(self):
        second_location = self.env["stock.location"].create({
            "name": "Smart Count Secondary Location",
            "location_id": self.warehouse.view_location_id.id,
            "usage": "internal",
            "company_id": self.warehouse.company_id.id,
        })
        session = self._session([
            (self.env.user, self.location),
            (self.env.user, second_location),
        ])
        session.action_start()
        self.assertEqual(session.sheet_ids.mapped("location_id"), self.location | second_location)
        self.assertEqual(len(session.sheet_ids), 2)

    def test_first_count_auto_assigns_one_user_to_multiple_locations(self):
        second_location = self.env["stock.location"].create({
            "name": "Smart Count Initial Setup Location",
            "location_id": self.warehouse.view_location_id.id,
            "usage": "internal",
            "company_id": self.warehouse.company_id.id,
        })
        counter = self.env.ref("base.user_admin")
        session = self.env["ff.inventory.count.session"].create({
            "warehouse_id": self.warehouse.id,
            "location_ids": [(6, 0, [self.location.id, second_location.id])],
            "assigned_user_ids": [(6, 0, [counter.id])],
        })
        session.action_start()
        self.assertEqual(len(session.assignment_ids), 2)
        self.assertEqual(len(session.sheet_ids), 2)
        self.assertEqual(session.sheet_ids.mapped("location_id"), self.location | second_location)

    def test_unassigned_location_blocks_start(self):
        session = self.env["ff.inventory.count.session"].create({
            "warehouse_id": self.warehouse.id,
            "location_ids": [(6, 0, [self.location.id])],
        })
        with self.assertRaises(ValidationError):
            session.action_start()

    def test_warehouse_onchange_restricts_count_location_domain(self):
        session = self.env["ff.inventory.count.session"].create({
            "company_id": self.warehouse.company_id.id,
            "warehouse_id": self.warehouse.id,
        })
        result = session._onchange_warehouse_id()
        domain = result["domain"]["location_ids"]
        self.assertIn(("id", "child_of", self.warehouse.view_location_id.id), domain)
        session._compute_warehouse_location_ids()
        self.assertIn(self.location, session.warehouse_location_ids)

    def test_lines_require_counting_sheet(self):
        session = self._session()
        session.action_start()
        sheet = session.sheet_ids
        with self.assertRaises(ValidationError):
            self.env["ff.inventory.count.line"].create({
                "sheet_id": sheet.id,
                "product_id": self.product.id,
                "counted_qty": 1.0,
            })
        sheet.action_start()
        line = self.env["ff.inventory.count.line"].create({
            "sheet_id": sheet.id,
            "product_id": self.product.id,
            "counted_qty": 1.0,
        })
        self.assertEqual(line.location_id, self.location)

    def test_on_hand_compute_works_after_sheet_submission(self):
        session = self._session()
        session.action_start()
        sheet = session.sheet_ids
        sheet.action_start()
        line = self.env["ff.inventory.count.line"].create({
            "sheet_id": sheet.id,
            "product_id": self.product.id,
            "counted_qty": 1.0,
        })
        sheet.action_submit()
        line._compute_on_hand_qty()
        self.assertGreaterEqual(line.on_hand_qty, 0.0)

    def test_count_packaging_converts_input_and_keeps_base_quantity(self):
        box_uom = self.env["uom.uom"].create({
            "name": "Smart Count Box 12",
            "relative_uom_id": self.product.uom_id.id,
            "relative_factor": 12.0,
        })
        self.product.write({"uom_ids": [(4, box_uom.id)]})
        session = self._session()
        session.action_start()
        sheet = session.sheet_ids
        sheet.action_start()
        boxed_line = self.env["ff.inventory.count.line"].create({
            "sheet_id": sheet.id,
            "product_id": self.product.id,
            "count_uom_id": box_uom.id,
            "counted_qty": 120.0,
        })
        unit_line = self.env["ff.inventory.count.line"].create({
            "sheet_id": sheet.id,
            "product_id": self.product.id,
            "counted_qty": 4.0,
        })
        self.assertAlmostEqual(boxed_line.count_unit_factor, 12.0, places=6)
        self.assertAlmostEqual(boxed_line.counted_qty_input, 10.0, places=6)
        boxed_line.counted_qty_input = 10.0
        self.assertAlmostEqual(boxed_line.counted_qty, 120.0, places=6)
        self.assertAlmostEqual(boxed_line.counted_qty + unit_line.counted_qty, 124.0, places=6)

    def test_quick_adjustment_defaults_location_and_converts_count_unit(self):
        box_uom = self.env["uom.uom"].create({
            "name": "Quick Adjustment Box 12",
            "relative_uom_id": self.product.uom_id.id,
            "relative_factor": 12.0,
        })
        self.product.write({"uom_ids": [(4, box_uom.id)]})
        adjustment = self.env["ff.inventory.quick.adjustment"].new({
            "company_id": self.warehouse.company_id.id,
            "warehouse_id": self.warehouse.id,
        })
        adjustment._onchange_warehouse_id()
        self.assertEqual(adjustment.location_id, self.warehouse.lot_stock_id)
        line = self.env["ff.inventory.quick.adjustment.line"].create({
            "adjustment_id": self.env["ff.inventory.quick.adjustment"].create({
                "company_id": self.warehouse.company_id.id,
                "warehouse_id": self.warehouse.id,
                "location_id": self.location.id,
            }).id,
            "product_id": self.product.id,
            "count_uom_id": box_uom.id,
            "counted_qty": 120.0,
        })
        self.assertAlmostEqual(line.count_unit_factor, 12.0, places=6)
        self.assertAlmostEqual(line.counted_qty_input, 10.0, places=6)
        line.counted_qty_input = 11.0
        self.assertAlmostEqual(line.counted_qty, 132.0, places=6)

    def _configure_manual_quick_adjustment(self, products):
        """Configure the smallest real accounting setup needed by quick apply."""
        company = self.warehouse.company_id
        journal = self._journal()
        valuation_account = self._account(
            "SC1010", "Smart Quick Adjustment Valuation", "asset_current"
        )
        variance_account = self._account(
            "SC4010", "Smart Quick Adjustment COGS", "expense"
        )
        company.write({
            "inventory_count_journal_id": journal.id,
            "inventory_count_cogs_account_id": variance_account.id,
        })
        category = self.env["product.category"].create({
            "name": "Smart Quick Adjustment Category",
            "property_stock_valuation_account_id": valuation_account.id,
        })
        for product in products:
            product.write({"categ_id": category.id})

    def _set_location_quantity(self, product, quantity):
        """Seed stock without using the protected manual inventory UI path."""
        return self.env["stock.quant"].create({
            "product_id": product.id,
            "location_id": self.location.id,
            "quantity": quantity,
        })

    def _location_quantity(self, product):
        quant = self.env["stock.quant"]._gather(
            product, self.location, strict=True
        )
        return sum(quant.mapped("quantity"))

    def test_quick_adjustment_only_changes_the_selected_product(self):
        untouched = self.env["product.product"].create({
            "name": "Quick Adjustment Untouched Product",
            "is_storable": True,
            "standard_price": 12.0,
        })
        self._configure_manual_quick_adjustment([self.product, untouched])
        self._set_location_quantity(self.product, 10.0)
        self._set_location_quantity(untouched, 7.0)

        adjustment = self.env["ff.inventory.quick.adjustment"].create({
            "company_id": self.warehouse.company_id.id,
            "warehouse_id": self.warehouse.id,
            "location_id": self.location.id,
            "variance_reason": "cogs",
            "line_ids": [(0, 0, {
                "product_id": self.product.id,
                "counted_qty": 0.0,
            })],
        })
        adjustment.action_apply()

        self.assertEqual(adjustment.state, "applied")
        self.assertAlmostEqual(self._location_quantity(self.product), 0.0, places=6)
        self.assertAlmostEqual(self._location_quantity(untouched), 7.0, places=6)

    def test_quick_adjustment_multiple_products_does_not_zero_unselected_stock(self):
        second = self.env["product.product"].create({
            "name": "Quick Adjustment Second Product",
            "is_storable": True,
            "standard_price": 15.0,
        })
        untouched = self.env["product.product"].create({
            "name": "Quick Adjustment Third Product",
            "is_storable": True,
            "standard_price": 18.0,
        })
        self._configure_manual_quick_adjustment([self.product, second, untouched])
        self._set_location_quantity(self.product, 10.0)
        self._set_location_quantity(second, 20.0)
        self._set_location_quantity(untouched, 30.0)

        adjustment = self.env["ff.inventory.quick.adjustment"].create({
            "company_id": self.warehouse.company_id.id,
            "warehouse_id": self.warehouse.id,
            "location_id": self.location.id,
            "variance_reason": "cogs",
            "line_ids": [
                (0, 0, {"product_id": self.product.id, "counted_qty": 4.0}),
                (0, 0, {"product_id": second.id, "counted_qty": 25.0}),
            ],
        })
        adjustment.action_apply()

        self.assertEqual(adjustment.state, "applied")
        self.assertAlmostEqual(self._location_quantity(self.product), 4.0, places=6)
        self.assertAlmostEqual(self._location_quantity(second), 25.0, places=6)
        self.assertAlmostEqual(self._location_quantity(untouched), 30.0, places=6)

    def test_count_line_can_be_deleted_before_sheet_submission(self):
        session = self._session()
        session.action_start()
        sheet = session.sheet_ids
        sheet.action_start()
        line = self.env["ff.inventory.count.line"].create({
            "sheet_id": sheet.id,
            "product_id": self.product.id,
            "counted_qty": 1.0,
        })
        line.unlink()
        self.assertFalse(line.exists())

    def test_supervisor_can_reopen_submitted_sheet_before_consolidation(self):
        session = self._session()
        session.action_start()
        sheet = session.sheet_ids
        sheet.action_start()
        self.env["ff.inventory.count.line"].create({
            "sheet_id": sheet.id,
            "product_id": self.product.id,
            "counted_qty": 1.0,
        })
        sheet.action_submit()
        sheet.action_reset_to_draft()
        self.assertEqual(sheet.state, "draft")

    def test_count_template_action_is_available_only_while_counting(self):
        session = self._session()
        session.action_start()
        sheet = session.sheet_ids
        sheet.action_start()
        self.assertEqual(sheet.action_download_import_template()["type"], "ir.actions.act_url")
        self.assertEqual(sheet.action_download_import_template()["target"], "download")

    def test_count_line_import_uses_standard_import_action(self):
        session = self._session()
        session.action_start()
        sheet = session.sheet_ids
        sheet.action_start()
        action = sheet.action_open_line_import()
        self.assertEqual(action["type"], "ir.actions.client")
        self.assertEqual(action["tag"], "import")
        self.assertEqual(action["params"]["active_model"], "ff.inventory.count.line")

    def test_standard_import_template_is_exposed_on_count_line_model(self):
        template = self.env["ff.inventory.count.line"].get_import_templates()
        self.assertEqual(len(template), 1)
        self.assertEqual(
            template[0]["template"],
            "/ff_smart_inventory_count/static/xlsx/count_lines_import_template.xlsx",
        )

    def test_import_line_resolves_barcode_and_backfills_export_fields(self):
        self.product.barcode = "SMART-IMPORT-001"
        session = self._session()
        session.action_start()
        sheet = session.sheet_ids
        sheet.action_start()
        line = self.env["ff.inventory.count.line"].create({
            "sheet_id": sheet.id,
            "barcode_reference": "SMART-IMPORT-001",
            "counted_qty": 2.0,
        })
        self.assertEqual(line.product_id, self.product)
        self.assertEqual(line.product_barcode, "SMART-IMPORT-001")

    def test_active_session_cannot_be_deleted(self):
        session = self._session()
        session.action_start()
        with self.assertRaises(UserError):
            session.unlink()

    def test_location_assignment_is_immutable_after_start(self):
        session = self._session()
        assignment = session.assignment_ids
        session.action_start()
        with self.assertRaises(UserError):
            assignment.write({"location_id": self.warehouse.view_location_id.id})
        with self.assertRaises(UserError):
            assignment.unlink()

    def test_session_setup_is_immutable_after_start(self):
        session = self._session()
        session.action_start()
        with self.assertRaises(UserError):
            session.write({"warehouse_id": self.warehouse.id})
        with self.assertRaises(UserError):
            session.write({"movement_policy": "freeze"})

    def test_consolidated_results_cannot_change_generated_quantities(self):
        session = self._session()
        line = self.env["ff.inventory.count.consolidated.line"].create({
            "session_id": session.id,
            "product_id": self.product.id,
            "location_id": self.location.id,
            "product_uom_id": self.product.uom_id.id,
            "theoretical_qty": 5.0,
            "counted_qty": 3.0,
        })
        with self.assertRaises(AccessError):
            line.write({"counted_qty": 4.0})

    def test_manual_stock_quant_inventory_write_is_blocked(self):
        quant = self.env["stock.quant"].create({
            "product_id": self.product.id,
            "location_id": self.location.id,
        })
        with self.assertRaises(UserError):
            quant.with_context(inventory_mode=True).write({"inventory_quantity": 1.0})

    def test_zero_inventory_initialization_is_not_blocked(self):
        """Enabling stock tracking may initialize a zero-quantity quant."""
        quant = self.env["stock.quant"].with_context(inventory_mode=True).create({
            "product_id": self.product.id,
            "location_id": self.location.id,
            "inventory_quantity": 0.0,
        })
        self.assertEqual(quant.quantity, 0.0)

    def test_tracking_toggle_does_not_trigger_inventory_adjustment(self):
        product = self.env["product.product"].create({
            "name": "Tracking Toggle Test Product",
            "is_storable": False,
        })
        product.write({"is_storable": True})
        self.assertTrue(product.is_storable)

    def test_tracking_reset_context_is_not_a_manual_adjustment(self):
        quant = self.env["stock.quant"].create({
            "product_id": self.product.id,
            "location_id": self.location.id,
            "quantity": 1.0,
            "inventory_quantity": 0.0,
        })
        quant.with_context(ff_inventory_tracking_reset=True)._apply_inventory()
        self.assertEqual(quant.quantity, 0.0)

    def test_count_user_cannot_read_another_users_sheet(self):
        count_group = self.env.ref("ff_smart_inventory_count.group_count_user")
        user_a = self.env["res.users"].create({
            "name": "Smart Count User A",
            "login": "smart-count-a@example.test",
            "group_ids": [(6, 0, [count_group.id])],
        })
        user_b = self.env["res.users"].create({
            "name": "Smart Count User B",
            "login": "smart-count-b@example.test",
            "group_ids": [(6, 0, [count_group.id])],
        })
        session = self._session([(user_a, self.location), (user_b, self.location)])
        session.action_start()
        sheet_a = session.sheet_ids.filtered(lambda sheet: sheet.assigned_user_id == user_a)
        sheet_b = session.sheet_ids.filtered(lambda sheet: sheet.assigned_user_id == user_b)
        visible_to_a = self.env["ff.inventory.count.sheet"].with_user(user_a).search(
            [("id", "in", (sheet_a | sheet_b).ids)]
        )
        self.assertEqual(visible_to_a, sheet_a)

    def test_consolidation_keeps_lot_and_package_identity(self):
        self.product.tracking = "lot"
        lot = self.env["stock.lot"].create({
            "name": "SMART-LOT-001",
            "product_id": self.product.id,
            "company_id": self.warehouse.company_id.id,
        })
        package = self.env["stock.package"].create({"name": "SMART-PACK-001"})
        session = self._session()
        session.action_start()
        sheet = session.sheet_ids
        sheet.action_start()
        self.env["ff.inventory.count.line"].create({
            "sheet_id": sheet.id,
            "product_id": self.product.id,
            "lot_id": lot.id,
            "package_id": package.id,
            "counted_qty": 2.0,
        })
        sheet.action_submit()
        session.action_consolidate()
        result = session.consolidated_line_ids.filtered(
            lambda line: line.product_id == self.product
            and line.lot_id == lot
            and line.package_id == package
        )
        self.assertEqual(len(result), 1)
        self.assertEqual(result.lot_id, lot)
        self.assertEqual(result.package_id, package)

    def test_full_session_adds_missing_stock_as_zero_count(self):
        missing_product = self.env["product.product"].create({
            "name": "Full Count Missing Product",
            "is_storable": True,
            "standard_price": 9.0,
        })
        self._set_location_quantity(missing_product, 5.0)
        session = self._session()
        session.action_start()
        sheet = session.sheet_ids
        sheet.action_start()
        self.env["ff.inventory.count.line"].create({
            "sheet_id": sheet.id,
            "product_id": self.product.id,
            "counted_qty": 2.0,
        })
        sheet.action_submit()
        session.action_consolidate()

        missing_line = session.consolidated_line_ids.filtered(
            lambda line: line.product_id == missing_product
        )
        self.assertEqual(len(missing_line), 1)
        self.assertEqual(missing_line.theoretical_qty, 5.0)
        self.assertEqual(missing_line.counted_qty, 0.0)
        self.assertEqual(missing_line.reconciliation_status, "pending")

    def test_missing_account_configuration_fails_before_stock_change(self):
        company = self.warehouse.company_id
        company.write({
            "inventory_count_journal_id": False,
            "inventory_count_damage_account_id": False,
            "inventory_count_employee_loss_account_id": False,
            "inventory_count_cogs_account_id": False,
        })
        session = self._session()
        line = self.env["ff.inventory.count.consolidated.line"].create({
            "session_id": session.id,
            "product_id": self.product.id,
            "location_id": self.location.id,
            "product_uom_id": self.product.uom_id.id,
            "theoretical_qty": 1.0,
            "counted_qty": 0.0,
            "reconciliation_status": "adjust",
            "variance_reason": "cogs",
        })
        with self.assertRaises(ValidationError):
            line.apply_adjustment()
        self.assertFalse(line.applied)
        self.assertFalse(line.account_move_id)

    def test_session_rejects_cross_company_warehouse(self):
        other_company = self.env["res.company"].create({"name": "Smart Count Other Company"})
        other_warehouse = self.env["stock.warehouse"].create({
            "name": "Smart Other Warehouse",
            "code": "SC2",
            "company_id": other_company.id,
        })
        with self.assertRaises(UserError):
            self.env["ff.inventory.count.session"].create({
                "warehouse_id": other_warehouse.id,
                "company_id": self.warehouse.company_id.id,
                "location_ids": [(6, 0, [other_warehouse.lot_stock_id.id])],
            })

    def test_variance_application_posts_accounting_move(self):
        journal = self._journal()
        valuation_account = self._account("SC1001", "Smart Count Valuation", "asset_current")
        variance_account = self._account("SC4001", "Smart Count COGS", "expense")
        self.assertTrue(journal and valuation_account and variance_account)
        company = self.warehouse.company_id
        company.write({
            "inventory_count_journal_id": journal.id,
            "inventory_count_cogs_account_id": variance_account.id,
            "account_stock_journal_id": journal.id,
        })
        category = self.env["product.category"].create({
            "name": "Smart Count Valuation Category",
            "property_stock_valuation_account_id": valuation_account.id,
        })
        self.product.categ_id = category
        session = self._session()
        line = self.env["ff.inventory.count.consolidated.line"].create({
            "session_id": session.id,
            "product_id": self.product.id,
            "location_id": self.location.id,
            "product_uom_id": self.product.uom_id.id,
            "theoretical_qty": 1.0,
            "counted_qty": 0.0,
            "reconciliation_status": "adjust",
            "variance_reason": "cogs",
        })
        line.apply_adjustment()
        self.assertTrue(line.applied)
        self.assertEqual(line.account_move_id.state, "posted")

    def test_opening_inventory_uses_opening_account(self):
        journal = self._journal()
        valuation_account = self._account("SC1002", "Smart Count Opening Valuation", "asset_current")
        opening_account = self._account("SC3001", "Smart Count Opening", "liability_current")
        self.assertTrue(journal and valuation_account and opening_account)
        company = self.warehouse.company_id
        company.write({
            "inventory_count_journal_id": journal.id,
            "inventory_count_opening_account_id": opening_account.id,
            "account_stock_journal_id": journal.id,
        })
        category = self.env["product.category"].create({
            "name": "Smart Count Opening Category",
            "property_stock_valuation_account_id": valuation_account.id,
        })
        self.product.categ_id = category
        second_product = self.env["product.product"].create({
            "name": "Smart Count Second Opening Product",
            "is_storable": True,
            "standard_price": 20.0,
            "categ_id": category.id,
        })
        session = self._session()
        session.count_type = "opening"
        lines = self.env["ff.inventory.count.consolidated.line"].create([
            {
                "session_id": session.id,
                "product_id": self.product.id,
                "location_id": self.location.id,
                "product_uom_id": self.product.uom_id.id,
                "theoretical_qty": 0.0,
                "counted_qty": 4.0,
                "reconciliation_status": "adjust",
                "variance_reason": "opening",
            },
            {
                "session_id": session.id,
                "product_id": second_product.id,
                "location_id": self.location.id,
                "product_uom_id": second_product.uom_id.id,
                "theoretical_qty": 0.0,
                "counted_qty": 3.0,
                "reconciliation_status": "adjust",
                "variance_reason": "opening",
            },
        ])
        session._apply_consolidated_adjustments(lines)
        move = lines[0].account_move_id
        self.assertTrue(all(lines.mapped("applied")))
        self.assertEqual(lines.mapped("account_move_id"), move)
        self.assertEqual(move.state, "posted")
        self.assertEqual(set(move.line_ids.mapped("account_id").ids), {valuation_account.id, opening_account.id})
        self.assertEqual(sum(move.line_ids.filtered(lambda line: line.account_id == valuation_account).mapped("debit")), 100.0)
        self.assertEqual(sum(move.line_ids.filtered(lambda line: line.account_id == opening_account).mapped("credit")), 100.0)

    def test_opening_count_sets_reason_during_consolidation(self):
        session = self._session()
        session.count_type = "opening"
        session.action_start()
        sheet = session.sheet_ids
        sheet.action_start()
        self.env["ff.inventory.count.line"].create({
            "sheet_id": sheet.id,
            "product_id": self.product.id,
            "counted_qty": 4.0,
        })
        sheet.action_submit()
        session.action_consolidate()
        self.assertTrue(session.consolidated_line_ids)
        self.assertTrue(all(
            line.variance_reason == "opening"
            for line in session.consolidated_line_ids
        ))

    def test_session_default_variance_reason_preserves_line_override(self):
        session = self._session()
        line = self.env["ff.inventory.count.consolidated.line"].create({
            "session_id": session.id,
            "product_id": self.product.id,
            "location_id": self.location.id,
            "product_uom_id": self.product.uom_id.id,
            "theoretical_qty": 5.0,
            "counted_qty": 3.0,
        })
        session.default_variance_reason = "cogs"
        self.assertEqual(line.variance_reason, "cogs")
        line.variance_reason = "damage"
        session.default_variance_reason = "employee_loss"
        self.assertEqual(line.variance_reason, "damage")

    def test_opening_count_clears_regular_default_reason(self):
        session = self._session()
        session.default_variance_reason = "cogs"
        session.count_type = "opening"
        self.assertFalse(session.default_variance_reason)
        session.write({"default_variance_reason": "damage"})
        self.assertFalse(session.default_variance_reason)

    def test_inventory_adjustment_reason_is_available(self):
        session_reasons = dict(
            self.env["ff.inventory.count.session"]._fields["default_variance_reason"].selection
        )
        line_reasons = dict(
            self.env["ff.inventory.count.consolidated.line"]._fields["variance_reason"].selection
        )
        self.assertEqual(session_reasons["inventory_adjustment"], "Inventory Adjustment")
        self.assertEqual(line_reasons["inventory_adjustment"], "Inventory Adjustment")

    def test_real_time_valuation_posts_one_grouped_entry_per_batch(self):
        valuation_account = self._account("SC1003", "Smart Count Realtime Valuation", "asset_current")
        variance_account = self._account("SC4002", "Smart Count Realtime COGS", "expense")
        damage_account = self._account("SC4005", "Smart Count Realtime Damage", "expense")
        loss_account = self._account("SC4004", "Smart Count Realtime Inventory Loss", "expense")
        journal = self._journal()
        loss_location = self.env["stock.location"].search([
            ("usage", "=", "inventory"), ("company_id", "in", [False, self.warehouse.company_id.id])
        ], limit=1)
        if not all((valuation_account, variance_account, damage_account, loss_account, journal, loss_location)):
            self.skipTest("The disposable database has no stock-account inventory loss setup")
        company = self.warehouse.company_id
        company.write({
            "inventory_count_journal_id": journal.id,
            "inventory_count_cogs_account_id": variance_account.id,
            "inventory_count_damage_account_id": damage_account.id,
            "account_stock_journal_id": journal.id,
        })
        loss_location.valuation_account_id = loss_account
        category = self.env["product.category"].create({
            "name": "Smart Count Real-Time Category",
            "property_cost_method": "standard",
            "property_valuation": "real_time",
            "property_stock_valuation_account_id": valuation_account.id,
        })
        self.product.categ_id = category
        self.product.property_stock_inventory = loss_location
        second_product = self.env["product.product"].create({
            "name": "Smart Count Second Real-Time Product",
            "is_storable": True,
            "standard_price": 20.0,
            "categ_id": category.id,
            "property_stock_inventory": loss_location.id,
        })
        session = self._session()
        lines = self.env["ff.inventory.count.consolidated.line"].create([
            {
                "session_id": session.id,
                "product_id": self.product.id,
                "location_id": self.location.id,
                "product_uom_id": self.product.uom_id.id,
                "theoretical_qty": 0.0,
                "counted_qty": 1.0,
                "reconciliation_status": "adjust",
                "variance_reason": "cogs",
            },
            {
                "session_id": session.id,
                "product_id": second_product.id,
                "location_id": self.location.id,
                "product_uom_id": second_product.uom_id.id,
                "theoretical_qty": 0.0,
                "counted_qty": 1.0,
                "reconciliation_status": "adjust",
                "variance_reason": "damage",
            },
        ])
        session._apply_consolidated_adjustments(lines)
        stock_moves = self.env["stock.move"].search([
            ("ff_inventory_count_line_id", "in", lines.ids),
        ])
        self.assertTrue(all(lines.mapped("account_move_id")))
        self.assertEqual(lines.mapped("account_move_id"), stock_moves.mapped("account_move_id")[:1])
        move = lines[0].account_move_id
        self.assertEqual(
            set(move.line_ids.mapped("account_id").ids),
            {valuation_account.id, variance_account.id, damage_account.id},
        )
        self.assertNotIn(loss_account, move.line_ids.mapped("account_id"))
        self.assertEqual(sum(move.line_ids.filtered(lambda aml: aml.account_id == valuation_account).mapped("debit")), 30.0)
        self.assertEqual(sum(move.line_ids.filtered(lambda aml: aml.account_id == variance_account).mapped("credit")), 10.0)
        self.assertEqual(sum(move.line_ids.filtered(lambda aml: aml.account_id == damage_account).mapped("credit")), 20.0)

    def test_real_time_opening_nets_to_valuation_and_opening_accounts(self):
        valuation_account = self._account("SC1004", "Smart Count Realtime Opening Valuation", "asset_current")
        opening_account = self._account("SC3002", "Smart Count Realtime Opening", "liability_current")
        loss_account = self._account("SC4003", "Smart Count Realtime Loss", "expense")
        journal = self._journal()
        loss_location = self.env["stock.location"].search([
            ("usage", "=", "inventory"), ("company_id", "in", [False, self.warehouse.company_id.id])
        ], limit=1)
        if not all((valuation_account, opening_account, loss_account, journal, loss_location)):
            self.skipTest("The disposable database has no complete stock-account setup")

        company = self.warehouse.company_id
        company.write({
            "inventory_count_journal_id": journal.id,
            "inventory_count_opening_account_id": opening_account.id,
            "account_stock_journal_id": journal.id,
        })
        loss_location.valuation_account_id = loss_account
        category = self.env["product.category"].create({
            "name": "Smart Count Real-Time Opening Category",
            "property_cost_method": "standard",
            "property_valuation": "real_time",
            "property_stock_valuation_account_id": valuation_account.id,
        })
        self.product.write({
            "categ_id": category.id,
            "property_stock_inventory": loss_location.id,
        })
        second_product = self.env["product.product"].create({
            "name": "Smart Count Second Real-Time Opening Product",
            "is_storable": True,
            "standard_price": 20.0,
            "categ_id": category.id,
            "property_stock_inventory": loss_location.id,
        })
        session = self._session()
        session.count_type = "opening"
        lines = self.env["ff.inventory.count.consolidated.line"].create([
            {
                "session_id": session.id,
                "product_id": self.product.id,
                "location_id": self.location.id,
                "product_uom_id": self.product.uom_id.id,
                "theoretical_qty": 0.0,
                "counted_qty": 3.0,
                "reconciliation_status": "adjust",
                "variance_reason": "opening",
            },
            {
                "session_id": session.id,
                "product_id": second_product.id,
                "location_id": self.location.id,
                "product_uom_id": second_product.uom_id.id,
                "theoretical_qty": 0.0,
                "counted_qty": 2.0,
                "reconciliation_status": "adjust",
                "variance_reason": "opening",
            },
        ])
        session._apply_consolidated_adjustments(lines)

        stock_moves = self.env["stock.move"].search([
            ("ff_inventory_count_line_id", "in", lines.ids),
        ])
        self.assertTrue(all(lines.mapped("account_move_id")))
        valuation_move = lines[0].account_move_id
        self.assertEqual(lines.mapped("account_move_id"), valuation_move)
        self.assertEqual(stock_moves.mapped("account_move_id"), valuation_move)
        self.assertEqual(valuation_move.state, "posted")
        self.assertEqual(
            set(valuation_move.line_ids.mapped("account_id").ids),
            {valuation_account.id, opening_account.id},
        )
        self.assertEqual(
            sum(valuation_move.line_ids.filtered(lambda aml: aml.account_id == valuation_account).mapped("debit")),
            70.0,
        )
        self.assertEqual(
            sum(valuation_move.line_ids.filtered(lambda aml: aml.account_id == opening_account).mapped("credit")),
            70.0,
        )
        self.assertFalse(valuation_move.line_ids.filtered(lambda aml: aml.account_id == loss_account))
