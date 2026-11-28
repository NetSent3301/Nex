import type { ProviderInfo, SettingsData } from "../types";
import type { Locale } from "../i18n/locales";
import { t, setLocale, applyTranslationsToDOM, getAllLocales } from "../i18n/index";
import { API_BASE, apiFetch, apiGet, apiPost } from "./api";
import { $, setSelect, setInput, setCheck } from "./ui";
import { getMaxSessions } from "./history";
import { resetSessions } from "./sessions";

let currentProviders: ProviderInfo[] = [];

const VISUAL_KEYS = [
  "theme", "accent_color", "font_family", "interface_radius",
  "sidebar_width", "sidebar_visible", "font_size", "compact_mode",
] as const;

const VISUAL_DEFAULTS: Record<string, unknown> = {
  theme: "dark",
  accent_color: "#6366f1",
  font_family: "'Inter', system-ui, -apple-system, sans-serif",
  interface_radius: 12,
  sidebar_width: 270,
  sidebar_visible: true,
  font_size: 14,
  compact_mode: false,
};

let systemThemeQuery: MediaQueryList | null = null;

export function applyTheme(theme: string): void {
  const resolved = theme === "system"
    ? (window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark")
    : theme;
  document.documentElement.dataset.theme = resolved;
  if (theme === "system" && !systemThemeQuery && window.matchMedia) {
    systemThemeQuery = window.matchMedia("(prefers-color-scheme: light)");
    systemThemeQuery.addEventListener("change", () => applyTheme("system"));
  }
}

export function applyVisualSettings(values?: Record<string, unknown>): void {
  const cached: Record<string, unknown> = { ...VISUAL_DEFAULTS };
  for (const key of VISUAL_KEYS) {
    const raw = localStorage.getItem(`nex_setting_${key}`);
    if (raw === null) continue;
    try {
      cached[key] = JSON.parse(raw);
    } catch {
      console.warn(`Valor inválido para la preferencia ${key}`);
    }
  }
  const cfg = { ...cached, ...(values || {}) };

  applyTheme(String(cfg.theme ?? "dark"));
  if (typeof cfg.accent_color === "string" && /^#[0-9a-fA-F]{6}$/.test(cfg.accent_color)) {
    applyAccentColor(cfg.accent_color);
  }
  if (typeof cfg.font_family === "string") {
    document.documentElement.style.setProperty("--font-family", cfg.font_family);
    document.body.style.fontFamily = cfg.font_family;
  }
  if (typeof cfg.interface_radius === "number" && Number.isFinite(cfg.interface_radius)) {
    document.documentElement.style.setProperty("--interface-radius", `${cfg.interface_radius}px`);
  }
  if (typeof cfg.sidebar_width === "number" && Number.isFinite(cfg.sidebar_width)) {
    document.documentElement.style.setProperty("--sidebar-width", `${cfg.sidebar_width}px`);
  }
  const sidebar = document.getElementById("sidebar");
  const handle = document.getElementById("sidebar-drag-handle");
  const visible = cfg.sidebar_visible !== false;
  if (sidebar) sidebar.style.display = visible ? "" : "none";
  if (handle) handle.style.display = visible ? "" : "none";
  if (typeof cfg.font_size === "number" && Number.isFinite(cfg.font_size)) {
    document.documentElement.style.setProperty("--base-font-size", `${cfg.font_size}px`);
  }
  document.documentElement.classList.toggle("compact-mode", cfg.compact_mode === true);
}

function showError(error: unknown): void {
  const detail = error instanceof Error ? error.message : String(error);
  const message = detail || t("common.operationFailed", "The operation could not be completed");
  window.alert(`${t("common.error", "Error")}: ${message}`);
}

function assertResponse(res: Response): void {
  if (!res.ok) throw new Error(`HTTP ${res.status}: ${res.statusText}`);
}

function fillOptions(
  select: HTMLSelectElement | null,
  options: Array<{ value: string; label: string }>,
  selected?: string,
): void {
  if (!select) return;
  const nodes = options.map((option) => {
    const node = document.createElement("option");
    node.value = option.value;
    node.textContent = option.label;
    if (selected !== undefined && option.value === selected) node.selected = true;
    return node;
  });
  select.replaceChildren(...nodes);
}

export function initSettings(): void {
  const settingsTrigger = $<HTMLButtonElement>("settings-trigger");
  const settingsOverlay = $<HTMLElement>("settings-overlay");
  const settingsCloseBtn = $<HTMLButtonElement>("settings-close-btn");
  const radiusSlider = $<HTMLInputElement>("setting-radius");
  const radiusValue = $<HTMLElement>("radius-value");

  settingsTrigger.addEventListener("click", () => {
    settingsOverlay.classList.add("open");
    loadAllSettings();
  });
  settingsCloseBtn.addEventListener("click", () => {
    settingsOverlay.classList.remove("open");
  });
  settingsOverlay.addEventListener("click", (e) => {
    if (e.target === settingsOverlay) settingsOverlay.classList.remove("open");
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && settingsOverlay.classList.contains("open")) {
      settingsOverlay.classList.remove("open");
    }
  });

  document.querySelectorAll(".settings-nav-item").forEach((item) => {
    item.addEventListener("click", () => {
      document.querySelectorAll(".settings-nav-item").forEach((n) => n.classList.remove("active"));
      document.querySelectorAll(".settings-panel").forEach((p) => p.classList.remove("active"));
      item.classList.add("active");
      const panel = document.getElementById("panel-" + (item as HTMLElement).dataset.section);
      if (panel) panel.classList.add("active");
    });
  });

  radiusSlider.addEventListener("input", () => {
    const v = parseInt(radiusSlider.value);
    document.documentElement.style.setProperty("--interface-radius", v + "px");
    radiusValue.textContent = v + "px";
    localStorage.setItem("nex_interface_radius", String(v));
    saveSetting("interface_radius", v);
  });

  const fontSizeSlider = document.getElementById("setting-font-size") as HTMLInputElement;
  const fontSizeVal = document.getElementById("font-size-value") as HTMLElement;
  fontSizeSlider?.addEventListener("input", () => {
    const v = parseInt(fontSizeSlider.value);
    fontSizeVal.textContent = v + "px";
    document.documentElement.style.setProperty("--base-font-size", v + "px");
    saveSetting("font_size", v);
  });

  document.getElementById("setting-theme")?.addEventListener("change", (e) => {
    saveSetting("theme", (e.target as HTMLSelectElement).value);
  });
  document.getElementById("setting-language")?.addEventListener("change", (e) => {
    const lang = (e.target as HTMLSelectElement).value as Locale;
    setLocale(lang);
    applyTranslationsToDOM();
    saveSetting("language", lang);
  });
  document.getElementById("setting-animations")?.addEventListener("change", (e) => {
    const on = (e.target as HTMLInputElement).checked;
    saveSetting("animations_enabled", on);
    document.documentElement.style.setProperty("--animations", on ? "1" : "0");
  });
  document.getElementById("setting-compact-mode")?.addEventListener("change", (e) => {
    saveSetting("compact_mode", (e.target as HTMLInputElement).checked);
  });
  document.getElementById("setting-orb-animation")?.addEventListener("change", (e) => {
    const on = (e.target as HTMLInputElement).checked;
    saveSetting("orb_animation", on);
    window.__nexOrb?.setEnabled(on);
    window.__miniOrb?.setEnabled(on);
  });
  document.getElementById("setting-accent-color")?.addEventListener("input", (e) => {
    applyAccentColor((e.target as HTMLInputElement).value);
    saveSetting("accent_color", (e.target as HTMLInputElement).value);
  });
  document.getElementById("setting-font-family")?.addEventListener("change", (e) => {
    const font = (e.target as HTMLSelectElement).value;
    document.documentElement.style.setProperty("--font-family", font);
    document.body.style.fontFamily = font;
    saveSetting("font_family", font);
  });
  document.getElementById("setting-sidebar-visible")?.addEventListener("change", (e) => {
    const visible = (e.target as HTMLInputElement).checked;
    const sidebar = document.getElementById("sidebar");
    const handle = document.getElementById("sidebar-drag-handle");
    if (sidebar) sidebar.style.display = visible ? "" : "none";
    if (handle) handle.style.display = visible ? "" : "none";
    saveSetting("sidebar_visible", visible);
  });
  document.getElementById("setting-auto-title")?.addEventListener("change", (e) => {
    saveSetting("auto_title", (e.target as HTMLInputElement).checked);
  });
  document.getElementById("setting-confirm-delete")?.addEventListener("change", (e) => {
    saveSetting("confirm_delete", (e.target as HTMLInputElement).checked);
  });

  // ── Security (explainer + scan scope) ──
  document.getElementById("setting-explain-mode")?.addEventListener("change", (e) => {
    saveSetting("explain_mode", (e.target as HTMLInputElement).checked);
  });
  document.getElementById("setting-scan-allowlist")?.addEventListener("change", (e) => {
    saveSetting("scan_allowlist", (e.target as HTMLInputElement).value.trim());
  });
  document.getElementById("quick-reset-btn")?.addEventListener("click", async () => {
    if (!confirm(t("settings.generalTab.resetAppearanceConfirm", "Reset appearance to defaults?"))) return;
    applyAccentColor("#6366f1");
    const colorInput = document.getElementById("setting-accent-color") as HTMLInputElement;
    if (colorInput) colorInput.value = "#6366f1";
    saveSetting("accent_color", "#6366f1");
    document.documentElement.style.setProperty("--font-family", "'Inter', system-ui, -apple-system, sans-serif");
    document.body.style.fontFamily = "'Inter', system-ui, -apple-system, sans-serif";
    setSelect("setting-font-family", "'Inter', system-ui, -apple-system, sans-serif");
    saveSetting("font_family", "'Inter', system-ui, -apple-system, sans-serif");
    document.documentElement.style.setProperty("--sidebar-width", "270px");
    const sidebar = document.getElementById("sidebar");
    if (sidebar) sidebar.style.display = "";
    const handle = document.getElementById("sidebar-drag-handle");
    if (handle) handle.style.display = "";
    const visCheck = document.getElementById("setting-sidebar-visible") as HTMLInputElement;
    if (visCheck) { visCheck.checked = true; }
    saveSetting("sidebar_visible", true);
    saveSetting("sidebar_width", 270);
    document.documentElement.style.setProperty("--interface-radius", "12px");
    radiusSlider.value = "12";
    radiusValue.textContent = "12px";
    localStorage.setItem("nex_interface_radius", "12");
    saveSetting("interface_radius", 12);
  });

  initSidebarDrag();

  document.getElementById("setting-context-size")?.addEventListener("input", (e) => {
    saveSetting("context_size", parseInt((e.target as HTMLInputElement).value));
  });
  document.getElementById("setting-max-sessions")?.addEventListener("change", (e) => {
    saveSetting("max_sessions", parseInt((e.target as HTMLInputElement).value));
  });

  const tempSlider = document.getElementById("setting-temperature") as HTMLInputElement;
  const tempVal = document.getElementById("temperature-value") as HTMLElement;
  tempSlider?.addEventListener("input", () => {
    const v = parseFloat(tempSlider.value);
    tempVal.textContent = v.toFixed(2);
    saveSetting("temperature", v);
  });
  const topPSlider = document.getElementById("setting-top-p") as HTMLInputElement;
  const topPVal = document.getElementById("top-p-value") as HTMLElement;
  topPSlider?.addEventListener("input", () => {
    const v = parseFloat(topPSlider.value);
    topPVal.textContent = v.toFixed(2);
    saveSetting("top_p", v);
  });
  document.getElementById("setting-max-tokens")?.addEventListener("change", (e) => {
    saveSetting("max_tokens", parseInt((e.target as HTMLInputElement).value));
  });
  document.getElementById("setting-send-mode")?.addEventListener("change", (e) => {
    saveSetting("send_mode", (e.target as HTMLSelectElement).value);
  });
  document.getElementById("setting-auto-scroll")?.addEventListener("change", (e) => {
    saveSetting("auto_scroll", (e.target as HTMLInputElement).checked);
  });
  document.getElementById("setting-timestamps")?.addEventListener("change", (e) => {
    saveSetting("show_timestamps", (e.target as HTMLInputElement).checked);
  });
  document.getElementById("setting-syntax-highlighting")?.addEventListener("change", (e) => {
    saveSetting("syntax_highlighting", (e.target as HTMLInputElement).checked);
  });

  const provSelect = document.getElementById("setting-provider") as HTMLSelectElement;
  provSelect?.addEventListener("change", () => {
    saveSetting("provider", provSelect.value);
    loadModelsForProvider(provSelect.value);
  });
  const modelSelect = document.getElementById("setting-model") as HTMLSelectElement;
  modelSelect?.addEventListener("change", () => {
    saveSetting("model", modelSelect.value);
  });
  document.getElementById("refresh-models-btn")?.addEventListener("click", () => {
    const prov = (document.getElementById("setting-provider") as HTMLSelectElement).value;
    loadModelsForProvider(prov);
  });

  document.getElementById("setting-url-openai")?.addEventListener("change", (e) => {
    saveSetting("custom_api_urls", { openai: (e.target as HTMLInputElement).value });
  });
  document.getElementById("setting-url-ollama")?.addEventListener("change", (e) => {
    saveSetting("custom_api_urls", { ollama: (e.target as HTMLInputElement).value });
  });
  document.getElementById("setting-timeout")?.addEventListener("change", (e) => {
    saveSetting("timeout", parseInt((e.target as HTMLInputElement).value));
  });
  document.getElementById("save-keys-btn")?.addEventListener("click", saveApiKeys);
  document.getElementById("setting-system-prompt")?.addEventListener("change", (e) => {
    saveSetting("system_prompt", (e.target as HTMLTextAreaElement).value);
  });
  document.getElementById("setting-max-tool-calls")?.addEventListener("change", (e) => {
    saveSetting("max_tool_calls", parseInt((e.target as HTMLInputElement).value));
  });
  document.getElementById("setting-auto-save")?.addEventListener("change", (e) => {
    saveSetting("auto_save_interval", parseInt((e.target as HTMLInputElement).value));
  });

  document.getElementById("export-settings-btn")?.addEventListener("click", async () => {
    try {
      const res = await apiFetch(`${API_BASE}/api/v1/settings/export`);
      assertResponse(res);
      const data = await res.json();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = "nex-settings.json"; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      showError(error);
    }
  });
  document.getElementById("import-settings-btn")?.addEventListener("click", () => {
    document.getElementById("import-file-input")?.click();
  });
  document.getElementById("import-file-input")?.addEventListener("change", async (e) => {
    const input = e.target as HTMLInputElement;
    if (!input.files?.length) return;
    try {
      const text = await input.files[0].text();
      const data = JSON.parse(text);
      const res = await apiFetch(`${API_BASE}/api/v1/settings/import`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      assertResponse(res);
      await loadAllSettings();
      window.alert(t("common.success", "Success"));
    } catch (error) {
      showError(error);
    }
    input.value = "";
  });
  document.getElementById("clear-history-btn")?.addEventListener("click", async () => {
    if (!confirm(t("settings.dataTab.clearHistoryConfirm", "Clear all chat history? This action cannot be undone."))) return;
    try {
      const res = await apiFetch(`${API_BASE}/api/v1/clear-history`, { method: "POST" });
      assertResponse(res);
      localStorage.removeItem("nex_sessions");
      resetSessions();
    } catch (error) {
      showError(error);
    }
  });
  document.getElementById("reset-settings-btn")?.addEventListener("click", async () => {
    if (!confirm(t("settings.dataTab.resetSettingsConfirm", "Reset all settings to defaults?"))) return;
    try {
      const res = await apiFetch(`${API_BASE}/api/v1/settings/reset`, { method: "POST" });
      assertResponse(res);
      localStorage.removeItem("nex_interface_radius");
      document.documentElement.style.setProperty("--interface-radius", "12px");
      radiusSlider.value = "12";
      radiusValue.textContent = "12px";
      const fontSizeSlider2 = document.getElementById("setting-font-size") as HTMLInputElement | null;
      if (fontSizeSlider2) {
        fontSizeSlider2.value = "14";
        const fontSizeValue = document.getElementById("font-size-value");
        if (fontSizeValue) fontSizeValue.textContent = "14px";
      }
      await loadAllSettings();
    } catch (error) {
      showError(error);
    }
  });
}

async function loadAllSettings(): Promise<void> {
  try {
    const data = await apiGet<SettingsData>("/api/v1/settings");
    if (data) applySettingsToUI(data);
  } catch (error) {
    showError(error);
  }
}

function applySettingsToUI(data: SettingsData): void {
  applyVisualSettings(data as Record<string, unknown>);
  setSelect("setting-theme", data.theme);
  if (data.language && getAllLocales().includes(data.language)) {
    setLocale(data.language);
    applyTranslationsToDOM();
  }
  setSelect("setting-language", data.language);

  if (typeof data.font_size === "number" && Number.isFinite(data.font_size)) {
    const fs = document.getElementById("setting-font-size") as HTMLInputElement | null;
    const fsv = document.getElementById("font-size-value");
    if (fs) fs.value = String(data.font_size);
    if (fsv) fsv.textContent = `${data.font_size}px`;
    document.documentElement.style.setProperty("--base-font-size", `${data.font_size}px`);
  }

  const radiusSlider = $<HTMLInputElement>("setting-radius");
  const radiusValue = $<HTMLElement>("radius-value");
  if (typeof data.interface_radius === "number" && Number.isFinite(data.interface_radius)) {
    radiusSlider.value = String(data.interface_radius);
    radiusValue.textContent = `${data.interface_radius}px`;
    document.documentElement.style.setProperty("--interface-radius", `${data.interface_radius}px`);
    localStorage.setItem("nex_interface_radius", String(data.interface_radius));
  }

  setCheck("setting-animations", data.animations_enabled !== false);
  setCheck("setting-compact-mode", data.compact_mode);

  if (typeof data.temperature === "number" && Number.isFinite(data.temperature)) {
    const ts = document.getElementById("setting-temperature") as HTMLInputElement | null;
    const tv = document.getElementById("temperature-value");
    if (ts) ts.value = String(data.temperature);
    if (tv) tv.textContent = data.temperature.toFixed(2);
  }
  if (typeof data.top_p === "number" && Number.isFinite(data.top_p)) {
    const tp = document.getElementById("setting-top-p") as HTMLInputElement | null;
    const tpv = document.getElementById("top-p-value");
    if (tp) tp.value = String(data.top_p);
    if (tpv) tpv.textContent = data.top_p.toFixed(2);
  }
  setInput("setting-max-tokens", data.max_tokens);
  setSelect("setting-send-mode", data.send_mode);
  setCheck("setting-auto-scroll", data.auto_scroll);
  setCheck("setting-timestamps", data.show_timestamps);
  setCheck("setting-syntax-highlighting", data.syntax_highlighting);

  currentProviders = data.providers ?? [];
  const provSelect = document.getElementById("setting-provider") as HTMLSelectElement | null;
  if (provSelect) {
    fillOptions(
      provSelect,
      currentProviders.map((p) => ({
        value: p.name,
        label: p.models?.length
          ? `${p.name} (${t("settings.providerTab.modelsCount", "{count} models").replace("{count}", String(p.models.length))})`
          : p.name,
      })),
      data.provider,
    );
    const activeProv = currentProviders.find((p) => p.name === data.provider);
    const models = activeProv?.models ?? [];
    fillOptions(
      document.getElementById("setting-model") as HTMLSelectElement | null,
      models.length > 0
        ? models.map((m) => ({ value: m, label: m }))
        : data.model
          ? [{ value: data.model, label: data.model }]
          : [{ value: "", label: t("settings.providerTab.selectModel", "Select model") }],
      data.model,
    );
  }

  void loadOllamaModels();

  const urls = data.custom_api_urls ?? {};
  setInput("setting-url-openai", urls.openai ?? "");
  setInput("setting-url-ollama", urls.ollama ?? "");
  setInput("setting-timeout", data.timeout ?? 60);

  setInput("setting-max-sessions", data.max_sessions ?? getMaxSessions());
  setCheck("setting-orb-animation", data.orb_animation);
  const orbOn = data.orb_animation !== false;
  window.__nexOrb?.setEnabled(orbOn);
  window.__miniOrb?.setEnabled(orbOn);

  if (data.accent_color) {
    applyAccentColor(data.accent_color);
    const colorInput = document.getElementById("setting-accent-color") as HTMLInputElement | null;
    if (colorInput) colorInput.value = data.accent_color;
  }
  if (data.font_family) {
    document.documentElement.style.setProperty("--font-family", data.font_family);
    document.body.style.fontFamily = data.font_family;
    setSelect("setting-font-family", data.font_family);
  }
  setCheck("setting-sidebar-visible", data.sidebar_visible !== false);
  const sidebarVis = document.getElementById("sidebar");
  const handleVis = document.getElementById("sidebar-drag-handle");
  if (sidebarVis) sidebarVis.style.display = data.sidebar_visible !== false ? "" : "none";
  if (handleVis) handleVis.style.display = data.sidebar_visible !== false ? "" : "none";
  setCheck("setting-auto-title", data.auto_title !== false);
  setCheck("setting-confirm-delete", data.confirm_delete !== false);
  if (typeof data.sidebar_width === "number" && Number.isFinite(data.sidebar_width)) {
    document.documentElement.style.setProperty("--sidebar-width", `${data.sidebar_width}px`);
  }

  const ctxSlider = document.getElementById("setting-context-size") as HTMLInputElement | null;
  const ctxVal = document.getElementById("context-size-value");
  if (ctxSlider && typeof data.context_size === "number" && Number.isFinite(data.context_size)) {
    ctxSlider.value = String(data.context_size);
    if (ctxVal) ctxVal.textContent = `${data.context_size}k`;
  }

  const sp = document.getElementById("setting-system-prompt") as HTMLTextAreaElement | null;
  if (sp && data.system_prompt) sp.value = data.system_prompt;
  setInput("setting-max-tool-calls", data.max_tool_calls);
  setInput("setting-auto-save", data.auto_save_interval);

  setCheck("setting-explain-mode", data.explain_mode !== false);
  setInput("setting-scan-allowlist", data.scan_allowlist ?? "127.0.0.1");
}

function initSidebarDrag(): void {
  const handle = document.getElementById("sidebar-drag-handle");
  const sidebar = document.getElementById("sidebar");
  if (!handle || !sidebar) return;

  let isDragging = false;
  handle.addEventListener("mousedown", (e) => {
    isDragging = true;
    handle.classList.add("active");
    e.preventDefault();
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
  });
  document.addEventListener("mousemove", (e) => {
    if (!isDragging) return;
    const width = Math.max(180, Math.min(500, e.clientX));
    document.documentElement.style.setProperty("--sidebar-width", width + "px");
  });
  document.addEventListener("mouseup", () => {
    if (!isDragging) return;
    isDragging = false;
    handle.classList.remove("active");
    document.body.style.cursor = "";
    document.body.style.userSelect = "";
    const w = parseInt(getComputedStyle(sidebar).width);
    saveSetting("sidebar_width", w);
  });
}

async function loadOllamaModels(): Promise<void> {
  let data: { models: string[] } | null = null;
  try {
    data = await apiGet<{ models: string[] }>("/api/v1/ollama/models");
  } catch (error) {
    showError(error);
    return;
  }
  if (!data?.models?.length) return;
  const provSelect = document.getElementById("setting-provider") as HTMLSelectElement | null;
  if (!provSelect) return;

  if (!Array.from(provSelect.options).some((o) => o.value === "ollama")) {
    const opt = document.createElement("option");
    opt.value = "ollama";
    opt.textContent = `ollama (${t("settings.providerTab.modelsCount", "{count} models").replace("{count}", String(data.models.length))})`;
    provSelect.appendChild(opt);
  }
  if (provSelect.value === "ollama") {
    const modelSelect = document.getElementById("setting-model") as HTMLSelectElement | null;
    const selected = modelSelect?.value;
    fillOptions(modelSelect, data.models.map((m) => ({ value: m, label: m })), selected);
  }
}

async function loadModelsForProvider(providerName: string): Promise<void> {
  const modelSelect = document.getElementById("setting-model") as HTMLSelectElement | null;
  if (!modelSelect) return;

  if (providerName === "ollama") {
    let data: { models: string[] } | null = null;
    try {
      data = await apiGet<{ models: string[] }>("/api/v1/ollama/models");
    } catch (error) {
      showError(error);
      return;
    }
    fillOptions(
      modelSelect,
      data?.models?.length
        ? data.models.map((m) => ({ value: m, label: m }))
        : [{ value: "", label: t("settings.providerTab.noOllamaModels", "No Ollama models") }],
    );
    return;
  }

  const provider = currentProviders.find((p) => p.name === providerName);
  const models = provider?.models ?? [];
  fillOptions(
    modelSelect,
    models.length > 0
      ? models.map((m) => ({ value: m, label: m }))
      : [{ value: "", label: t("settings.providerTab.selectModel", "Select model") }],
  );
}

async function saveSetting(key: string, value: unknown): Promise<void> {
  if ((VISUAL_KEYS as readonly string[]).includes(key)) {
    localStorage.setItem(`nex_setting_${key}`, JSON.stringify(value));
    applyVisualSettings();
  } else if (key === "language") {
    localStorage.setItem("nex_setting_language", JSON.stringify(value));
  } else if (key === "max_sessions") {
    localStorage.setItem("nex_setting_max_sessions", JSON.stringify(value));
  }
  await apiPost("/api/v1/settings", { [key]: value });
}

async function saveApiKeys(): Promise<void> {
  const keys: Record<string, string> = {};
  for (const p of ["gemini", "openai", "anthropic", "deepseek"]) {
    const input = document.getElementById(`key-${p}`) as HTMLInputElement;
    if (input && input.value.trim()) keys[p] = input.value.trim();
  }
  if (Object.keys(keys).length === 0) return;

  try {
    const res = await apiFetch(`${API_BASE}/api/v1/settings`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ api_keys: keys }),
    });
    assertResponse(res);
    const msg = document.getElementById("keys-saved-msg");
    if (msg) { msg.style.display = "block"; setTimeout(() => { msg.style.display = "none"; }, 3000); }
    for (const p of ["gemini", "openai", "anthropic", "deepseek"]) {
      const input = document.getElementById(`key-${p}`) as HTMLInputElement | null;
      if (input) input.value = "";
    }
  } catch (error) {
    showError(error);
  }
}

