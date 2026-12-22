/** @odoo-module **/

import {FormController} from "@web/views/form/form_controller";
import {_t} from "@web/core/l10n/translation";
import {patch} from "@web/core/utils/patch";

const {useEffect, useRef} = owl;
const panels =
    ":scope > .o_attachment_preview, :scope > .o_FormRenderer_chatterContainer.o-aside";

function mountSplitter(root, panel, preferences, key) {
    const splitter = document.createElement("div");
    splitter.className = "o_form_side_splitter";
    splitter.tabIndex = 0;
    splitter.setAttribute("role", "separator");
    splitter.setAttribute("aria-orientation", "vertical");
    splitter.setAttribute("aria-label", _t("Resize side panel"));
    const naturalWidth = panel.offsetWidth;
    const max = () => Math.floor(root.clientWidth * 0.62);
    const min = () => Math.min(300, max());
    const resize = (width) => {
        const value = Math.max(min(), Math.min(max(), Math.round(width)));
        panel.style.setProperty("--o-side-width", `${value}px`);
        splitter.setAttribute("aria-valuemin", min());
        splitter.setAttribute("aria-valuemax", max());
        splitter.setAttribute("aria-valuenow", value);
    };
    const preferredWidth = () => preferences[key] || naturalWidth;
    const update = () => resize(preferredWidth());
    const save = (width) => {
        preferences[key] = width;
        resize(width);
    };
    const direction = () => (getComputedStyle(root).direction === "rtl" ? -1 : 1);
    let drag;
    splitter.addEventListener("pointerdown", (event) => {
        if (event.button !== 0) return;
        drag = {id: event.pointerId, x: event.clientX, width: panel.offsetWidth};
        splitter.setPointerCapture(drag.id);
        root.classList.add("o_resizing_form_side");
    });
    splitter.addEventListener("pointermove", (event) => {
        if (event.pointerId === drag?.id) {
            save(drag.width + direction() * (drag.x - event.clientX));
        }
    });
    splitter.addEventListener("lostpointercapture", () => {
        drag = undefined;
        root.classList.remove("o_resizing_form_side");
    });
    splitter.addEventListener("keydown", (event) => {
        const widths = {
            ArrowLeft: panel.offsetWidth + direction() * 24,
            ArrowRight: panel.offsetWidth - direction() * 24,
            Home: min(),
            End: max(),
        };
        if (!Object.hasOwn(widths, event.key)) return;
        event.preventDefault();
        save(widths[event.key]);
    });
    splitter.addEventListener("dblclick", () => save(naturalWidth));
    panel.classList.add("o_resizable_form_side");
    // Keep the handle outside the scroll container so it is always reachable.
    root.insertBefore(splitter, panel);
    const observer = new ResizeObserver(update);
    observer.observe(root);
    update();
    return () => {
        observer.disconnect();
        splitter.remove();
        root.classList.remove("o_resizing_form_side");
        panel.classList.remove("o_resizable_form_side");
        panel.style.removeProperty("--o-side-width");
    };
}

patch(FormController.prototype, "altinkaya_theme.form_side_panel", {
    setup() {
        this._super(...arguments);
        const form = useRef("root");
        const widths = {};
        useEffect(
            (root, panel) => {
                if (panel) {
                    const key = panel.matches(".o_attachment_preview") ? "preview" : "chatter";
                    return mountSplitter(root, panel, widths, key);
                }
            },
            () => {
                const root = form.el;
                return [
                    root,
                    !this.env.inDialog && root?.classList.contains("o_xxl_form_view")
                        ? root.querySelector(panels)
                        : null,
                ];
            }
        );
    },
});
