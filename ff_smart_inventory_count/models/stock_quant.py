from odoo import _, models
from odoo.exceptions import UserError
from odoo.tools.float_utils import float_compare, float_is_zero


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

    @staticmethod
    def _inventory_target(vals):
        """Return the requested inventory quantity, if one was supplied."""
        if "inventory_quantity_auto_apply" in vals:
            return vals["inventory_quantity_auto_apply"] or 0.0
        if "inventory_quantity" in vals:
            return vals["inventory_quantity"] or 0.0
        return None

    def _inventory_quantity_changes(self, vals):
        """Whether *vals* would actually change stock, not just set a UI flag."""
        target = self._inventory_target(vals)
        if target is None:
            return False
        return any(
            float_compare(
                target,
                quant.quantity,
                precision_rounding=quant.product_id.uom_id.rounding,
            )
            for quant in self
        )

    def _inventory_create_changes(self, vals):
        """Avoid blocking Odoo's harmless zero-quantity quant initialization."""
        target = self._inventory_target(vals)
        if target is None:
            return False
        product = self.env["product.product"].browse(vals.get("product_id"))
        if not product.exists():
            return True
        domain = [
            ("product_id", "=", product.id),
            ("location_id", "=", vals.get("location_id")),
            ("lot_id", "=", vals.get("lot_id") or False),
            ("package_id", "=", vals.get("package_id") or False),
            ("owner_id", "=", vals.get("owner_id") or False),
        ]
        existing = self.env["stock.quant"].search(domain, limit=1)
        if existing:
            return existing._inventory_quantity_changes({"inventory_quantity": target})
        return not float_is_zero(target, precision_rounding=product.uom_id.rounding)

    def create(self, vals_list):
        if self.env.context.get("inventory_mode") and not self._smart_count_adjustment_allowed():
            if any(self._inventory_create_changes(vals) for vals in vals_list):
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
            if inventory_fields.intersection(vals) and self._inventory_quantity_changes(vals):
                self._check_smart_count_adjustment()
        return super().write(vals)

    def action_apply_inventory(self, date=None):
        if any(
            float_compare(
                quant.inventory_quantity,
                quant.quantity,
                precision_rounding=quant.product_id.uom_id.rounding,
            )
            for quant in self
        ):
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
        if any(
            float_compare(
                quant.inventory_quantity,
                quant.quantity,
                precision_rounding=quant.product_id.uom_id.rounding,
            )
            for quant in self
        ):
            self._check_smart_count_adjustment()
        return super()._apply_inventory(date=date)
