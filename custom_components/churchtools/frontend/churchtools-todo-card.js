class ChurchToolsTodoCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `
      <style>
        .content { padding: 0 16px 16px; }
        .row { display: flex; align-items: flex-start; gap: 12px; padding: 10px 0; }
        .row + .row { border-top: 1px solid var(--divider-color); }
        details { flex: 1; min-width: 0; }
        summary { cursor: pointer; overflow-wrap: anywhere; }
        pre { white-space: pre-wrap; overflow-wrap: anywhere; font: inherit;
              color: var(--secondary-text-color); margin: 8px 0; }
        .due, .message { color: var(--secondary-text-color); font-size: 0.9em; }
        .error { color: var(--error-color); }
        input { margin-top: 3px; accent-color: var(--primary-color); }
      </style>
      <ha-card><div class="content"></div></ha-card>`;
    this._content = this.shadowRoot.querySelector(".content");
    this._card = this.shadowRoot.querySelector("ha-card");
    this._items = null;
    this._loadError = null;
    this._generation = 0;
    this._busy = new Set();
    this._sent = new Set();
    this._errors = new Map();
  }

  setConfig(config) {
    if (!config || typeof config.entity !== "string" || !config.entity.startsWith("todo.")) {
      throw new Error("Specify a ChurchTools todo entity.");
    }
    if (this._config?.entity !== config.entity) {
      this._stop();
      this._items = null;
      this._busy = new Set();
      this._sent = new Set();
      this._errors = new Map();
    }
    this._config = config;
    this._card.header = config.title || "ChurchTools Dienste und Anfragen";
    this._subscribe();
    this._render();
  }

  set hass(hass) {
    const oldConnection = this._hass?.connection;
    const wasAvailable = this._available();
    this._hass = hass;
    const available = this._available();
    if (oldConnection && oldConnection !== hass.connection) {
      this._stop();
      this._items = null;
      this._loadError = null;
    }
    if (wasAvailable !== available) {
      if (!available) {
        this._stop();
        this._items = null;
        this._loadError = null;
      }
      this._render();
    }
    this._subscribe();
  }

  connectedCallback() {
    this._connected = true;
    this._subscribe();
    this._render();
  }

  disconnectedCallback() {
    this._connected = false;
    this._stop();
  }

  getCardSize() {
    return 3;
  }

  _available() {
    const state = this._hass?.states?.[this._config?.entity]?.state;
    return state !== undefined && state !== "unavailable" && state !== "unknown";
  }

  _stop() {
    this._generation += 1;
    this._subscribing = false;
    if (this._unsubscribe) {
      this._unsubscribe();
      this._unsubscribe = null;
    }
  }

  async _subscribe() {
    if (!this._connected || !this._config || !this._hass || !this._available()
        || this._unsubscribe || this._subscribing || this._loadError) return;
    const generation = this._generation;
    this._subscribing = true;
    try {
      const unsubscribe = await this._hass.connection.subscribeMessage((event) => {
        if (generation !== this._generation) return;
        if (!event || !Array.isArray(event.items)) {
          this._stop();
          this._loadError = "Ungültige Antwort von Home Assistant.";
          this._items = null;
        } else {
          this._loadError = null;
          this._items = event.items;
          const ids = new Set(event.items.map((item) => item.uid));
          for (const id of this._sent) if (!ids.has(id)) this._sent.delete(id);
        }
        this._render();
      }, { type: "todo/item/subscribe", entity_id: this._config.entity });
      if (generation !== this._generation || !this._connected) {
        unsubscribe();
        return;
      }
      this._unsubscribe = unsubscribe;
    } catch (error) {
      if (generation === this._generation) {
        this._loadError = `Aufgaben konnten nicht geladen werden: ${error?.message || error}`;
        this._render();
      }
    } finally {
      if (generation === this._generation) this._subscribing = false;
    }
  }

  async _accept(item) {
    if (this._busy.has(item.uid) || this._sent.has(item.uid) || !this._available()) return;
    if (!window.confirm(`Dienst in ChurchTools verbindlich zusagen?\n\n${item.summary}`)) return;
    const entity = this._config.entity;
    const busy = this._busy;
    this._busy.add(item.uid);
    this._errors.delete(item.uid);
    this._render();
    try {
      await this._hass.callService("todo", "update_item", {
        entity_id: entity,
        item: item.uid,
        status: "completed",
      });
      if (this._busy === busy && this._items?.some((row) => row.uid === item.uid)) {
        this._sent.add(item.uid);
      }
    } catch (error) {
      if (this._busy === busy) {
        this._errors.set(item.uid, `Zusage nicht bestätigt: ${error?.message || error}. Bitte Status in ChurchTools prüfen.`);
      }
    } finally {
      if (this._busy === busy) {
        this._busy.delete(item.uid);
        this._render();
      }
    }
  }

  _message(text, error = false) {
    const element = document.createElement("div");
    element.className = error ? "message error" : "message";
    element.textContent = text;
    this._content.append(element);
  }

  _render() {
    const expanded = new Set(
      Array.from(this._content.querySelectorAll("details[open]"), (element) => element.dataset.uid)
    );
    this._content.replaceChildren();
    if (!this._config || !this._hass) return;
    if (!this._available()) {
      this._message("Aufgabenliste nicht verfügbar.", true);
      return;
    }
    if (this._loadError) {
      this._message(this._loadError, true);
      const retry = document.createElement("button");
      retry.textContent = "Erneut versuchen";
      retry.addEventListener("click", () => {
        this._loadError = null;
        this._render();
        this._subscribe();
      });
      this._content.append(retry);
      return;
    }
    if (!this._items) {
      this._message("Aufgaben werden geladen …");
      return;
    }
    if (!this._items.length) {
      this._message("Keine zukünftigen Dienste oder Anfragen.");
      return;
    }
    for (const item of this._items) {
      const row = document.createElement("div");
      row.className = "row";
      const pending = item.summary?.startsWith("[?]") && item.status === "needs_action";
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.setAttribute("aria-label", pending ? "Dienst in ChurchTools zusagen" : "Bereits zugesagt");
      checkbox.disabled = !pending || this._busy.has(item.uid) || this._sent.has(item.uid);
      checkbox.addEventListener("change", () => {
        checkbox.checked = false;
        this._accept(item);
      });
      row.append(checkbox);

      const details = document.createElement("details");
      details.dataset.uid = item.uid;
      details.open = expanded.has(item.uid) || this._errors.has(item.uid) || this._sent.has(item.uid);
      const summary = document.createElement("summary");
      summary.textContent = item.summary || "Dienst";
      details.append(summary);
      if (item.due) {
        const due = document.createElement("div");
        due.className = "due";
        const date = new Date(item.due);
        let timeZone = this._hass.locale?.time_zone;
        if (timeZone === "server") timeZone = this._hass.config?.time_zone;
        if (timeZone === "local") timeZone = undefined;
        due.textContent = Number.isNaN(date.getTime())
          ? item.due : date.toLocaleString(this._hass.language, { timeZone });
        details.append(due);
      }
      if (item.description) {
        const description = document.createElement("pre");
        description.textContent = item.description;
        details.append(description);
      }
      if (this._sent.has(item.uid) || this._errors.has(item.uid)) {
        const message = document.createElement("div");
        message.className = this._errors.has(item.uid) ? "message error" : "message";
        message.textContent = this._errors.get(item.uid) || "Zusage gesendet; Aktualisierung ausstehend.";
        details.append(message);
      }
      row.append(details);
      this._content.append(row);
    }
  }
}

customElements.define("churchtools-todo-card", ChurchToolsTodoCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "churchtools-todo-card",
  name: "ChurchTools Aufgaben",
  description: "Dienste und Anfragen mit vollständigem Ablauf",
});