function applyAccentColor(hex: string): void {
  const match = /^#([0-9a-f]{6})$/i.exec(hex);
  if (!match) return;
  document.documentElement.style.setProperty("--accent", hex);
  const r = parseInt(match[1].slice(0, 2), 16);
  const g = parseInt(match[1].slice(2, 4), 16);
  const b = parseInt(match[1].slice(4, 6), 16);
  document.documentElement.style.setProperty("--accent-rgb", `${r}, ${g}, ${b}`);
  const lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  let safeR = r, safeG = g, safeB = b;
  if (lum < 0.25) {
    const maxChannel = Math.max(r, g, b, 1);
    const scale = Math.max(180 / maxChannel, 3);
    safeR = Math.min(255, Math.round(r * scale));
    safeG = Math.min(255, Math.round(g * scale));
    safeB = Math.min(255, Math.round(b * scale));
  }
  document.documentElement.style.setProperty("--accent-safe-rgb", `${safeR}, ${safeG}, ${safeB}`);
  const lightR = Math.min(255, safeR + 30);
  const lightG = Math.min(255, safeG + 30);
  const lightB = Math.min(255, safeB + 30);
  document.documentElement.style.setProperty("--accent-light-rgb", `${lightR}, ${lightG}, ${lightB}`);
  const v100 = (v: number) => Math.round(v + (255 - v) * 0.6);
  document.documentElement.style.setProperty("--accent-100-rgb", `${v100(safeR)}, ${v100(safeG)}, ${v100(safeB)}`);
  const v200 = (v: number) => Math.round(v + (255 - v) * 0.3);
  document.documentElement.style.setProperty("--accent-200-rgb", `${v200(safeR)}, ${v200(safeG)}, ${v200(safeB)}`);
}
