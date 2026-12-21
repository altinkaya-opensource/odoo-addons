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
