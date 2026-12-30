import re

from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase


class TestResPartnerSalespersonPropagation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.new_salesperson = cls.env["res.users"].create(
            {
                "name": "New Company Salesperson",
                "login": "new_company_salesperson",
            }
        )
        cls.company = cls.env["res.partner"].create(
            {
                "name": "Salesperson Propagation Company",
                "is_company": True,
                "user_id": cls.env.ref("base.user_root").id,
            }
        )
        cls.children = cls.env["res.partner"].create(
            [
                {
                    "name": "Child with another salesperson",
                    "parent_id": cls.company.id,
                    "user_id": cls.env.ref("base.user_admin").id,
                },
                {
                    "name": "Archived child",
                    "parent_id": cls.company.id,
                    "user_id": cls.env.ref("base.user_admin").id,
                    "active": False,
                },
            ]
        )

    def test_company_salesperson_propagates_to_children(self):
        self.company.user_id = self.new_salesperson

        self.assertEqual(self.children.user_id, self.new_salesperson)

        self.company.user_id = False

        self.assertFalse(self.children.user_id)


class TestPartnerEmailLetters(TransactionCase):
    """Postmark rejects addresses with Turkish letters, so saving one must
    fail and show the address written with English letters."""

    def assertRefused(self, email, suggestion):
        # The suggestion is in the message whatever the user's language.
        with self.assertRaisesRegex(ValidationError, re.escape(suggestion)):
            self.env["res.partner"].create({"name": "Letters", "email": email})

    def test_turkish_letters_are_refused_with_a_suggestion(self):
        self.assertRefused("ielcı@tcı.aero", "ielci@tci.aero")
        # email_validator accepts these as an international domain.
        self.assertRefused("info@özaslantarti.com", "info@ozaslantarti.com")
        # Lowercasing a capital İ leaves an invisible dot after the i.
        self.assertRefused("i\u0307nfo@bysotomasyon.com", "info@bysotomasyon.com")
        self.assertRefused("İNFO@BYS.COM", "info@bys.com")

    def test_english_addresses_still_save(self):
        partner = self.env["res.partner"].create(
            {"name": "Letters", "email": "Info@Example.com,sales@example.com"}
        )
        self.assertEqual(partner.email.lower(), "info@example.com,sales@example.com")


class TestPartnerCountryAccounts(TransactionCase):
    """A new partner gets the accounts of its country's currency, not the
    company-wide default accounts that create() fills in."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.accounts = {
            code: (
                cls._account(f"120.{code}", "asset_receivable"),
                cls._account(f"320.{code}", "liability_payable"),
            )
            for code in ("TRY", "EUR", "USD")
        }
        cls.countries = cls.env["res.country"].create(
            [
                {
                    "name": f"Test {code} country",
                    "code": country_code,
                    "default_currency_id": cls.env.ref(f"base.{code}").id,
                }
                for code, country_code in (("EUR", "Q1"), ("USD", "Q2"))
            ]
        )
        # Defaults of the current user win over the ones the database holds.
        for name, account in zip(
            ("property_account_receivable_id", "property_account_payable_id"),
            cls.accounts["TRY"],
            strict=True,
        ):
            cls.env["ir.default"].set(
                "res.partner", name, account.id, user_id=True, company_id=True
            )

    @classmethod
    def _account(cls, code, account_type):
        accounts = cls.env["account.account"]
        return accounts.search(
            [("code", "=", code), ("account_type", "=", account_type)], limit=1
        ) or accounts.create(
            {
                "name": code,
                "code": code,
                "account_type": account_type,
                "reconcile": True,
            }
        )

    def _partner(self, country, **values):
        return self.env["res.partner"].create(
            {
                "name": "Country Accounts",
                "country_id": country.id,
                # Set, so altinkaya_crm does not look for the country's team.
                "user_id": self.env.ref("base.user_admin").id,
                **values,
            }
        )

    def assertAccounts(self, partner, code):
        self.assertEqual(
            (
                partner.property_account_receivable_id,
                partner.property_account_payable_id,
            ),
            self.accounts[code],
        )

    def test_new_partner_gets_the_accounts_of_its_country(self):
        for country, code in zip(self.countries, ("EUR", "USD"), strict=True):
            with self.subTest(currency=code):
                self.assertAccounts(self._partner(country), code)

    def test_default_accounts_sent_by_the_form_are_replaced(self):
        receivable, payable = self.accounts["TRY"]
        partner = self._partner(
            self.countries[0],
            property_account_receivable_id=receivable.id,
            property_account_payable_id=payable.id,
        )
        self.assertAccounts(partner, "EUR")

    def test_chosen_accounts_stay(self):
        receivable, payable = self.accounts["USD"]
        partner = self._partner(
            self.countries[0],
            property_account_receivable_id=receivable.id,
            property_account_payable_id=payable.id,
        )
        self.assertAccounts(partner, "USD")

    def test_contact_follows_its_company(self):
        company = self._partner(self.countries[0], is_company=True)
        contact = self._partner(self.countries[1], parent_id=company.id)
        self.assertAccounts(contact, "EUR")
