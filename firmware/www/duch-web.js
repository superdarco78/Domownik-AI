// 👻 Domowy Duch – kafelkowy panel Nabu (strona w samym głośniku, działa bez Home Assistanta).
// Czyta stany z /events (SSE serwera ESPHome) i steruje przez REST (/switch/…/turn_on itd.).
// Zwykła lista ESPHome zostaje pod przyciskiem „Lista techniczna”.
(function () {
  const DEMO = window.DUCH_DEMO || null;
  const st = {};            // id -> stan z serwera
  const SEKCJE = [
    { t: "👂 Słowa budzenia", k: ["slowo"], kolor: "#7c5cff" },
    { t: "🔊 Głośnik", k: ["media", "mute", "wake sound", "dzwiek po", "czulosc", "sensitivity", "wykrywanie", "glosnik", "uspij", "sluchaj znowu"], kolor: "#009ac7" },
    { t: "⏰ Budzik", k: ["budzik", "drzemk"], kolor: "#ff9800" },
    { t: "🎲 Zabawy", k: ["kostk", "orzel", "wynik"], kolor: "#9c27b0" },
    { t: "🕯️ Lampka i pierścień", k: ["lampka", "led ring", "pierscien"], kolor: "#ffb300" },
    { t: "⏲️ Minutnik, stoper, praca z przerwami", k: ["minutnik", "stoper", "pomodoro"], kolor: "#e91e63" },
    { t: "🌫️ Szum do spania", k: ["szum"], kolor: "#607d8b" },
    { t: "🛠️ Stan i naprawa", k: ["sila", "wi-fi", "temperatura", "czas pracy", "polaczenie", "restart", "firmware", "oprogramowanie"], kolor: "#78909c" },
    { t: "🌙 Noc", k: ["noc"], kolor: "#3f51b5" },
    { t: "👆 Przycisk i pokrętło", k: ["przycisk", "pokretlo", "disable", "blokada", "button"], kolor: "#26a69a" },
  ];
  const css = `
  body.duch{margin:0;min-height:100vh;color:#eef2f8;font:15px/1.35 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
    background:radial-gradient(1200px 600px at 15% -10%,#3b2a7a 0,transparent 60%),radial-gradient(900px 500px at 100% 0,#00546e 0,transparent 55%),#0b0e16}
  body.duch > esp-app{display:none} body.duch.lista > esp-app{display:block;background:#fff;color:#222}
  .d-top{display:flex;align-items:center;gap:18px;padding:22px 22px 8px;max-width:1400px;margin:auto}
  .d-ring{width:78px;height:78px;border-radius:50%;flex:none;position:relative;
    background:conic-gradient(from 0deg,#7c5cff,#00c2ff,#7c5cff);animation:obrot 8s linear infinite;box-shadow:0 0 30px #7c5cff66}
  .d-ring::after{content:"👻";position:absolute;inset:8px;border-radius:50%;background:#0b0e16;display:grid;place-items:center;font-size:32px;animation:obrot 8s linear infinite reverse}
  .d-ring.slucha{animation-duration:1.2s;box-shadow:0 0 50px #00c2ffaa}
  @keyframes obrot{to{transform:rotate(360deg)}}
  @media (prefers-reduced-motion:reduce){.d-ring,.d-ring::after{animation:none}}
  .d-top h1{font-size:28px;margin:0;letter-spacing:-.5px}.d-top small{color:#a9b3c4}
  .d-top .d-btn{margin-left:auto}
  .d-stat{display:flex;gap:8px;flex-wrap:wrap;padding:6px 22px 14px;max-width:1400px;margin:auto}
  .d-chip{background:#ffffff12;border:1px solid #ffffff1f;border-radius:999px;padding:7px 13px;font-size:13px;color:#a9b3c4;backdrop-filter:blur(8px)}
  .d-chip b{color:#fff}
  .d-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:16px;padding:4px 22px 40px;max-width:1400px;margin:auto}
  .d-sek{background:linear-gradient(160deg,color-mix(in srgb,var(--k) 22%,#151a26),#121621 55%);border:1px solid #ffffff14;border-radius:22px;padding:16px;
    box-shadow:0 10px 30px #0006}
  .d-sek h2{font-size:16px;margin:0 0 12px;display:flex;align-items:center;gap:8px}
  .d-sek h2::after{content:"";flex:1;height:2px;border-radius:2px;background:linear-gradient(90deg,var(--k),transparent)}
  .d-kafle{display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:9px}
  .d-k{background:#ffffff0d;border:1px solid #ffffff12;border-radius:16px;padding:11px 12px;min-height:66px;display:flex;flex-direction:column;
    justify-content:space-between;gap:6px;transition:transform .08s,background .25s,box-shadow .25s;user-select:none}
  .d-k.klik{cursor:pointer}.d-k.klik:hover{background:#ffffff18}.d-k.klik:active{transform:scale(.96)}
  .d-k.on{background:color-mix(in srgb,var(--k) 38%,#151a26);border-color:var(--k);box-shadow:0 0 22px color-mix(in srgb,var(--k) 45%,transparent)}
  .d-k .n{font-size:13px;color:#c3cbd8}.d-k .v{font-size:17px;font-weight:650}
  .d-k .sw{width:42px;height:24px;border-radius:12px;background:#ffffff26;position:relative;transition:background .2s}
  .d-k .sw::after{content:"";position:absolute;top:3px;left:3px;width:18px;height:18px;border-radius:50%;background:#fff;transition:left .2s}
  .d-k.on .sw{background:var(--k)}.d-k.on .sw::after{left:21px}
  .d-k.szer{grid-column:1/-1}
  .d-k input[type=range]{width:100%;accent-color:var(--k);height:28px}
  .d-k select,.d-k input[type=time]{width:100%;background:#0b0e16;color:#eef2f8;border:1px solid #ffffff2a;border-radius:11px;padding:8px;font-size:15px;color-scheme:dark}
  .d-btn{background:#ffffff14;color:#eef2f8;border:1px solid #ffffff2a;border-radius:12px;padding:9px 14px;cursor:pointer;font-size:13px}
  .d-play{width:34px;height:34px;border-radius:50%;background:var(--k);display:grid;place-items:center;font-size:14px;color:#fff}
  `;
  // Prostsze nazwy (te same co w HA). Nazw w firmware nie zmieniamy, bo od nich zależą identyfikatory encji.
  const PROSTE = {
    "🍅 Pomodoro – start": "🍅 Praca z przerwami – start", "🍅 Pomodoro – stop": "🍅 Praca z przerwami – stop",
    "🍅 Pomodoro – praca (min)": "🍅 Praca z przerwami – ile pracy (min)", "🍅 Pomodoro – przerwa (min)": "🍅 Praca z przerwami – ile przerwy (min)",
    "🍅 Pomodoro – stan": "🍅 Praca z przerwami – co teraz", "⏱️ Stoper start ⁄ stop": "⏱️ Stoper – start lub stop",
    "⏱️ Stoper zeruj": "⏱️ Stoper – od zera", "🎲 Wynik zabawy": "🎲 Wynik losowania",
    "🕯️ Lampka nocna – wyłącz po (min, 0 = nie)": "🕯️ Lampka nocna – zgaś sama po (min, 0 = nie gaś)",
    "🌫️ Szum – ile minut (0 = bez końca)": "🌫️ Szum – wyłącz po (min, 0 = gra cały czas)",
    "🔁 Nocny restart o 4:00 (samonaprawa)": "🔁 Samonaprawa: restart o 4:00", "🌡️ Temperatura układu": "🌡️ Temperatura w środku głośnika",
    "⏳ Czas pracy od włączenia": "⏳ Działa bez przerwy od", "Pokrętło dla Ducha": "🎛️ Pokrętło steruje domem (przez Ducha)",
    "Wake word sensitivity": "🎚️ Czułość słowa budzenia", "Mute": "🔇 Wycisz mikrofon", "Button press": "👆 Naciśnięcie przycisku",
  };
  function nazwa(e) { const n = (e.name || (e.id || "").split("/").pop()).replace(/^Nabu\s*/, ""); return PROSTE[n] || n; }
  function slug(e) { return ((e.name || "") + " " + (e.id || "")).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ł/g, "l").replace(/[\u2011_]/g, "-"); }
  function domena(e) { return (e.domain || (e.id || "").split("/")[0] || "").toLowerCase(); }
  function sekcja(e) {
    const s = slug(e).replace(/-/g, " ").replace(/wi fi/g, "wi-fi");
    for (const S of SEKCJE) if (S.k.some(k => s.includes(k))) return S;
    return null;
  }
  function wyslij(e, akcja, param) {
    const q = param ? "?" + new URLSearchParams(param) : "";
    if (DEMO) { DEMO.akcja(e, akcja, param); return; }
    const sciezka = e.id.split("/").map(encodeURIComponent).join("/");
    fetch(`/${sciezka}/${akcja}${q}`, { method: "POST" });
  }
  function kafel(e, S) {
    const d = domena(e), el = document.createElement("div");
    el.className = "d-k"; el.style.setProperty("--k", S.kolor);
    const v = e.state ?? e.value;
    const nz = `<div class="n">${nazwa(e)}</div>`;
    if (d === "switch" || d === "light" || d === "binary_sensor") {
      const on = String(e.state).toUpperCase() === "ON" || e.value === true;
      el.innerHTML = nz + (d === "binary_sensor" ? `<div class="v">${on ? "tak" : "nie"}</div>` : `<div class="sw"></div>`);
      if (on) el.classList.add("on");
      if (d !== "binary_sensor") { el.classList.add("klik"); el.onclick = () => wyslij(e, "toggle"); }
    } else if (d === "button") {
      el.innerHTML = nz + `<div class="d-play">▶</div>`; el.classList.add("klik"); el.onclick = () => wyslij(e, "press");
    } else if (d === "number") {
      el.classList.add("szer");
      el.innerHTML = nz + `<div class="v">${Math.round(e.value)}${e.uom ? " " + e.uom : ""}</div>` +
        `<input type=range min="${e.min_value ?? 0}" max="${e.max_value ?? 100}" step="${e.step ?? 1}" value="${e.value}">`;
      el.querySelector("input").onchange = ev => wyslij(e, "set", { value: ev.target.value });
    } else if (d === "select") {
      el.classList.add("szer");
      el.innerHTML = nz + `<select>${(e.option || []).map(o => `<option ${o === e.state ? "selected" : ""}>${o}</option>`).join("")}</select>`;
      el.querySelector("select").onchange = ev => wyslij(e, "set", { option: ev.target.value });
    } else if (d === "time") {
      el.innerHTML = nz + `<input type=time value="${(e.state || "").slice(0, 5)}">`;
      el.querySelector("input").onchange = ev => wyslij(e, "set", { value: ev.target.value + ":00" });
    } else if (d === "media_player") {
      el.classList.add("szer");
      const g = Math.round((e.volume ?? 0) * 100);
      el.innerHTML = nz + `<div class="v">${({idle:"cisza",playing:"gra",paused:"pauza",announcing:"mówi"})[e.state] || e.state || ""} · głośność ${g}%</div><input type=range min=0 max=100 value="${g}">`;
      el.querySelector("input").onchange = ev => wyslij(e, "volume", { volume: ev.target.value / 100 });
    } else {
      el.innerHTML = nz + `<div class="v">${e.state ?? (v === undefined ? "–" : v)}</div>`;
    }
    return el;
  }
  let grid, chipy, duch;
  function rysuj() {
    if (!grid) return;
    grid.innerHTML = "";
    for (const S of SEKCJE) {
      const enc = Object.values(st).filter(e => sekcja(e) === S);
      if (!enc.length) continue;
      const box = document.createElement("section");
      box.className = "d-sek"; box.style.setProperty("--k", S.kolor);
      box.innerHTML = `<h2>${S.t}</h2><div class="d-kafle"></div>`;
      enc.sort((a, b) => domena(a).localeCompare(domena(b)) || nazwa(a).localeCompare(nazwa(b)));
      enc.forEach(e => box.lastChild.appendChild(kafel(e, S)));
      grid.appendChild(box);
    }
    const z = s => Object.values(st).find(e => slug(e).includes(s));
    const wifi = z("sila wi") || z("sila-wi") || z("wi-fi"), temp = z("temperatura"), nast = z("nastepny"), ha = z("polaczenie");
    chipy.innerHTML = [
      ha && `<span class=d-chip>🔌 HA: <b>${String(ha.state).toUpperCase() === "ON" ? "połączony" : "brak – działam sam"}</b></span>`,
      wifi && `<span class=d-chip>📶 <b>${wifi.state}</b></span>`,
      temp && `<span class=d-chip>🌡️ <b>${temp.state}</b></span>`,
      nast && `<span class=d-chip>⏰ <b>${nast.state}</b></span>`,
    ].filter(Boolean).join("");
  }
  function start() {
    const s = document.createElement("style"); s.textContent = css; document.head.appendChild(s);
    document.body.classList.add("duch");
    const top = document.createElement("div");
    top.innerHTML = `<div class="d-top"><div class="d-ring" id="dghost"></div><div><h1>Nabu – Domowy Duch</h1>
      <small>Strona w samym głośniku · działa też bez Home Assistanta · wersja 3.3.5</small></div>
      <button class="d-btn" id="dlista">Lista techniczna</button></div><div class="d-stat" id="dchip"></div><div class="d-grid" id="dgrid"></div>`;
    document.body.prepend(top);
    grid = top.querySelector("#dgrid"); chipy = top.querySelector("#dchip"); duch = top.querySelector("#dghost");
    top.querySelector("#dlista").onclick = () => document.body.classList.toggle("lista");
    if (DEMO) { DEMO.start(e => { st[e.id] = Object.assign(st[e.id] || {}, e); rysuj(); }); return; }
    const es = new EventSource("/events");
    let t = null;
    es.addEventListener("state", m => {
      try { const e = JSON.parse(m.data); st[e.id] = Object.assign(st[e.id] || {}, e);
        if (slug(e).includes("asystent") || slug(e).includes("voice")) duch.classList.toggle("slucha", /listen|słucha/i.test(e.state || ""));
        clearTimeout(t); t = setTimeout(rysuj, 120); } catch (x) {}
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
