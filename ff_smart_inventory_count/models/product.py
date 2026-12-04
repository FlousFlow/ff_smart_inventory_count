from odoo import api, fields, models


class ProductProduct(models.Model):
    _inherit = "product.product"

    reserved_qty = fields.Float(
        string="Reserved Quantity",
        compute="_compute_reserved_qty",
        digits="Product Unit",
        compute_sudo=False,
        help="Quantity on hand minus quantity free to use, using the active stock report context.",
    )

    @api.depends("qty_available", "free_qty")
    @api.depends_context(
        "lot_id",
        "owner_id",
        "package_id",
        "from_date",
        "to_date",
        "location",
        "warehouse_id",
        "allowed_company_ids",
        "is_storable",
    )
    def _compute_reserved_qty(self):
        for product in self:
            product.reserved_qty = product.qty_available - product.free_qty


class ProductTemplate(models.Model):
    _inherit = "product.template"

    def _reset_inventory(self):
        """Allow Odoo's bookkeeping when a product becomes storable.

        Odoo reconciles historical stock moves in ``_reset_inventory`` when
        Track Inventory is enabled. This is not a user-entered adjustment and
        must not be rejected by the Smart Inventory Count policy.
        """
        return super(ProductTemplate, self.with_context(
            ff_inventory_tracking_reset=True,
        ))._reset_inventory()
