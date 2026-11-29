/* SDR Radio Card – Dashboard-Karte für die Home-Assistant-Integration "SDR Radio" */
(() => {
  const VERSION = "0.1.0";
  const STREAM_PATH = "/api/sdr_radio/stream";
  const MODE_LABEL = { nfm: "NFM", wfm: "WFM", am: "AM", usb: "USB", lsb: "LSB" };
  const MODE_LONG = {
    nfm: "NFM – FM schmal (PMR, Amateurfunk, Betrieb)",
    wfm: "WFM – FM breit (UKW-Radio)",
    am: "AM (Flugfunk)",
    usb: "USB (Einseitenband)",
    lsb: "LSB (Einseitenband)",
  };
  const ICON = {
    play: "M8,5.14V19.14L19,12.14L8,5.14Z",
    stop: "M18,18H6V6H18V18Z",
    power:
      "M16.56,5.44L15.11,6.89C16.84,7.94 18,9.83 18,12A6,6 0 0,1 12,18A6,6 0 0,1 6,12C6,9.83 7.16,7.94 8.88,6.88L7.44,5.44C5.36,6.88 4,9.28 4,12A8,8 0 0,0 12,20A8,8 0 0,0 20,12C20,9.28 18.64,6.88 16.56,5.44M13,3H11V13H13",
    edit: "M20.71,7.04C21.1,6.65 21.1,6 20.71,5.63L18.37,3.29C18,2.9 17.35,2.9 16.96,3.29L15.12,5.12L18.87,8.87M3,17.25V21H6.75L17.81,9.93L14.06,6.18L3,17.25Z",
    del: "M19,4H15.5L14.5,3H9.5L8.5,4H5V6H19M6,19A2,2 0 0,0 8,21H16A2,2 0 0,0 18,19V7H6V19Z",
    plus: "M19,13H13V19H11V13H5V11H11V5H13V11H19V13Z",
  };
  // Minimale, stille WAV-Datei: schaltet das Audio-Element auf iOS/Safari frei (Klick-Geste)
  const SILENT_WAV =
    "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAESsAABErAAABAAgAZGF0YQAAAAA=";

  const svg = (path) =>
    `<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path fill="currentColor" d="${path}"/></svg>`;

  function fmtFreq(mhz) {
    if (mhz === null || mhz === undefined || Number.isNaN(Number(mhz))) return "–";
    let text = Number(mhz).toFixed(5).replace(/0+$/, "");
    const dec = text.split(".")[1] || "";
    if (dec.length < 3) text += "0".repeat(3 - dec.length);
    return text;
  }

  const STYLE = `
    :host { display: block; }
    ha-card { overflow: hidden; }
    .wrap { padding: 16px; display: flex; flex-direction: column; gap: 14px; }
    .top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
    .title { margin: 0; font-size: 1.15rem; font-weight: 500; color: var(--primary-text-color); }
    button { font: inherit; color: inherit; cursor: pointer; -webkit-tap-highlight-color: transparent; }
    button:focus-visible, input:focus-visible, select:focus-visible {
      outline: 2px solid var(--primary-color); outline-offset: 2px;
    }
    button:disabled { opacity: .45; cursor: default; }
    .icon-btn {
      width: 44px; height: 44px; border-radius: 50%; border: 1px solid var(--divider-color);
      background: transparent; display: inline-flex; align-items: center; justify-content: center;
      color: var(--secondary-text-color);
    }
    .icon-btn.small { width: 38px; height: 38px; border: 0; }
    .icon-btn.on { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
    .notice {
      padding: 10px 12px; border-radius: 8px; font-size: .9rem;
      background: var(--error-color, #db4437); color: #fff;
    }
    .notice.info { background: var(--secondary-background-color); color: var(--primary-text-color); }
    .display {
      position: relative; border-radius: 14px; padding: 16px 18px 14px;
      background: #1a2630; color: #e8eef2;
    }
    .readout { display: flex; align-items: baseline; gap: 8px; }
    .freq { font-size: clamp(2.2rem, 11vw, 3.1rem); font-weight: 300; letter-spacing: .02em; font-variant-numeric: tabular-nums; line-height: 1.1; }
    .unit { font-size: 1rem; opacity: .65; }
    .sub { display: flex; align-items: center; gap: 10px; margin-top: 6px; min-height: 24px; }
    .mode { font-size: .78rem; font-weight: 600; padding: 2px 8px; border-radius: 6px; background: rgba(255,255,255,.14); }
    .mode:empty { display: none; }
    .chan { font-size: 1rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .state { display: flex; align-items: center; gap: 8px; margin-top: 10px; font-size: .88rem; opacity: .85; }
    .led { width: 10px; height: 10px; border-radius: 50%; background: #5b6b76; flex: none; }
    .led.on { background: #6fdcae; box-shadow: 0 0 10px 2px rgba(111,220,174,.65); }
    .led.scan { background: #e9c46a; }
    .actions { display: flex; gap: 10px; }
    .btn {
      flex: 1; min-height: 46px; border-radius: 12px; border: 1px solid var(--divider-color);
      background: transparent; color: var(--primary-text-color); display: inline-flex;
      align-items: center; justify-content: center; gap: 8px; padding: 0 14px;
    }
    .btn.primary { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
    .btn.on { border-color: var(--primary-color); color: var(--primary-color); background: color-mix(in srgb, var(--primary-color) 12%, transparent); }
    .btn.flat { flex: none; min-height: 38px; font-size: .9rem; }
    .sliders { display: flex; flex-direction: column; gap: 6px; }
    .slider-row { display: grid; grid-template-columns: 92px 1fr 48px; align-items: center; gap: 10px; min-height: 40px; }
    .slider-row label { color: var(--secondary-text-color); font-size: .92rem; }
    .slider-row output { text-align: right; font-variant-numeric: tabular-nums; font-size: .92rem; color: var(--primary-text-color); }
    input[type=range] { width: 100%; accent-color: var(--primary-color); margin: 0; min-height: 32px; }
    .keep { display: flex; }
    .listhead { display: flex; align-items: center; justify-content: space-between; margin-top: 2px; }
    .listhead h3 { margin: 0; font-size: 1rem; font-weight: 500; color: var(--primary-text-color); }
    ul.list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; border-top: 1px solid var(--divider-color); }
    li.row { display: flex; align-items: center; border-bottom: 1px solid var(--divider-color); }
    li.row.current { background: color-mix(in srgb, var(--primary-color) 10%, transparent); }
    li.row.empty { padding: 14px 4px; color: var(--secondary-text-color); font-size: .92rem; }
    .row-main { flex: 1; min-width: 0; text-align: left; background: none; border: 0; padding: 10px 8px; min-height: 52px; }
    .row-name { display: block; font-size: 1rem; color: var(--primary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .row-meta { display: block; font-size: .82rem; color: var(--secondary-text-color); margin-top: 2px; }
    form { display: flex; flex-direction: column; gap: 12px; padding: 14px; border: 1px solid var(--divider-color); border-radius: 12px; }
    form[hidden], .notice[hidden], .keep[hidden] { display: none; }
    form h3 { margin: 0; font-size: 1rem; font-weight: 500; }
    .field { display: flex; flex-direction: column; gap: 4px; }
    .field span { font-size: .85rem; color: var(--secondary-text-color); }
    .two { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    input[type=text], input[type=number], select {
      font: inherit; min-height: 44px; padding: 0 10px; border-radius: 8px; box-sizing: border-box; width: 100%;
      border: 1px solid var(--divider-color); background: var(--card-background-color); color: var(--primary-text-color);
    }
    .check { display: flex; align-items: center; gap: 10px; min-height: 40px; }
    .check input { width: 20px; height: 20px; accent-color: var(--primary-color); }
    .form-actions { display: flex; gap: 8px; flex-wrap: wrap; }
    .form-actions .btn { min-width: 110px; }
    .hint { font-size: .8rem; color: var(--secondary-text-color); margin: 0; }
  `;

  class SdrRadioCard extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this._cfg = null;
      this._hass = null;
      this._built = false;
      this._listen = false;
      this._retries = 0;
      this._grace = 0;
      this._lock = {};
      this._chanKey = null;
      this._editId = null;
      this._noticeTimer = null;
      this._audio = new Audio();
      this._audio.preload = "none";
      this._audio.addEventListener("error", () => this._onStreamEnd());
      this._audio.addEventListener("ended", () => this._onStreamEnd());
      this._audio.addEventListener("playing", () => {
        this._retries = 0;
        this._update();
      });
    }

    setConfig(config) {
      this._cfg = { title: "SDR Radio", ...(config || {}) };
      if (!this._built) this._build();
      this._q(".title").textContent = this._cfg.title;
    }

    set hass(hass) {
      this._hass = hass;
      this._update();
    }

    getCardSize() {
      return 8;
    }

    static getStubConfig() {
      return {};
    }

    disconnectedCallback() {
      this._stopAudio();
    }

    // ---------------------------------------------------------------- Aufbau
    _q(sel) {
      return this.shadowRoot.querySelector(sel);
    }

    _build() {
      this._built = true;
      const modeOptions = Object.keys(MODE_LONG)
        .map((m) => `<option value="${m}">${MODE_LONG[m]}</option>`)
        .join("");
      this.shadowRoot.innerHTML = `
        <style>${STYLE}</style>
        <ha-card>
          <div class="wrap">
            <div class="top">
              <h2 class="title"></h2>
              <button class="icon-btn" id="power" title="Empfänger ein- oder ausschalten" aria-label="Empfänger ein- oder ausschalten">${svg(ICON.power)}</button>
            </div>
            <div class="notice" id="notice" hidden role="status"></div>
            <div class="display">
              <div class="readout"><span class="freq">–</span><span class="unit">MHz</span></div>
              <div class="sub"><span class="mode"></span><span class="chan"></span></div>
              <div class="state"><span class="led"></span><span class="state-text"></span></div>
            </div>
            <div class="actions">
              <button class="btn primary" id="play"></button>
              <button class="btn" id="scan" aria-pressed="false">Scanner</button>
            </div>
            <div class="sliders">
              <div class="slider-row"><label for="sq">Squelch</label><input type="range" id="sq" min="0" max="500" step="1"><output id="sq-val"></output></div>
              <div class="slider-row"><label for="gain">Verstärkung</label><input type="range" id="gain" min="0" max="50" step="0.5"><output id="gain-val"></output></div>
              <div class="slider-row"><label for="vol">Lautstärke</label><input type="range" id="vol" min="0" max="1" step="0.01"><output id="vol-val"></output></div>
            </div>
            <div class="keep" id="keep" hidden><button class="btn flat" id="keep-btn">Squelch und Verstärkung für diesen Kanal speichern</button></div>
            <div class="listhead"><h3>Kanäle</h3><button class="btn flat" id="add">${svg(ICON.plus)}<span>Kanal speichern</span></button></div>
            <ul class="list" id="list"></ul>
            <form id="form" hidden novalidate>
              <h3 id="form-title">Neuer Kanal</h3>
              <label class="field"><span>Name</span><input type="text" id="f-name" maxlength="60" autocomplete="off" placeholder="z. B. Tower Frankfurt"></label>
              <div class="two">
                <label class="field"><span>Frequenz in MHz</span><input type="text" id="f-freq" inputmode="decimal" autocomplete="off" placeholder="118.700"></label>
                <label class="field"><span>Modulation</span><select id="f-mode">${modeOptions}</select></label>
              </div>
              <div class="two">
                <label class="field"><span>Squelch (0 = aus)</span><input type="number" id="f-sq" min="0" max="1000" step="1"></label>
                <label class="field"><span>Verstärkung (0 = auto)</span><input type="number" id="f-gain" min="0" max="50" step="0.5"></label>
              </div>
              <label class="check"><input type="checkbox" id="f-scan" checked><span>Im Scanner berücksichtigen</span></label>
              <p class="hint">Der Scanner überspringt Kanäle ohne Squelch.</p>
              <div class="notice" id="form-notice" hidden role="alert"></div>
              <div class="form-actions">
                <button type="submit" class="btn primary" id="f-save">Speichern</button>
                <button type="button" class="btn" id="f-listen">Nur hören</button>
                <button type="button" class="btn" id="f-cancel">Abbrechen</button>
              </div>
            </form>
          </div>
        </ha-card>`;

      const vol = this._q("#vol");
      let saved = 0.8;
      try {
        const raw = parseFloat(localStorage.getItem("sdr_radio_volume"));
        if (!Number.isNaN(raw)) saved = Math.min(1, Math.max(0, raw));
      } catch (e) { /* Speicher nicht verfügbar */ }
      vol.value = saved;
      this._audio.volume = saved;
      this._q("#vol-val").textContent = Math.round(saved * 100) + " %";

      this._q("#power").addEventListener("click", () => this._onPower());
      this._q("#play").addEventListener("click", () => this._onPlay());
      this._q("#scan").addEventListener("click", () => this._onScan());
      this._q("#add").addEventListener("click", () => this._openForm(null));
      this._q("#keep-btn").addEventListener("click", () => this._onKeep());
      this._q("#form").addEventListener("submit", (ev) => { ev.preventDefault(); this._onSave(); });
      this._q("#f-cancel").addEventListener("click", () => this._closeForm());
      this._q("#f-listen").addEventListener("click", () => this._onFormListen());

      vol.addEventListener("input", () => {
        const value = parseFloat(vol.value);
        this._audio.volume = value;
        this._q("#vol-val").textContent = Math.round(value * 100) + " %";
        try { localStorage.setItem("sdr_radio_volume", String(value)); } catch (e) { /* egal */ }
      });
      this._bindSlider("sq", "squelch", (v) => (v > 0 ? String(Math.round(v)) : "aus"));
      this._bindSlider("gain", "gain", (v) => (v > 0 ? v.toFixed(1) : "auto"));
    }

    _bindSlider(id, key, label) {
      const input = this._q("#" + id);
      const out = this._q("#" + id + "-val");
      input.addEventListener("input", () => {
        this._lock[key] = Date.now() + 2500;
        out.textContent = label(parseFloat(input.value));
      });
      input.addEventListener("change", async () => {
        this._lock[key] = Date.now() + 2500;
        await this._svc("set_levels", { [key]: parseFloat(input.value) });
      });
      input._label = label;
    }

    // ---------------------------------------------------------------- Zustand
    _stateObj() {
      if (!this._hass) return undefined;
      const states = this._hass.states;
      if (this._cfg && this._cfg.entity) return states[this._cfg.entity];
      const id = Object.keys(states).find(
        (k) => k.startsWith("select.") && states[k].attributes && Array.isArray(states[k].attributes.channels)
      );
      return id ? states[id] : undefined;
    }

    _attrs() {
      const so = this._stateObj();
      return so && so.state !== "unavailable" ? so.attributes : null;
    }

    _update() {
      if (!this._built || !this._hass) return;
      const so = this._stateObj();
      const a = so && so.state !== "unavailable" ? so.attributes : null;
      const disabled = !a;
      ["#power", "#play", "#scan", "#add", "#sq", "#gain"].forEach((s) => { this._q(s).disabled = disabled; });

      if (!a) {
        this._showNotice(
          so ? "SDR Radio ist nicht erreichbar. Läuft das Add-on?" :
            "Keine SDR-Radio-Entität gefunden. Ist die Integration eingerichtet? Sonst in der Karte „entity“ angeben.",
          "error", true
        );
        this._setListening(false);
        return;
      }
      if (a.error) this._showNotice(a.error, "error", true);
      else if (this._noticeSticky) this._hideNotice();

      // Anzeige
      const chans = a.channels || [];
      const cur = chans.find((c) => c.id === a.channel_id);
      this._q(".freq").textContent = fmtFreq(a.frequency);
      this._q(".mode").textContent = a.frequency != null ? MODE_LABEL[a.mode] || "" : "";
      this._q(".chan").textContent = cur ? cur.name : a.frequency != null ? "Manuell eingestellt" : "Kein Kanal gewählt";
      const led = this._q(".led");
      led.className = "led" + (a.active ? " on" : a.scanning ? " scan" : "");
      let text;
      if (!a.power) text = "Empfänger aus";
      else if (a.frequency == null) text = "Empfänger an, bitte Kanal wählen";
      else if (a.active) text = a.scanning ? "Signal gefunden, Scanner hält" : "Signal";
      else if (a.scanning) text = "Scanner sucht …";
      else if (a.squelch > 0) text = "Squelch geschlossen";
      else text = "Squelch aus: Dauerrauschen, wenn kein Signal anliegt";
      this._q(".state-text").textContent = text;

      // Schalter
      const power = this._q("#power");
      power.classList.toggle("on", !!a.power);
      power.setAttribute("aria-pressed", String(!!a.power));
      const scan = this._q("#scan");
      scan.classList.toggle("on", !!a.scanning);
      scan.setAttribute("aria-pressed", String(!!a.scanning));

      // Player-Zustand angleichen (Empfänger extern ausgeschaltet?)
      if (this._listen && !a.power && Date.now() > this._grace) this._setListening(false);
      if (this._playLabel !== this._listen) {
        this._playLabel = this._listen;
        this._q("#play").innerHTML = this._listen
          ? `${svg(ICON.stop)}<span>Stopp</span>`
          : `${svg(ICON.play)}<span>Hören</span>`;
      }

      // Regler (nicht überschreiben, solange der Finger darauf ist)
      this._syncSlider("sq", "squelch", a.squelch);
      this._syncSlider("gain", "gain", a.gain);

      // "Für Kanal speichern" nur bei Abweichung
      const keep = this._q("#keep");
      keep.hidden = !(cur && (cur.squelch !== a.squelch || Math.abs((cur.gain || 0) - (a.gain || 0)) > 0.01));

      // Kanalliste
      const key = JSON.stringify([chans, a.channel_id]);
      if (key !== this._chanKey) {
        this._chanKey = key;
        this._renderList(chans, a.channel_id);
      }
    }

    _syncSlider(id, key, value) {
      if (Date.now() < (this._lock[key] || 0) || value == null) return;
      const input = this._q("#" + id);
      input.value = value;
      this._q("#" + id + "-val").textContent = input._label(parseFloat(value));
    }

    _renderList(chans, currentId) {
      const list = this._q("#list");
      list.replaceChildren();
      if (!chans.length) {
        const li = document.createElement("li");
        li.className = "row empty";
        li.textContent = "Noch keine Kanäle. Stelle eine Frequenz ein und tippe auf „Kanal speichern“.";
        list.append(li);
        return;
      }
      for (const c of chans) {
        const li = document.createElement("li");
        li.className = "row" + (c.id === currentId ? " current" : "");

        const main = document.createElement("button");
        main.className = "row-main";
        main.type = "button";
        const name = document.createElement("span");
        name.className = "row-name";
        name.textContent = c.name;
        const meta = document.createElement("span");
        meta.className = "row-meta";
        const parts = [`${fmtFreq(c.frequency)} MHz`, MODE_LABEL[c.mode] || c.mode];
        parts.push(c.squelch > 0 ? `Squelch ${c.squelch}` : "ohne Squelch");
        if (c.scan && c.squelch > 0) parts.push("im Scan");
        meta.textContent = parts.join(", ");
        main.append(name, meta);
        main.addEventListener("click", () => this._svc("tune", { channel: c.id }));

        const edit = document.createElement("button");
        edit.className = "icon-btn small";
        edit.type = "button";
        edit.title = "Bearbeiten";
        edit.setAttribute("aria-label", `${c.name} bearbeiten`);
        edit.innerHTML = svg(ICON.edit);
        edit.addEventListener("click", () => this._openForm(c));

        const del = document.createElement("button");
        del.className = "icon-btn small";
        del.type = "button";
        del.title = "Löschen";
        del.setAttribute("aria-label", `${c.name} löschen`);
        del.innerHTML = svg(ICON.del);
        del.addEventListener("click", () => {
          if (window.confirm(`Kanal „${c.name}“ löschen?`)) this._svc("delete_channel", { channel: c.id });
        });

        li.append(main, edit, del);
        list.append(li);
      }
    }

    // ---------------------------------------------------------------- Meldungen
    _showNotice(message, kind = "error", sticky = false) {
      const el = this._q("#notice");
      el.textContent = message;
      el.className = "notice" + (kind === "info" ? " info" : "");
      el.hidden = false;
      this._noticeSticky = sticky;
      clearTimeout(this._noticeTimer);
      if (!sticky) this._noticeTimer = setTimeout(() => this._hideNotice(), 6000);
    }

    _hideNotice() {
      this._q("#notice").hidden = true;
      this._noticeSticky = false;
    }

    async _svc(service, data) {
      try {
        await this._hass.callService("sdr_radio", service, data);
        return true;
      } catch (err) {
        this._showNotice((err && err.message) || String(err), "error");
        return false;
      }
    }

    // ---------------------------------------------------------------- Aktionen
    async _onPower() {
      const a = this._attrs();
      if (!a) return;
      if (a.power) this._setListening(false);
      await this._svc("power", { enabled: !a.power });
    }

    async _onScan() {
      const a = this._attrs();
      if (!a) return;
      await this._svc("scan", { enabled: !a.scanning });
    }

    async _onKeep() {
      const a = this._attrs();
      if (!a || !a.channel_id) return;
      await this._svc("save_channel", { channel_id: a.channel_id, squelch: a.squelch, gain: a.gain });
    }

    async _onPlay() {
      if (this._listen) {
        this._setListening(false);
        this._update();
        return;
      }
      const a = this._attrs();
      if (!a) return;
      this._listen = true;
      this._retries = 0;
      this._grace = Date.now() + 5000;
      // Audio-Element innerhalb der Klick-Geste freischalten (iOS), echte Quelle folgt danach
      this._audio.src = SILENT_WAV;
      this._audio.play().catch(() => {});
      this._update();
      try {
        if (!a.power) await this._hass.callService("sdr_radio", "power", { enabled: true });
        await this._startStream();
      } catch (err) {
        this._setListening(false);
        this._showNotice(
          err && err.name === "NotAllowedError"
            ? "Der Browser blockiert die Wiedergabe. Bitte noch einmal auf „Hören“ tippen."
            : (err && err.message) || String(err),
          "error"
        );
      }
      this._update();
    }

    async _startStream() {
      const res = await this._hass.callWS({ type: "auth/sign_path", path: STREAM_PATH, expires: 300 });
      if (!this._listen) return;
      this._audio.src = res.path;
      await this._audio.play();
    }

    _onStreamEnd() {
      if (!this._listen || !(this._audio.src || "").includes(STREAM_PATH)) return;
      const a = this._attrs();
      if (!a || !a.power) {
        this._setListening(false);
        this._update();
        return;
      }
      if (this._retries >= 3) {
        this._setListening(false);
        this._showNotice("Stream unterbrochen. Tippe auf „Hören“, um neu zu verbinden.", "error");
        this._update();
        return;
      }
      this._retries += 1;
      setTimeout(() => {
        if (this._listen) this._startStream().catch(() => this._onStreamEnd());
      }, 1500);
    }

    _setListening(on) {
      if (on) {
        this._listen = true;
        return;
      }
      if (!this._listen && !this._audio.getAttribute("src")) return;
      this._listen = false;
      this._audio.pause();
      this._audio.removeAttribute("src");
      this._audio.load();
    }

    _stopAudio() {
      this._setListening(false);
    }

    // ---------------------------------------------------------------- Formular
    _openForm(chan) {
      const a = this._attrs() || {};
      this._editId = chan ? chan.id : null;
      this._q("#form-title").textContent = chan ? "Kanal bearbeiten" : "Neuer Kanal";
      const fromCurrent = !chan && a.frequency != null;
      this._q("#f-name").value = chan ? chan.name : "";
      this._q("#f-freq").value = chan ? fmtFreq(chan.frequency) : fromCurrent ? fmtFreq(a.frequency) : "";
      this._q("#f-mode").value = chan ? chan.mode : fromCurrent ? a.mode : "nfm";
      this._q("#f-sq").value = chan ? chan.squelch : fromCurrent ? a.squelch : 0;
      this._q("#f-gain").value = chan ? chan.gain : fromCurrent ? a.gain : 0;
      this._q("#f-scan").checked = chan ? !!chan.scan : true;
      this._q("#form-notice").hidden = true;
      this._q("#form").hidden = false;
      this._q("#f-name").focus();
    }

    _closeForm() {
      this._q("#form").hidden = true;
      this._editId = null;
    }

    _formNotice(message) {
      const el = this._q("#form-notice");
      el.textContent = message;
      el.hidden = !message;
    }

    _readForm(requireName) {
      const name = this._q("#f-name").value.trim();
      const freq = this._q("#f-freq").value.trim().replace(",", ".");
      if (requireName && !name) {
        this._formNotice("Bitte einen Namen eingeben.");
        return null;
      }
      if (!/^\d+(\.\d+)?$/.test(freq)) {
        this._formNotice("Bitte eine Frequenz in MHz eingeben, z. B. 118.700.");
        return null;
      }
      this._formNotice("");
      return {
        name,
        frequency: freq,
        mode: this._q("#f-mode").value,
        squelch: Math.max(0, parseInt(this._q("#f-sq").value || "0", 10) || 0),
        gain: Math.max(0, parseFloat(this._q("#f-gain").value || "0") || 0),
        scan: this._q("#f-scan").checked,
      };
    }

    async _onSave() {
      const data = this._readForm(true);
      if (!data) return;
      if (this._editId) data.channel_id = this._editId;
      try {
        await this._hass.callService("sdr_radio", "save_channel", data);
        this._closeForm();
      } catch (err) {
        this._formNotice((err && err.message) || String(err));
      }
    }

    async _onFormListen() {
      const data = this._readForm(false);
      if (!data) return;
      try {
        await this._hass.callService("sdr_radio", "tune", {
          frequency: data.frequency, mode: data.mode, squelch: data.squelch, gain: data.gain,
        });
      } catch (err) {
        this._formNotice((err && err.message) || String(err));
      }
    }
  }

  if (!customElements.get("sdr-radio-card")) {
    customElements.define("sdr-radio-card", SdrRadioCard);
  }
  window.customCards = window.customCards || [];
  if (!window.customCards.some((c) => c.type === "sdr-radio-card")) {
    window.customCards.push({
      type: "sdr-radio-card",
      name: "SDR Radio",
      description: "Funkkanäle speichern, umschalten und hören, Squelch einstellen",
      preview: false,
    });
  }
  console.info(`%c SDR-RADIO-CARD %c ${VERSION} `, "background:#1a2630;color:#e8eef2", "");
})();
