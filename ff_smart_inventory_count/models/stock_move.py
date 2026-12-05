from odoo import fields, models


class StockMove(models.Model):
    _inherit = "stock.move"

    ff_inventory_count_line_id = fields.Many2one(
        "ff.inventory.count.consolidated.line",
        string="Smart Inventory Count Line",
        copy=False,
        index=True,
        ondelete="set null",
    )

    def _get_account_move_line_vals(self):
        values = super()._get_account_move_line_vals()
        self.ensure_one()
        count_line = self.ff_inventory_count_line_id
        if not count_line:
            return values

        reason = "opening" if count_line.session_id.count_type == "opening" else count_line.variance_reason
        account_by_reason = {
            "opening": count_line.company_id.inventory_count_opening_account_id,
            "damage": count_line.company_id.inventory_count_damage_account_id,
            "employee_loss": count_line.company_id.inventory_count_employee_loss_account_id,
            "cogs": count_line.company_id.inventory_count_cogs_account_id,
            "inventory_adjustment": count_line.company_id.inventory_count_adjustment_account_id,
        }
        counterpart_account = account_by_reason.get(reason)
        if not counterpart_account:
            return values
        counterpart_location = (
            self.location_id if self.location_id.valuation_account_id else self.location_dest_id
        )
        adjustment_account = counterpart_location.valuation_account_id
        if not adjustment_account:
            return values
        counterpart_side = "credit" if self.location_id.valuation_account_id else "debit"
        counterpart_line = next(
            (
                line_values
                for line_values in values
                if line_values["account_id"] == adjustment_account.id
                and line_values.get(counterpart_side)
            ),
            False,
        )
        if counterpart_line:
            counterpart_line["account_id"] = counterpart_account.id
        return values
