from odoo import _, models
from odoo.exceptions import UserError


class StockQuant(models.Model):
    """Make the Smart Inventory Count workflow the only manual adjustment path."""

    _inherit = "stock.quant"

    def _smart_count_adjustment_allowed(self):
        return bool(self.env.context.get("ff_smart_inventory_count_apply"))

    def _check_smart_count_adjustment(self):
        if not self._smart_count_adjustment_allowed():
            raise UserError(
                _(
                    "Manual inventory adjustments are disabled. "
                    "Use Smart Inventory Count sessions and supervisor approval."
                )
            )

    def create(self, vals_list):
        if self.env.context.get("inventory_mode") and not self._smart_count_adjustment_allowed():
            if any("inventory_quantity" in vals or "inventory_quantity_auto_apply" in vals for vals in vals_list):
                self._check_smart_count_adjustment()
        return super().create(vals_list)

    def write(self, vals):
        if self.env.context.get("inventory_mode") and not self._smart_count_adjustment_allowed():
            inventory_fields = {
                "inventory_quantity",
                "inventory_quantity_auto_apply",
                "inventory_quantity_set",
                "inventory_date",
            }
            if inventory_fields.intersection(vals):
                self._check_smart_count_adjustment()
        return super().write(vals)

    def action_apply_inventory(self, date=None):
        self._check_smart_count_adjustment()
        return super().action_apply_inventory(date=date)

    def _get_inventory_move_values(self, qty, location_id, location_dest_id, package_id=False, package_dest_id=False):
        values = super()._get_inventory_move_values(
            qty, location_id, location_dest_id, package_id=package_id, package_dest_id=package_dest_id
        )
        session_id = self.env.context.get("ff_inventory_count_session_id")
        if session_id and self._smart_count_adjustment_allowed():
            line = self.env["ff.inventory.count.consolidated.line"].search([
                ("session_id", "=", session_id),
                ("product_id", "=", self.product_id.id),
                ("location_id", "=", self.location_id.id),
                ("lot_id", "=", self.lot_id.id or False),
                ("package_id", "=", self.package_id.id or False),
                ("owner_id", "=", self.owner_id.id or False),
            ], limit=1)
            if line:
                values["ff_inventory_count_line_id"] = line.id
        return values

    def _apply_inventory(self, date=None):
        self._check_smart_count_adjustment()
        return super()._apply_inventory(date=date)
