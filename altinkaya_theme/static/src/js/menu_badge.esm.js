/** @odoo-module **/
import {Component, reactive, useEffect, useState} from "@odoo/owl";
import {SearchModel} from "@web/search/search_model";
import {browser} from "@web/core/browser/browser";
import {registry} from "@web/core/registry";
import {session} from "@web/session";

const COUNT_LIMIT = 100;

/** Reproduce the initial list search without navigating or loading its rows. */
async function countAction(env, actionId) {
  const {action, orm} = env.services;
  const {
    context,
    domain,
    res_model: resModel,
    views,
  } = await action.loadAction(actionId);
  if (!views?.some(([, type]) => type === "list")) return 0;

  const searchView = views.find(([, type]) => type === "search");
  const search = new SearchModel(
    {...env, config: {actionId, viewType: "list"}},
    env.services
  );
  await search.load({
    resModel,
    context,
    domain,
    searchViewId: searchView?.[0],
    loadIrFilters: Boolean(searchView),
    display: {
      searchPanel: Object.keys(context).some((key) =>
        key.startsWith("searchpanel_default_")
      ),
    },
    activateFavorite: !context.search_disable_custom_filters,
  });
  return orm.silent.searchCount(resModel, search.domain, {
    context: search.context,
    limit: COUNT_LIMIT,
  });
}

export const menuBadgeService = {
  dependencies: ["action", "menu", "orm", "user", "view"],

  /** Share one counter per action across all currently mounted badges. */
  start(env, {menu}) {
    const enabled = new Set(session.altinkaya_theme?.count_menu_ids);
    const counts = reactive({});
    const active = new Map();

    /** Use the app's resolved action or sum the marked lists under a heading. */
    function actionIds(item) {
      if (item.actionID) {
        return enabled.has(item.id) && item.actionModel === "ir.actions.act_window"
          ? [item.actionID]
          : [];
      }
      return item.children.flatMap((id) => actionIds(menu.getMenu(id)));
    }

    /** Poll a list only while a badge needs it and the tab is visible. */
    function startCounter(id) {
      const entry = {users: 0, loading: false};
      active.set(id, entry);
      const refresh = async () => {
        if (document.hidden || entry.loading) return;
        entry.loading = true;
        try {
          const count = await countAction(env, id);
          if (active.get(id) === entry) counts[id] = count;
        } catch {
          // Hide unavailable counts without interrupting navigation.
          if (active.get(id) === entry) delete counts[id];
        } finally {
          entry.loading = false;
        }
      };
      refresh();
      const timer = browser.setInterval(refresh, 60000);
      document.addEventListener("visibilitychange", refresh);
      entry.stop = () => {
        browser.clearInterval(timer);
        document.removeEventListener("visibilitychange", refresh);
        active.delete(id);
        delete counts[id];
      };
      return entry;
    }

    /** Release the counter when its last badge disappears. */
    function watch(id) {
      const entry = active.get(id) || startCounter(id);
      entry.users++;
      return () => {
        if (--entry.users === 0) entry.stop();
      };
    }

    return {enabled, counts, actionIds, watch};
  },
};
registry.category("services").add("altinkaya_menu_badges", menuBadgeService);

export class MenuBadge extends Component {
  /** Subscribe only while the menu is displayed. */
  setup() {
    const badges = this.env.services.altinkaya_menu_badges;
    this.counts = useState(badges.counts);
    useEffect(
      (menu) => {
        const stop = badges.actionIds(menu).map(badges.watch);
        return () => stop.forEach((unsubscribe) => unsubscribe());
      },
      () => [this.props.menu]
    );
    useEffect(
      () => {
        this.env.bus.trigger("ALTINKAYA:BADGE-RESIZED");
      },
      () => [this.label]
    );
  }

  /** Hide incomplete totals until every contributing list has loaded. */
  get label() {
    const ids = this.env.services.altinkaya_menu_badges.actionIds(this.props.menu);
    let total = 0;
    for (const id of ids) {
      if (this.counts[id] === undefined) return "";
      total += this.counts[id];
    }
    return total >= COUNT_LIMIT ? "99+" : total || "";
  }
}
MenuBadge.template = "altinkaya_theme.MenuBadge";
MenuBadge.props = {menu: Object};
