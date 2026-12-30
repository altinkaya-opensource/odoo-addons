"""
Created on Jan 16, 2019

@author: cq
"""

import logging
import unicodedata

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class ResPartner(models.Model):
    _inherit = "res.partner"

    def _search_nace_product_categ(self, operator, value):
        return [
            (
                "secondary_nace_ids.product_categ_ids",
                operator,
                value,
            )
        ]

    def _search_property_product_pricelist(self, operator, value):
        """
        Actually this is not a real property, but a computed field.
        It takes too long to search for all partners and then filter them.
        So we are searching for sale orders with the given pricelist.
        """
        so_list = self.env["sale.order"].search([("pricelist_id", operator, value)])
        return [("id", "in", so_list.mapped("partner_id").ids)]

    property_product_pricelist = fields.Many2one(
        search="_search_property_product_pricelist",
        company_dependent=True,
    )
    nace_product_categ_ids = fields.Many2many(
        comodel_name="product.category",
        search="_search_nace_product_categ",
    )
    z_contact_name = fields.Char("İlgili Kişi", size=64, required=False)
    z_tel_kampanya = fields.Boolean(
        "Kampanyalarda Aranmayacak",
        default=False,
        help="Seçili ise telefon kampanyalarında aranmayacak.",
    )
    z_kamp_2016A = fields.Boolean(
        "2016 Katalog için arandı",
        help="2016 Temmuz Katalog gönderme kampanyası icin arandi.",
    )
    z_kamp_2017A = fields.Boolean(
        "2017 Adres güncelleme için arandı",
        help="2017 Temmuz Adres günceleme için arandı.",
    )
    z_kat_postala = fields.Boolean(
        "Katalog Postala", help="Katalog Posta ile gönderilecek."
    )
    z_kat_postalandi = fields.Boolean(
        "Katalog Postalandi", help="Katalog Posta ile gönderildi."
    )
    z_kat_email = fields.Boolean(
        "Katalog E-mail", help="Katalog email ile gönderilecek."
    )
    v_cari_urun_count = fields.Integer(
        "Carinin Urunleri", compute="_compute_v_cari_urun_count"
    )
    # make country_id is required in res.partner
    country_id = fields.Many2one(required=True)
    segment_id = fields.Many2one(
        "res.partner.segment",
    )
    email_invalid = fields.Boolean(
        default=False,
        store=True,
        compute="_compute_email_invalid",
    )
    credit_insurance = fields.Boolean(
        default=False,
    )
    credit_insurance_validity = fields.Date()

    @api.model_create_multi
    def create(self, vals_list):
        """
        Make sure country_id is set to company country if not provided.
        """
        for vals in vals_list:
            if "country_id" not in vals or not vals.get("country_id"):
                vals["country_id"] = self.env.company.country_id.id

        partners = super().create(vals_list)
        partners._replace_default_accounts()
        return partners

    def write(self, vals):
        result = super().write(vals)
        if "user_id" in vals:
            companies = self.filtered("is_company")
            if companies:
                children = (
                    self.env["res.partner"]
                    .with_context(active_test=False)
                    .search([("parent_id", "in", companies.ids)])
                )
                if children:
                    children.write({"user_id": vals["user_id"]})
        return result

    def _replace_default_accounts(self):
        """Give new partners the accounts of their country.

        create() writes the default accounts after _check_country_accounts() ran
        for the new country, so run it again for the partners that ended up on
        the defaults. Other accounts were chosen by the user and stay.
        """
        defaults = self.default_get(
            ["property_account_receivable_id", "property_account_payable_id"]
        )
        self.filtered(
            lambda partner: all(
                partner[name].id == account_id for name, account_id in defaults.items()
            )
        )._check_country_accounts()

    @api.constrains("country_id")
    def _check_country_accounts(self):
        """
        Automatically change payable and receivable accounts when country is changed.
        :return:
        """
        AccountAccount = self.env["account.account"]
        for rec in self:
            country_default_currency = rec.country_id.default_currency_id
            commercial = rec.commercial_partner_id
            partner_move_lines = self.env["account.move.line"].search(
                [
                    ("partner_id", "=", commercial.id),
                    (
                        "account_id.account_type",
                        "in",
                        ("liability_payable", "asset_receivable"),
                    ),
                ]
            )
            if (
                rec == commercial
                and country_default_currency
                and not partner_move_lines
            ):
                payable_account = AccountAccount.search(
                    [
                        ("code", "=", f"320.{country_default_currency.name}"),
                        ("account_type", "=", "liability_payable"),
                    ],
                    limit=1,
                )
                receivable_account = AccountAccount.search(
                    [
                        ("code", "=", f"120.{country_default_currency.name}"),
                        ("account_type", "=", "asset_receivable"),
                    ],
                    limit=1,
                )
                if payable_account and receivable_account:
                    rec.property_account_payable_id = payable_account
                    rec.property_account_receivable_id = receivable_account

    @api.depends(lambda x: x._get_depends_compute_risk_exception())
    def _compute_risk_exception(self):
        """
        Inherited from account_financial_risk to add credit_insurance_validity
        :return:
        """
        res = super()._compute_risk_exception()
        for rec in self:
            if (
                rec.credit_insurance
                and rec.credit_insurance_validity < fields.Date.today()
            ):
                rec.risk_exception = True
        return res

    @api.depends("email")
    def _compute_email_invalid(self):
        for rec in self:
            try:
                if rec.email:
                    is_invalid = not bool(rec.email_check(rec.email))
                else:
                    is_invalid = False
            except:  # noqa: E722
                is_invalid = True
            _logger.info(f"Email {rec.email} is invalid: {is_invalid}")
            rec.email_invalid = is_invalid

    def _normalize_email(self, email):
        """Refuse letters outside English: Postmark rejects such an address,
        so no mail would reach the partner. partner_email_check lets them
        through because its validator accepts international addresses."""
        if not email.isascii():
            # ı has no decomposition, so NFKD alone would drop it.
            suggestion = unicodedata.normalize("NFKD", email.replace("ı", "i"))
            suggestion = suggestion.encode("ascii", "ignore").decode().lower()
            raise ValidationError(
                _(
                    "%(email)s contains letters that email servers do not accept,"
                    " such as ç, ğ, ı, İ, ö, ş or ü. Did you mean %(suggestion)s?",
                    email=email,
                    suggestion=suggestion,
                )
            )
        return super()._normalize_email(email)

    def action_view_v_cari_urun(self):
        action = self.env.ref("stock.stock_product_normal_action").read()[0]
        action["domain"] = [
            ("v_cari_urun", "=", self.id),
        ]
        return action

    def _compute_v_cari_urun_count(self):
        for rec in self:
            rec.v_cari_urun_count = self.env["product.product"].search_count(
                [
                    ("v_cari_urun", "=", rec.id),
                ]
            )
