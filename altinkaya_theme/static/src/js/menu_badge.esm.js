/** @odoo-module **/
import {Component, reactive, useEffect, useState} from "@odoo/owl";
import {Domain} from "@web/core/domain";
import {SearchModel} from "@web/search/search_model";
import {browser} from "@web/core/browser/browser";
import {patch} from "@web/core/utils/patch";
import {registry} from "@web/core/registry";
import {rpcService} from "@web/core/network/rpc_service";
import {session} from "@web/session";

const badgeSettings = registry.category("altinkaya_menu_badges");
const COUNT_LIMIT = 100;
const CACHE_MS = 180000;
const MUTATIONS = new Set([
  "create",
  "name_create",
  "write",
  "unlink",
  "copy",
  "action_archive",
  "action_unarchive",
  "toggle_active",
]);

patch(rpcService, "altinkaya_theme.menu_badges", {
  /** Refresh matching badges only after a successful mutation or object button.
   *
   * @override
   */
  start(env) {
    const rpc = this._super(...arguments);
    if (!Object.keys(session.altinkaya_theme?.count_domains || {}).length) return rpc;
    return (route, params, settings) => {
      const request = rpc(route, params, settings);
      const mutation =
        route === "/web/dataset/call_button" ||
        (MUTATIONS.has(params?.method) && route.startsWith("/web/dataset/call_kw"));
      if (!params?.model || !mutation) return request;
      const result = request.then((value) => {
        env.services.altinkaya_menu_badges?.invalidate(params.model);
        return value;
      });
      result.abort = request.abort?.bind(request);
      return result;
    };
  },
});

/** A custom domain replaces the entire initial list search, even on other views. */
async function countMenu(env, item, domain, entry) {
  const {action, orm, user} = env.services;
  const target = await action.loadAction(item.actionID);
  const resModel = target.res_model || target.model_name;
  entry.model = resModel;
  if (!resModel) return 0;
  if (domain) {
    const filter = new Domain(domain).toList(user.context);
    if (filter.length) {
      return orm.silent.searchCount(resModel, filter, {limit: COUNT_LIMIT});
    }
  }
  const countMethod = badgeSettings.get(item.xmlid, {}).countMethod;
  if (countMethod) {
    return orm.silent.call(resModel, countMethod, [], {limit: COUNT_LIMIT});
  }
  const {context, views} = target;
  if (!views?.some(([, type]) => type === "list")) return 0;

  const searchView = views.find(([, type]) => type === "search");
  const search = new SearchModel(
    {...env, config: {actionId: item.actionID, viewType: "list"}},
    env.services
  );
  await search.load({
    resModel,
    context,
    domain: target.domain,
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

  /** Keep counts in this web client only, including when a menu closes. */
  start(env, {menu}) {
    const domains = session.altinkaya_theme?.count_domains || {};
    const enabled = new Set(Object.keys(domains).map(Number));
    const counts = reactive({});
    const cache = new Map();
    const watched = new Map();

    /** An app with overlapping lists can choose one child for its total. */
    function leaves(item) {
      if (!enabled.has(item.id)) return [];
      const childXmlid = badgeSettings.get(item.xmlid, {}).child;
      if (childXmlid) {
        const child = item.children
          .map((id) => menu.getMenu(id))
          .find((menuItem) => menuItem.xmlid === childXmlid);
        return child ? leaves(child) : [];
      }
      if (item.children.length) {
        return item.children.flatMap((id) => leaves(menu.getMenu(id)));
      }
      return item.actionModel === "ir.actions.act_window" || domains[item.id]
        ? [item]
        : [];
    }

    /** Keep per-menu counts separate when multiple menus use the same action. */
    function key(item) {
      return domains[item.id] || badgeSettings.get(item.xmlid, {}).countMethod
        ? `menu:${item.id}`
        : item.actionID;
    }

    /** Evict stale counts and only reload visible, subscribed actions. */
    async function refresh(id, force = false) {
      const current = cache.get(id);
      if (!force && current && current.expiresAt > Date.now()) return;
      if (current) {
        browser.clearTimeout(current.timer);
        cache.delete(id);
        delete counts[id];
      }
      if (!watched.has(id) || document.hidden) return;
      const item = watched.get(id).item;
      const entry = {expiresAt: Infinity};
      cache.set(id, entry);
      try {
        const count = await countMenu(env, item, domains[item.id], entry);
        if (cache.get(id) !== entry) return;
        counts[id] = count;
        entry.expiresAt = Date.now() + CACHE_MS;
      } catch {
        if (cache.get(id) !== entry) return;
        delete counts[id];
        entry.expiresAt = 0;
      }
      entry.timer = browser.setTimeout(() => refresh(id, true), CACHE_MS);
    }

    /** Drop all variants of the affected model, including inactive entries. */
    function invalidate(model) {
      for (const [id, entry] of [...cache]) {
        if (!model || entry.model === model) refresh(id, true);
      }
    }

    /** Retain a completed count until its original expiration time. */
    function watch(item) {
      const id = key(item);
      if (!watched.has(id)) watched.set(id, {item, users: 0});
      const watcher = watched.get(id);
      watcher.users++;
      refresh(id);
      return () => {
        if (--watcher.users === 0) watched.delete(id);
      };
    }

    if (enabled.size) {
      env.bus.addEventListener("CLEAR-CACHES", () => invalidate());
      document.addEventListener("visibilitychange", () => {
        if (!document.hidden) watched.forEach((_, id) => refresh(id));
      });
    }
    return {enabled, counts, leaves, key, watch, invalidate};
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
        const stop = badges.leaves(menu).map(badges.watch);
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
    const badges = this.env.services.altinkaya_menu_badges;
    let total = 0;
    for (const item of badges.leaves(this.props.menu)) {
      const count = this.counts[badges.key(item)];
      if (count === undefined) return "";
      total += count;
    }
    return total >= COUNT_LIMIT ? "99+" : total || "";
  }
}
MenuBadge.template = "altinkaya_theme.MenuBadge";
MenuBadge.props = {menu: Object};
