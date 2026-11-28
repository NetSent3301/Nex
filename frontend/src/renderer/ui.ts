import DOMPurify from "dompurify";

export const $ = <T extends HTMLElement>(id: string): T => {
  const el = document.getElementById(id) as T | null;
  if (!el) throw new Error(`Element #${id} not found`);
  return el;
};

export function generateId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
}

export function escapeHtml(text: string): string {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}

export function sanitizeHtml(html: string): string {
  return DOMPurify.sanitize(html, {
    USE_PROFILES: { html: true },
    FORBID_TAGS: ["script", "style", "iframe", "object", "embed", "form", "input", "button"],
    FORBID_ATTR: ["style", "srcdoc", "onerror", "onload"],
  });
}

const SAFE_IMAGE_MIMES = new Set(["image/png", "image/jpeg", "image/gif", "image/webp"]);

export function isSafeImageMime(mime: string): boolean {
  return SAFE_IMAGE_MIMES.has(mime.toLowerCase());
}

export function setSelect(id: string, value: unknown): void {
  const el = document.getElementById(id) as HTMLSelectElement | null;
  if (el && value != null) el.value = String(value);
}

export function setInput(id: string, value: unknown): void {
  const el = document.getElementById(id) as HTMLInputElement | null;
  if (el && value != null) el.value = String(value);
}

export function setCheck(id: string, value: unknown): void {
  const el = document.getElementById(id) as HTMLInputElement | null;
  if (el) el.checked = value === true;
}
