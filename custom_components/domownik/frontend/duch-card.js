import { encjeDucha, minka, STYL } from "./duch-wspolne.js?v=1";

class DuchCard extends HTMLElement {
  setConfig(c) { this._c = c || {}; }
  getCardSize() { return 3; }
  static getStubConfig() { return {}; }
  set hass(h) {
    this._h = h;
    const e = encjeDucha(h), s = (k) => (e[k] ? h.states[e[k]] : undefined);
    const nastr = s("nastroj")?.state, ok = s("okazja")?.state, spok = s("spokoj")?.state === "on";
    const ost = s("ostatnie"), imie = (h.user?.name || "").split(" ")[0];
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `<style>${STYL}</style><ha-card><div class="k">
      <div class="twarz"><div class="m">${minka(nastr, ok, spok)}</div><div>
        <h2>${this._c.title || ("Hej" + (imie ? ", " + imie : ""))}</h2>
        <div class="sub">${spok ? "Nie zagaduję do wieczora." : (nastr || "")}${ok && ok !== "brak" ? " · 🎄 " + ok : ""}</div>
        ${ost?.state ? `<div class="sub">Ostatnio: „${ost.state.slice(0, 60)}” → ${(ost.attributes.odpowiedz || "").slice(0, 70)}</div>` : ""}
      </div></div>
      <div class="chips">
        <button class="chip ${spok ? "on" : ""}" data-a="spokoj">🤫 Cisza</button>
        <button class="chip ${s("zagaduje")?.state === "on" ? "on" : ""}" data-a="zagaduje">💬 Zagaduje</button>
        <button class="chip" data-p="/duch">📊 Panel Ducha</button>
        <button class="chip" data-p="/todo?entity_id=${e.rzeczy || ""}">🔑 Gdzie co leży</button>
      </div></div></ha-card>`;
    this.shadowRoot.querySelectorAll("[data-a]").forEach(b => b.onclick = () => e[b.dataset.a] &&
      h.callService("switch", "toggle", { entity_id: e[b.dataset.a] }));
    this.shadowRoot.querySelectorAll("[data-p]").forEach(b => b.onclick = () => {
      history.pushState(null, "", b.dataset.p); window.dispatchEvent(new CustomEvent("location-changed"));
    });
  }
}
customElements.define("duch-card", DuchCard);
window.customCards = window.customCards || [];
window.customCards.push({ type: "duch-card", name: "👻 Domowy Duch", description: "Buzia Ducha, nastrój i szybkie przyciski" });
