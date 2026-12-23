import { encjeDucha, minka, STYL } from "./duch-wspolne.js?v=1";
import { DuchNabu, STYL_NABU } from "./duch-nabu.js?v=2";

class DuchPanel extends HTMLElement {
  set hass(h) { this._h = h; this._rys(); }
  set narrow(n) {}
  connectedCallback() {
    this._tab = location.hash === "#nabu" ? "nabu" : "duch";
    this._nabu = new DuchNabu(this, () => this._rys());
    if (this._tab === "nabu") setTimeout(() => this._nabu.wczytaj(this._h), 300);
    this._dz = null; this._wczytaj(); this._t = setInterval(() => this._wczytaj(), 30000); }
  disconnectedCallback() { clearInterval(this._t); }
  async _wczytaj() {
    if (!this._h) return setTimeout(() => this._wczytaj(), 500);
    try {
      const r = await this._h.callWS({ type: "call_service", domain: "domownik", service: "dziennik_polecen",
        service_data: { ile: 30 }, return_response: true });
      this._dz = r.response; this._rys();
    } catch (e) { this._dz = { blad: String(e.message || e) }; this._rys(); }
  }
  _s(eid) { return eid ? this._h.states[eid] : undefined; }
  _usl(d, s, data) { return this._h.callService(d, s, data); }
  _rys() {
    const h = this._h; if (!h) return;
    const e = encjeDucha(h), s = (k) => this._s(e[k]);
    const nastr = s("nastroj")?.state, ok = s("okazja")?.state, spok = s("spokoj")?.state === "on";
    const pam = s("pamiec"), rz = s("rzeczy");
    const dz = this._dz || {}, ost = (dz.ostatnie || []).slice().reverse();
    const ic = { ok: "✅", za_wolno: "🐢", niezrozumiane: "🤔", echo: "🔁", blad: "⚠️", czeka_na_reszte: "⏳" };
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const zakl = `<div class="tabs"><button class="chip ${this._tab === "duch" ? "on" : ""}" data-tab="duch">👻 Duch</button>
      <button class="chip ${this._tab === "nabu" ? "on" : ""}" data-tab="nabu">🎛️ Pokrętło Nabu</button></div>`;
    const podpTab = () => this.shadowRoot.querySelectorAll("[data-tab]").forEach((b) => b.onclick = () => {
      this._tab = b.dataset.tab; this._ostatni = null; history.replaceState(null, "", "#" + this._tab);
      if (this._tab === "nabu" && !this._nabu.u) this._nabu.wczytaj(h); this._rys();
    });
    if (this._tab === "nabu") {
      const fokus = this.shadowRoot?.activeElement;
      if (fokus && fokus.tagName === "INPUT") return;  // nie przerysowuj w trakcie pisania
      const tresc = `<style>${STYL}${STYL_NABU} .p{max-width:900px;margin:0 auto;padding:16px}</style>
        <div class="p">${zakl}${this._nabu.html(h)}</div>`;
      if (tresc === this._ostatni) return;  // bez zmian = nie zamykaj otwartej listy
      this._ostatni = tresc; this.shadowRoot.innerHTML = tresc;
      podpTab(); this._nabu.podepnij(this.shadowRoot, h); return;
    }
    this.shadowRoot.innerHTML = `<style>${STYL}${STYL_NABU} .p{max-width:900px;margin:0 auto;padding:16px} .k{margin-bottom:14px}</style>
    <div class="p">${zakl}
      <div class="k"><div class="twarz"><div class="m">${minka(nastr, ok, spok)}</div><div>
        <h2>${spok ? "Cicho, nie zagaduję" : (nastr || "Spokojny")}</h2>
        <div class="sub">${ok && ok !== "brak" ? "🎄 " + ok + " · " : ""}${dz.wszystkich ?? "…"} rozmów w dzienniku</div></div></div>
        <div class="st"><div class="s"><b>${s("czas")?.state ?? "–"} s</b>czas odp. dziś</div>
          <div class="s"><b>${s("udane")?.state ?? "–"} %</b>udane dziś</div>
          <div class="s"><b>${pam?.attributes ? (h.states[e.pamiec]?.state ?? "–") : "–"}</b>wspomnień</div></div>
        <div class="chips">
          <button class="chip ${spok ? "on" : ""}" data-a="spokoj">🤫 Daj mi spokój</button>
          <button class="chip ${s("zagaduje")?.state === "on" ? "on" : ""}" data-a="zagaduje">💬 Sam zagaduje</button>
          <button class="chip ${s("internet")?.state === "on" ? "on" : ""}" data-a="internet">🌍 Internet</button>
          <button class="chip" data-a="przeglad">🌙 Przegląd teraz</button>
          <button class="chip" data-a="odswiez">🔄 Odśwież</button>
        </div></div>
      <div class="k"><div class="sek">🗨️ Ostatnie rozmowy</div>
        ${dz.blad ? `<div class="sub">${dz.blad}</div>` : ""}
        ${ost.map(w => `<div class="w"><div>${ic[w.ocena] || "•"}</div><div class="t">„${(w.powiedzial || "").slice(0, 80)}”
          <small>${(w.odpowiedz || "").slice(0, 120)} · ${w.czas_s ?? "?"} s · ${w.droga || ""}</small></div></div>`).join("") || `<div class="sub">Jeszcze nic.</div>`}
      </div>
      <div class="k"><div class="sek">🔑 Gdzie co leży</div><div class="sub">Pełna lista (dopisz, popraw, usuń): Listy zadań → „🔑 Gdzie co leży”.</div></div>
      <div class="k"><div class="sek">🧠 Co Duch pamięta</div><div class="sub">Lista „🧠 Co Duch pamięta” w Listach zadań – odhaczenie = zapomnij (da się przywrócić głosem).</div></div>
    </div>`;
    podpTab();
    this.shadowRoot.querySelectorAll("[data-a]").forEach(b => b.onclick = () => {
      const a = b.dataset.a;
      if (a === "odswiez") return this._wczytaj();
      if (a === "przeglad" && e.przeglad) return this._usl("button", "press", { entity_id: e.przeglad });
      if (e[a]) this._usl("switch", "toggle", { entity_id: e[a] });
    });
  }
}
customElements.define("duch-panel", DuchPanel);
