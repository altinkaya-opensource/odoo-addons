# Copyright 2026 Altinkaya Enclosures
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo.tests import common


@common.tagged("post_install", "-at_install")
class TestMenuBadge(common.HttpCase):
    def setUp(self):
        super().setUp()
        self.login = "ThemeBadge16"
        common.new_test_user(
            self.env,
            login=self.login,
            context={"no_reset_password": True},
            dark_mode=False,
            dark_mode_device_dependent=False,
        )
        records = self.env["res.partner.category"].create(
            [{"name": f"Badge {i}"} for i in range(102)]
        )
        self.env["ir.rule"].create(
            {
                "name": "Hide one badge record",
                "model_id": self.env.ref("base.model_res_partner_category").id,
                "domain_force": f"[('id', '!=', {records[3].id})]",
            }
        )
        search = self.env["ir.ui.view"].create(
            {
                "name": "Badge search",
                "model": "res.partner.category",
                "arch": """<search>
                    <filter name="matching" string="Matching"
                        domain="[('name', '!=', 'Badge 2')]"/>
                </search>""",
            }
        )
        action = self.env["ir.actions.act_window"].create(
            {
                "name": "Badge list",
                "res_model": "res.partner.category",
                "view_mode": "tree,form",
                "search_view_id": search.id,
                "domain": f"[('id', 'in', {records[:4].ids})]",
                "context": "{'search_default_matching': 1}",
            }
        )
        menus = self.env["ir.ui.menu"]
        app = menus.create({"name": "Badge app", "count_records": True})
        group = menus.create(
            {
                "name": "Badge group",
                "parent_id": app.id,
                "action": f"ir.actions.act_window,{action.id}",
                "count_records": True,
            }
        )
        first = menus.create(
            {
                "name": "Badge first",
                "parent_id": group.id,
                "action": f"ir.actions.act_window,{action.id}",
                "count_records": True,
                "sequence": 1,
            }
        )
        first.copy({"name": "Badge off", "count_records": False, "sequence": 4})
        boundary = menus.create(
            {
                "name": "Boundary",
                "parent_id": app.id,
                "count_records": True,
                "sequence": 50,
            }
        )
        for parent, size, sequence in (
            (group, 1, 2),
            (group, 0, 3),
            (boundary, 1, 1),
            (boundary, 99, 2),
            (app, 100, 100),
        ):
            subset = records[:size] if size < 2 else records[: size + 2]
            limited = action.copy({"domain": f"[('id', 'in', {subset.ids})]"})
            menus.create(
                {
                    "name": f"Badge {size}",
                    "action": f"ir.actions.act_window,{limited.id}",
                    "parent_id": parent.id,
                    "count_records": True,
                    "sequence": sequence,
                }
            )
        self.url = f"/web#menu_id={app.id}"

    def test_menu_record_counts(self):
        """Match the restricted user's list and sum only marked submenus."""
        self.browser_js(
            self.url,
            CHECK_BADGES.replace("CHECK_MENU", self.check_menu),
            "document.querySelector('.o_menu_sections .dropdown-toggle') !== null",
            login=self.login,
            timeout=120,
        )

    check_menu = """
    await expect(".o_pager_limit", "2");
    const toggle = ".o_menu_sections .dropdown-toggle";
    await expect(toggle + badge, "3");
    await expect(".o_menu_brand" + badge, "99+");
    document.querySelector(toggle).click();
    await expect(".o_menu_sections .dropdown-menu .dropdown-item" + badge, "2");
    const badges = document.querySelectorAll(".o_menu_sections .dropdown-menu" + badge);
    if (badges.length !== 2 || badges[1].textContent !== "1") {
        throw new Error("Incorrect submenu badges");
    }
    await expect(".o_menu_sections .o_nav_entry" + badge, "99+");
    const boundary = ".o_menu_sections > .dropdown:nth-child(2)";
    await expect(boundary + " .dropdown-toggle" + badge, "99+");
    document.querySelector(boundary + " .dropdown-toggle").click();
    await expect(boundary + " .dropdown-item:nth-child(2)" + badge, "99");
    document.querySelector(".o_altinkaya_launcher_button").click();
    await expect(".o_altinkaya_app" + badge, "99+");
"""


class TestMobileMenuBadge(TestMenuBadge):
    browser_size = "390x844"
    touch_enabled = True
    check_menu = """
    await expect(".o_altinkaya_mobile_title" + badge, "99+");
    document.querySelector(".o_altinkaya_mobile_burger button").click();
    await expect(".o_burger_menu_content li > div" + badge, "3");
    const child = await expect(".o_burger_menu_content li li" + badge, "2");
    if (getComputedStyle(child).textIndent !== "0px") {
        throw new Error("Badge inherited the submenu indentation");
    }
    await expect(".o_burger_menu_content li:nth-child(2) > div" + badge, "99+");
"""


CHECK_BADGES = """
(async () => {
    const expect = async (selector, value) => {
        for (let i = 0; i < 100; i++) {
            const node = document.querySelector(selector);
            if (node && node.textContent.trim() === value) return node;
            await new Promise((resolve) => setTimeout(resolve, 100));
        }
        throw new Error(selector + " expected " + value + " got " +
            document.querySelector(selector)?.textContent);
    };
    const badge = " .o_altinkaya_menu_badge";
    CHECK_MENU
    console.log("test successful");
})().catch((error) => console.error(error.message));
"""
