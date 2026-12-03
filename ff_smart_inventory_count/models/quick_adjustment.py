from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class InventoryQuickAdjustment(models.Model):
    _name = "ff.inventory.quick.adjustment"
    _description = "Quick Inventory Adjustment"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _check_company_auto = True
    _order = "id desc"

    name = fields.Char(default="New", required=True, copy=False, readonly=True)
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company, check_company=True
    )
    warehouse_id = fields.Many2one("stock.warehouse", required=True, check_company=True)
    location_id = fields.Many2one(
        "stock.location", required=True, check_company=True,
        domain="[('usage', '=', 'internal'), ('company_id', 'in', [False, company_id])]",
    )
    scheduled_date = fields.Date(default=fields.Date.context_today, required=True)
    variance_reason = fields.Selection([
        ("damage", "Damaged Products"),
        ("employee_loss", "Employee Loss"),
        ("cogs", "Recognize Cost of Goods Sold"),
    ], required=True, default="damage")
    state = fields.Selection([
        ("draft", "Draft"), ("applied", "Applied"), ("cancelled", "Cancelled"),
    ], default="draft", required=True, tracking=True)
    line_ids = fields.One2many("ff.inventory.quick.adjustment.line", "adjustment_id")
    session_id = fields.Many2one("ff.inventory.count.session", readonly=True, copy=False)
    account_move_id = fields.Many2one("account.move", readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("ff.inventory.quick.adjustment") or "New"
        return super().create(vals_list)

    def _require_supervisor(self):
        if not (
            self.env.user.has_group("ff_smart_inventory_count.group_count_manager")
            or self.env.user.has_group("stock.group_stock_manager")
            or self.env.is_superuser()
        ):
            raise AccessError(_("Only an inventory supervisor can apply quick adjustments."))

    @api.constrains("warehouse_id", "location_id", "company_id")
    def _check_location(self):
        for rec in self:
            if rec.location_id and rec.location_id.usage != "internal":
                raise ValidationError(_("Quick adjustments must use an internal stock location."))
            if rec.warehouse_id and rec.location_id and not self.env["stock.location"].search_count([
                ("id", "=", rec.location_id.id),
                ("id", "child_of", rec.warehouse_id.view_location_id.id),
            ]):
                raise ValidationError(_("The selected location must belong to the selected warehouse."))

    def action_apply(self):
        self.ensure_one()
        self._require_supervisor()
        if self.state != "draft":
            raise UserError(_("Only draft quick adjustments can be applied."))
        if not self.line_ids:
            raise ValidationError(_("Add at least one product before applying the adjustment."))

        # Keep a standard count session as the audit trail, without requiring
        # the user to prepare sheets, assign counters, or submit a full count.
        session = self.env["ff.inventory.count.session"].create({
            "company_id": self.company_id.id,
            "warehouse_id": self.warehouse_id.id,
            "location_ids": [(6, 0, [self.location_id.id])],
            "count_scope": "locations",
            "count_type": "regular",
            "scheduled_date": self.scheduled_date,
            "state": "approved",
            "count_start_datetime": fields.Datetime.now(),
            "count_end_datetime": fields.Datetime.now(),
        })
        Quant = self.env["stock.quant"].sudo()
        consolidated_vals = []
        for line in self.line_ids:
            quant = Quant._gather(
                line.product_id,
                self.location_id,
                lot_id=line.lot_id,
                package_id=line.package_id,
                owner_id=line.owner_id,
                strict=True,
            )
            theoretical = sum(quant.mapped("quantity"))
            consolidated_vals.append({
                "session_id": session.id,
                "product_id": line.product_id.id,
                "location_id": self.location_id.id,
                "lot_id": line.lot_id.id or False,
                "package_id": line.package_id.id or False,
                "owner_id": line.owner_id.id or False,
                "product_uom_id": line.product_id.uom_id.id,
                "theoretical_qty": theoretical,
                "counted_qty": line.counted_qty,
                "variance_reason": self.variance_reason,
                "reconciliation_status": "adjust",
            })
        consolidated = self.env["ff.inventory.count.consolidated.line"].create(consolidated_vals)
        move = session._apply_consolidated_adjustments(consolidated)
        session.write({"state": "done"})
        self.write({
            "state": "applied",
            "session_id": session.id,
            "account_move_id": move.id or False,
        })
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "view_mode": "form",
            "res_id": self.id,
            "target": "current",
        }

    def action_cancel(self):
        for rec in self:
            if rec.state == "draft":
                rec.state = "cancelled"


class InventoryQuickAdjustmentLine(models.Model):
    _name = "ff.inventory.quick.adjustment.line"
    _description = "Quick Inventory Adjustment Line"
    _check_company_auto = True

    adjustment_id = fields.Many2one(
        "ff.inventory.quick.adjustment", required=True, ondelete="cascade", check_company=True
    )
    company_id = fields.Many2one(related="adjustment_id.company_id", store=True)
    product_id = fields.Many2one("product.product", required=True, check_company=True)
    lot_id = fields.Many2one("stock.lot", check_company=True)
    package_id = fields.Many2one("stock.package", check_company=True)
    owner_id = fields.Many2one("res.partner", check_company=True)
    product_uom_id = fields.Many2one("uom.uom", related="product_id.uom_id", readonly=True)
    theoretical_qty = fields.Float(
        string="Current Quantity", compute="_compute_theoretical_qty", digits="Product Unit of Measure", readonly=True
    )
    counted_qty = fields.Float(string="New Quantity", required=True, digits="Product Unit of Measure")
    variance_qty = fields.Float(
        string="Difference", compute="_compute_variance", digits="Product Unit of Measure", readonly=True
    )

    @api.depends("product_id", "adjustment_id.location_id", "lot_id", "package_id", "owner_id")
    def _compute_theoretical_qty(self):
        Quant = self.env["stock.quant"].sudo()
        for rec in self:
            if not rec.product_id or not rec.adjustment_id.location_id:
                rec.theoretical_qty = 0.0
                continue
            quant = Quant._gather(
                rec.product_id,
                rec.adjustment_id.location_id,
                lot_id=rec.lot_id,
                package_id=rec.package_id,
                owner_id=rec.owner_id,
                strict=True,
            )
            rec.theoretical_qty = sum(quant.mapped("quantity"))

    @api.depends("theoretical_qty", "counted_qty")
    def _compute_variance(self):
        for rec in self:
            rec.variance_qty = rec.counted_qty - rec.theoretical_qty

    @api.constrains("counted_qty")
    def _check_counted_qty(self):
        for rec in self:
            if rec.counted_qty < 0:
                raise ValidationError(_("New quantity cannot be negative."))

    @api.constrains("product_id", "adjustment_id")
    def _check_line_state(self):
        for rec in self:
            if rec.adjustment_id.state != "draft":
                raise ValidationError(_("Quick adjustment lines can only be changed while the adjustment is in draft."))

    _product_location_uniq = models.Constraint(
        "UNIQUE(adjustment_id, product_id, lot_id, package_id, owner_id)",
        "The same product identity can only appear once in a quick adjustment.",
    )
