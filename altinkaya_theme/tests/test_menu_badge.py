# Copyright 2026 Altinkaya Enclosures
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo.tests import common


@common.tagged("post_install", "-at_install")
class TestMenuBadge(common.HttpCase):
    def setUp(self):
        super().setUp()
        self.login = "ThemeBadge16"
        self.user = common.new_test_user(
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
        self.first = first
        self.records = records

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


class TestMenuBadgeCache(TestMenuBadge):
    def setUp(self):
        super().setUp()
        # Only the dropdown subscribes to these counters.
        self.first.parent_id.count_records = False
        self.first.count_domain = "[]"
        self.first.copy(
            {
                "name": "Domain overrides action and search defaults",
                "sequence": 5,
                "count_domain": (
                    f"['|', ('id', 'in', {self.records[2:7].ids}), "
                    f"('parent_id', '=', {self.records[0].id})]"
                ),
            }
        )
        form = self.first.action.copy({"view_mode": "form"})
        other = self.first.copy(
            {
                "name": "Form only",
                "action": f"ir.actions.act_window,{form.id}",
                "sequence": 6,
                "count_domain": f"[('id', '=', {self.records[8].id})]",
            }
        )
        self.assertEqual(other.count_model, "res.partner.category")
        self.assertFalse(self.first.parent_id.count_model)
        self.user.write(
            {"groups_id": [(4, self.env.ref("base.group_partner_manager").id)]}
        )
        self.check_menu = self.check_menu.replace(
            "RECORD_ID", str(self.records[5].id)
        ).replace("PARENT_ID", str(self.records[0].id))

    check_menu = """
    const toggle = document.querySelector(".o_menu_sections .dropdown-toggle");
    const selector = (n) => ".o_menu_sections .dropdown-menu .dropdown-item:nth-child("
        + n + ")" + badge;
    const calls = () => performance.getEntriesByType("resource").filter(
        (r) => r.name.endsWith("/res.partner.category/search_count")
    ).length;
    await expect(".o_menu_brand" + badge, "99+");
    performance.clearResourceTimings();
    toggle.click();
    await expect(selector(1), "2");
    await expect(selector(5), "4");
    await expect(selector(6), "1");
    const frame = () => new Promise((resolve) => requestAnimationFrame(resolve));
    toggle.click();
    await frame();
    await frame();
    const initial = calls();
    const now = Date.now;
    const start = now();
    try {
        Date.now = () => start + 170000;
        toggle.click();
        await expect(selector(5), "4");
        await frame();
        if (!initial || calls() !== initial) throw new Error("Cache miss on reopen");
        Date.now = () => start + 180001;
        document.dispatchEvent(new Event("visibilitychange"));
        await expect(selector(5), "4");
        await frame();
        if (calls() === initial) throw new Error("Cache did not expire");
    } finally {
        Date.now = now;
    }
    const orm = odoo.__WOWL_DEBUG__.root.env.services.orm;
    const model = "res.partner.category";
    const id = await orm.create(model, [{name: "New badge", parent_id: PARENT_ID}]);
    await expect(selector(5), "5");
    await orm.unlink(model, [id]);
    await expect(selector(5), "4");
    await orm.write(model, [RECORD_ID], {active: false});
    await expect(selector(5), "3");
    await orm.write(model, [RECORD_ID], {active: true});
    await expect(selector(5), "4");
    toggle.click();
    await frame();
    await frame();
    await orm.unlink(model, [RECORD_ID]);
    toggle.click();
    await expect(selector(5), "3");
    await expect(selector(1), "2");
"""


@common.tagged("post_install", "-at_install")
class TestMenuDomainEditor(common.HttpCase):
    def test_count_domain_editor(self):
        """The menu form's editor previews the target model in developer mode."""
        login = "ThemeEditor16"
        common.new_test_user(
            self.env,
            login=login,
            groups="base.group_system,base.group_no_one",
            context={"no_reset_password": True},
            dark_mode=False,
            dark_mode_device_dependent=False,
        )
        action = self.env.ref("base.grant_menu_access")
        menu_id = self.env.ref("base.menu_custom").id
        menu = self.env["ir.ui.menu"].create(
            {
                "name": "Domain editor",
                "action": f"ir.actions.act_window,{action.id}",
                "count_records": True,
                "count_domain": f"[('id', '=', {menu_id})]",
            }
        )
        self.browser_js(
            f"/web?debug=1#action={action.id}&model=ir.ui.menu"
            f"&view_type=form&id={menu.id}",
            """
            const button = document.querySelector(
                "[name=count_domain] .o_domain_show_selection_button"
            );
            if (parseInt(button.textContent, 10) !== 1 || !button.offsetWidth) {
                throw new Error("Missing or incorrect count domain preview");
            }
            console.log("test successful");
            """,
            "!!document.querySelector('[name=count_domain] "
            ".o_domain_show_selection_button')",
            timeout=25,
            login=login,
        )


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
