from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class ResCompany(models.Model):
    _inherit = "res.company"

    inventory_count_adjustment_account_id = fields.Many2one(
        "account.account", string="Inventory Adjustment Account",
        compute="_compute_inventory_count_adjustment_account_id",
        help="Account used for the generic inventory adjustment variance reason.",
    )

    @api.depends()
    def _compute_inventory_count_adjustment_account_id(self):
        settings_model = self.env["res.config.settings"]
        for company in self:
            location = settings_model._get_inventory_count_loss_location(company)
            company.inventory_count_adjustment_account_id = location.valuation_account_id

    inventory_count_journal_id = fields.Many2one(
        "account.journal", string="Inventory Count Journal", check_company=True,
        domain="[('type', '=', 'general')]",
        help="General journal used for accounting entries created by approved inventory count variances.",
    )
    inventory_count_opening_account_id = fields.Many2one(
        "account.account", string="Opening Inventory Account", check_company=True,
        domain="[('deprecated', '=', False)]",
        help="Offset account used for the first-period inventory count and opening stock balance.",
    )
    inventory_count_damage_account_id = fields.Many2one(
        "account.account", string="Damaged Products Account", check_company=True,
        domain="[('deprecated', '=', False)]",
        help="Debit or credit account used when the variance reason is damaged products.",
    )
    inventory_count_employee_loss_account_id = fields.Many2one(
        "account.account", string="Employee Loss Account", check_company=True,
        domain="[('deprecated', '=', False)]",
        help="Debit or credit account used when the variance reason is employee loss.",
    )
    inventory_count_cogs_account_id = fields.Many2one(
        "account.account", string="Inventory Count COGS Account", check_company=True,
        domain="[('deprecated', '=', False)]",
        help="Debit or credit account used when the variance is recognized as cost of goods sold.",
    )


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    inventory_count_loss_account_id = fields.Many2one(
        "account.account",
        string="Inventory Adjustments Loss Account",
        compute="_compute_inventory_count_loss_account_id",
        inverse="_inverse_inventory_count_loss_account_id",
        domain="[('company_ids', 'in', [company_id]), ('account_type', 'not in', ('asset_receivable', 'liability_payable', 'asset_cash', 'liability_credit_card'))]",
        help=(
            "Loss account on this company's standard Inventory adjustment location. "
            "It is used by Smart Inventory Count and standard Odoo stock adjustments."
        ),
    )

    def _get_inventory_count_loss_location(self, company):
        """Return the same company default location used by stock.quant."""
        company = company or self.env.company
        location_id = (
            self.env["ir.default"]
            .with_company(company)
            ._get_model_defaults("product.template")
            .get("property_stock_inventory")
        )
        if not location_id:
            return self.env["stock.location"]
        return self.env["stock.location"].with_company(company).browse(location_id).exists()

    @api.depends("company_id")
    def _compute_inventory_count_loss_account_id(self):
        for settings in self:
            location = settings._get_inventory_count_loss_location(settings.company_id)
            settings.inventory_count_loss_account_id = location.valuation_account_id

    def _inverse_inventory_count_loss_account_id(self):
        for settings in self:
            location = settings._get_inventory_count_loss_location(settings.company_id)
            if not location:
                raise UserError(
                    _(
                        "This company has no default Inventory adjustment location. "
                        "Configure the standard inventory location before setting its loss account."
                    )
                )
            account = settings.inventory_count_loss_account_id
            if not account:
                raise ValidationError(_("An Inventory Adjustments Loss Account is required."))
            if settings.company_id not in account.company_ids:
                raise ValidationError(
                    _("The Inventory Adjustments Loss Account must belong to the selected company.")
                )
            location.write({"valuation_account_id": account.id})

    inventory_count_journal_id = fields.Many2one(
        related="company_id.inventory_count_journal_id", readonly=False,
    )
    inventory_count_opening_account_id = fields.Many2one(
        related="company_id.inventory_count_opening_account_id", readonly=False,
    )
    inventory_count_damage_account_id = fields.Many2one(
        related="company_id.inventory_count_damage_account_id", readonly=False,
    )
    inventory_count_employee_loss_account_id = fields.Many2one(
        related="company_id.inventory_count_employee_loss_account_id", readonly=False,
    )
    inventory_count_cogs_account_id = fields.Many2one(
        related="company_id.inventory_count_cogs_account_id", readonly=False,
    )
