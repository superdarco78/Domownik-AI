// Wspólne dla panelu i karty Ducha (bez zewnętrznych bibliotek).
export function encjeDucha(hass) {
  const out = {};
  for (const [eid, e] of Object.entries(hass.entities || {})) {
    if (e.platform !== "domownik") continue;
    const n = (hass.states[eid]?.attributes?.friendly_name || "").toLowerCase();
    const k = [["nastrój ducha","nastroj"],["czas odpowiedzi","czas"],["udane polecenia","udane"],["ostatnie polecenie","ostatnie"],
      ["najbliższa okazja","okazja"],["daj mi spokój","spokoj"],["sam zagaduje","zagaduje"],["internet w rozmowie","internet"],
      ["gdzie co leży","rzeczy"],["co duch pamięta","pamiec"],["przypomnienia przy","przyp"],["przegląd teraz","przeglad"],
      ["gadatliwość","gadatliwosc"],["charakter","charakter"]].find(([t]) => n.includes(t));
    if (k && !out[k[1]]) out[k[1]] = eid;
  }
  return out;
}
export function minka(nastroj, okazja, spokoj) {
  const t = (nastroj || "").toLowerCase();
  if (spokoj) return "🤫";
  if (/alarm|niepok|strach/.test(t)) return "😟";
  if (okazja && /dziś/.test(okazja) && okazja !== "brak") return "🎄";
  if (/zmęcz|senn|śpi/.test(t)) return "😴";
  if (/rado|wesoł|pogod|dobr|rozprom|zadow/.test(t)) return "😊";
  if (/smut|przyg/.test(t)) return "😔";
  return "👻";
}
export const STYL = `
  :host{display:block}
  .k{background:var(--ha-card-background,var(--card-background-color,#fff));border-radius:var(--ha-card-border-radius,12px);
     box-shadow:var(--ha-card-box-shadow,none);border:1px solid var(--divider-color,#e0e0e0);padding:16px;color:var(--primary-text-color)}
  .twarz{display:flex;gap:14px;align-items:center}.m{font-size:54px;line-height:1}
  h2{margin:0 0 4px;font-size:20px;font-weight:500}.sub{color:var(--secondary-text-color);font-size:14px}
  .chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
  .chip{border:1px solid var(--divider-color,#e0e0e0);border-radius:18px;padding:6px 12px;font-size:14px;cursor:pointer;background:none;color:inherit}
  .chip.on{background:var(--primary-color,#009AC7);color:#fff;border-color:var(--primary-color,#009AC7)}
  .st{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:12px}
  .s{background:var(--secondary-background-color,#f5f5f5);border-radius:10px;padding:10px;text-align:center}.s b{display:block;font-size:20px}
  .sek{margin:18px 0 6px;color:var(--primary-color,#009AC7);font-weight:500;font-size:14px}
  .w{display:flex;gap:10px;padding:9px 0;border-top:1px solid var(--divider-color,#e0e0e0);align-items:center}
  .w .t{flex:1;min-width:0}.w small{display:block;color:var(--secondary-text-color)}
  .x{border:0;background:none;color:var(--secondary-text-color);cursor:pointer;font-size:16px}
`;
