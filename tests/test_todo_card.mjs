import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";

class Element {
  constructor(tag = "") {
    this.tag = tag;
    this.children = [];
    this.dataset = {};
    this.handlers = {};
  }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  setAttribute(name, value) { this[name] = value; }
  addEventListener(name, callback) { this.handlers[name] = callback; }
  querySelectorAll(selector) {
    if (selector !== "details[open]") return [];
    const visit = (node) => [
      ...(node.tag === "details" && node.open ? [node] : []),
      ...node.children.flatMap(visit),
    ];
    return this.children.flatMap(visit);
  }
}

class Root extends Element {
  constructor() {
    super();
    this.content = new Element("div");
    this.card = new Element("ha-card");
  }
  set innerHTML(value) { this.html = value; }
  querySelector(selector) {
    return selector === ".content" ? this.content : this.card;
  }
}

globalThis.HTMLElement = class {
  attachShadow() { this.shadowRoot = new Root(); }
};
globalThis.document = { createElement: (tag) => new Element(tag) };
let Card;
globalThis.customElements = { define: (_name, value) => { Card = value; } };
globalThis.window = { confirm: () => true };
await import("../custom_components/churchtools/frontend/churchtools-todo-card.js");

const pending = {
  uid: "12", summary: "[?] Video — Gottesdienst", status: "needs_action",
  description: "Erste Zeile\nZweite Zeile\nDritte Zeile\nVierte Zeile <script>bad()</script>",
  due: "2026-12-20T09:00:00Z",
};
const tick = () => new Promise((resolve) => setImmediate(resolve));
let card, callback, requests, hass;

beforeEach(async () => {
  requests = [];
  callback = undefined;
  window.confirm = () => true;
  hass = {
    language: "de",
    states: { "todo.churchtools": { state: "2" } },
    connection: {
      subscribeMessage: async (cb, payload) => {
        callback = cb;
        assert.deepEqual(payload, { type: "todo/item/subscribe", entity_id: "todo.churchtools" });
        return () => {};
      },
    },
    callService: async (...args) => { requests.push(args); },
  };
  card = new Card();
  card.setConfig({ entity: "todo.churchtools" });
  card.hass = hass;
  card.connectedCallback();
  await tick();
});

test("displays the complete description as text inside expandable details", () => {
  hass.locale = { time_zone: "server" };
  hass.config = { time_zone: "Europe/Berlin" };
  callback({ items: [pending] });
  const [checkbox, details] = card._content.children[0].children;
  assert.equal(checkbox.disabled, false);
  assert.equal(details.tag, "details");
  assert.equal(details.children.find((el) => el.tag === "pre").textContent, pending.description);
  assert.match(details.children.find((el) => el.className === "due").textContent, /10:00/);
});

test("cancelled confirmation clears checkbox without submitting", () => {
  callback({ items: [pending] });
  window.confirm = () => false;
  const checkbox = card._content.children[0].children[0];
  checkbox.checked = true;
  checkbox.handlers.change();
  assert.equal(checkbox.checked, false);
  assert.equal(requests.length, 0);
});

test("accepts pending requests with status only, and disables repeated acceptance", async () => {
  callback({ items: [pending] });
  card._content.children[0].children[0].handlers.change();
  await tick();
  assert.deepEqual(requests[0], ["todo", "update_item", {
    entity_id: "todo.churchtools", item: "12", status: "completed",
  }]);
  assert.equal(card._content.children[0].children[0].disabled, true);
  callback({ items: [{ ...pending, uid: "13", summary: "[OK] Video — Gottesdienst" }] });
  assert.equal(card._content.children[0].children[0].disabled, true);
  assert.equal(card._sent.size, 0);
});

test("shows an acceptance error and allows retry", async () => {
  callback({ items: [pending] });
  hass.callService = async () => { throw new Error("Berechtigung fehlt"); };
  card._content.children[0].children[0].handlers.change();
  await tick();
  const [checkbox, details] = card._content.children[0].children;
  assert.equal(checkbox.disabled, false);
  assert.equal(details.open, true);
  assert.match(details.children.at(-1).textContent, /Berechtigung fehlt/);
});

test("reports invalid subscriptions and offers retry", async () => {
  callback({ error: "bad data" });
  assert.match(card._content.children[0].textContent, /Ungültige Antwort/);
  assert.equal(card._content.children[1].tag, "button");
  card._content.children[1].handlers.click();
  await tick();
  callback({ items: [pending] });
  assert.equal(card._content.children[0].children[1].children[0].textContent, pending.summary);
});

test("ignores a stale subscription after disconnect", () => {
  const stale = callback;
  card.disconnectedCallback();
  stale({ items: [pending] });
  assert.equal(card._items, null);
});
