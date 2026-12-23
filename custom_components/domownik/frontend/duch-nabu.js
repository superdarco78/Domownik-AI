// Kreator „Pokrętło Nabu” w panelu Duch: tryby, urządzenia (jedno lub wiele), co mówi Nabu.
const TRYBY = [
  { k: "swiatlo", n: "💡 Światło", kol: "#ffbe46", dom: "light", sw: "tryb w kółku: światło", jak: "Obrót = jasność ±10% · Przytrzymaj = zapal / zgaś" },
  { k: "grzanie", n: "🔥 Ogrzewanie", kol: "#ff4628", dom: "climate", sw: "tryb w kółku: ogrzewanie", jak: "Obrót = temperatura ±0,5° · Przytrzymaj = grzanie wł. / wył." },
  { k: "tv", n: "📺 Głośność TV", kol: "#9650ff", dom: "media_player", sw: "tryb w kółku: głośność tv", jak: "Obrót = głośność · Przytrzymaj = wycisz / przywróć" },
  { k: "rolety", n: "🪟 Rolety", kol: "#32d764", dom: "cover", sw: "tryb w kółku: rolety", jak: "Obrót = otwarcie ±10% · Przytrzymaj = otwórz / zamknij / stop" },
  { k: "sceny", n: "🎬 Sceny", kol: "#ffffff", dom: "scene,script", sw: "tryb w kółku: sceny", jak: "Obrót = przewija listę (Nabu czyta nazwę) · Przytrzymaj = uruchom" },
];
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export class DuchNabu {
  constructor(host, odswiez) { this.host = host; this.odswiez = odswiez; this.u = null; }
  async wczytaj(h, zapis) {
    try {
      const r = await h.callWS({ type: "call_service", domain: "domownik", service: "nabu_ustawienia",
        service_data: zapis || {}, return_response: true });
      this.u = r.response;
    } catch (e) { this.u = { blad: String(e.message || e) }; }
    this.odswiez();
  }
  _sw(h, tekst) {
    return Object.keys(h.states).find((e) => e.startsWith("switch.") &&
      (h.states[e].attributes.friendly_name || "").toLowerCase().includes(tekst));
  }
  _pokoj(h, eid) {
    const e = h.entities?.[eid]; const a = e?.area_id || h.devices?.[e?.device_id]?.area_id;
    return a ? (h.areas?.[a]?.name || a) : "Bez pokoju";
  }
  html(h) {
    if (!this.u) return `<div class="sub">Wczytuję…</div>`;
    if (this.u.blad) return `<div class="sub">⚠️ ${esc(this.u.blad)}</div>`;
    const krok = (t, i) => {
      const lista = this.u["pokretlo_" + t.k] || [];
      const sw = this._sw(h, t.sw), on = sw && h.states[sw].state === "on";
      const domeny = t.dom.split(",");
      const wolne = Object.keys(h.states).filter((e) => domeny.includes(e.split(".")[0]) && !lista.includes(e)
        && !["unavailable", "unknown"].includes(h.states[e].state) && !h.entities?.[e]?.entity_category);
      const grupy = {};
      wolne.forEach((e) => (grupy[this._pokoj(h, e)] ||= []).push(e));
      const opcje = Object.keys(grupy).sort().map((g) => `<optgroup label="${esc(g)}">${grupy[g]
        .sort((a, b) => (h.states[a].attributes.friendly_name || a).localeCompare(h.states[b].attributes.friendly_name || b))
        .map((e) => `<option value="${esc(e)}">${esc(h.states[e].attributes.friendly_name || e)}</option>`).join("")}</optgroup>`).join("");
      const poPokojach = {};
      lista.forEach((e) => (poPokojach[this._pokoj(h, e)] ||= []).push(e));
      return `<div class="k krok" style="border-left:6px solid ${t.kol}">
        <div class="gl"><b>Krok ${i + 1}. ${t.n}</b>
          <button class="chip ${on ? "on" : ""}" data-sw="${esc(sw || "")}">${on ? "✓ w kółku trybów" : "poza kółkiem"}</button></div>
        <div class="sub">${t.jak}${t.k !== "sceny" ? " · 2× = następny pokój" : ""}</div>
        <div class="sek">Urządzenia ${lista.length ? "" : "(puste = Duch dobiera sam z pokoju)"}</div>
        ${Object.keys(poPokojach).sort().map((p) => `<div class="pk"><span>${esc(p)}:</span>${poPokojach[p].map((e) =>
          `<span class="ur">${esc(h.states[e]?.attributes.friendly_name || e)}<button class="x" data-usun="${t.k}|${esc(e)}" title="Usuń">✕</button></span>`).join("")}</div>`).join("")}
        <select data-dodaj="${t.k}"><option value="">➕ Dodaj urządzenie…</option>${opcje}</select>
        ${t.k !== "sceny" ? `<div class="sek">Co mówi Nabu po obrocie <small>({pokoj}, {wartosc}; puste = tylko pierścień)</small></div>
        <input data-mowa="${t.k}" value="${esc(this.u["mowa_" + t.k] ?? "")}" placeholder="np. {pokoj} {wartosc}">` : ""}
      </div>`;
    };
    return `<div class="k"><div class="sek" style="margin-top:0">🎛️ Pokrętło Nabu – jak działa</div>
      <div class="sub">🔵 Obrót = głośność Nabu · 👆 Klik = następny tryb (kolor + nazwa) · 👆👆 2× = następny pokój · ✋ Przytrzymaj = wł./wył.<br>
      Po 30 s bez ruchu wraca do głośności. Zmiany zapisują się od razu.</div></div>
      ${TRYBY.map(krok).join("")}`;
  }
  podepnij(root, h) {
    root.querySelectorAll("[data-sw]").forEach((b) => b.onclick = () => b.dataset.sw && h.callService("switch", "toggle", { entity_id: b.dataset.sw }));
    root.querySelectorAll("[data-usun]").forEach((b) => b.onclick = () => {
      const [k, e] = b.dataset.usun.split("|"); const l = (this.u["pokretlo_" + k] || []).filter((x) => x !== e);
      this.wczytaj(h, { klucz: "pokretlo_" + k, wartosc: l });
    });
    root.querySelectorAll("[data-dodaj]").forEach((s) => s.onchange = () => {
      if (!s.value) return; const k = s.dataset.dodaj;
      this.wczytaj(h, { klucz: "pokretlo_" + k, wartosc: [...(this.u["pokretlo_" + k] || []), s.value] });
    });
    root.querySelectorAll("[data-mowa]").forEach((i) => i.onchange = () =>
      this.wczytaj(h, { klucz: "mowa_" + i.dataset.mowa, wartosc: i.value }));
  }
}
export const STYL_NABU = `.krok{margin-bottom:12px}.gl{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
.pk{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:4px 0}.pk>span:first-child{color:var(--secondary-text-color);font-size:13px;min-width:90px}
.ur{background:var(--secondary-background-color,#f5f5f5);border-radius:14px;padding:3px 4px 3px 10px;font-size:14px}
select,input{box-sizing:border-box;width:100%;margin-top:8px;padding:10px;font-size:16px;border-radius:8px;border:1px solid var(--divider-color,#ccc);background:var(--card-background-color,#fff);color:var(--primary-text-color)}
.tabs{display:flex;gap:8px;margin-bottom:12px}`;
