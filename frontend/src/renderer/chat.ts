import { marked } from "marked";
import hljs from "highlight.js/lib/common";
import { t } from "../i18n/index";
import { API_BASE, apiDelete, apiFetch } from "./api";
import { $, escapeHtml, generateId, isSafeImageMime, sanitizeHtml } from "./ui";
import {
  getActiveSession, getActiveSessionId,
  renderSidebar, showWelcome, hideWelcome, persistState,
} from "./sessions";
import { emitOrb } from "./orb-engine";

const chatContainerEl = $<HTMLElement>("chat-container");
const messageInput = $<HTMLTextAreaElement>("message-input");
const sendBtn = $<HTMLButtonElement>("send-btn");
const stopBtn = $<HTMLButtonElement>("stop-btn");

let isSending: boolean = false;
let streamAbortController: AbortController | null = null;
let activeStreamSessionId: string | null = null;

function shouldAutoScroll(): boolean {
  const el = document.getElementById("setting-auto-scroll") as HTMLInputElement | null;
  return el?.checked !== false;
}

function scrollToBottom(): void {
  if (shouldAutoScroll()) chatContainerEl.scrollTop = chatContainerEl.scrollHeight;
}

export function renderMessages(): void {
  const session = getActiveSession();
  if (!session || session.messages.length === 0) { showWelcome(); return; }

  hideWelcome();
  chatContainerEl.innerHTML = session.messages
    .map((m, index) => {
      const content = m.role === "assistant" ? renderMarkdown(m.text) : escapeHtml(m.text);
      const safeMime = m.image_mime && isSafeImageMime(m.image_mime) ? m.image_mime : null;
      const imageHtml = m.image_data && safeMime
        ? `<img class="msg-image" src="data:${safeMime};base64,${m.image_data}" alt="${escapeHtml(t("chat.imageAlt", "attached image"))}" />`
        : "";
      const body = m.text.trim() ? content + imageHtml : imageHtml;
      const avatarSvg = m.role === "assistant"
        ? `<svg class="w-[17px] h-[17px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a2 2 0 0 1 2 2v2a2 2 0 0 1-2 2 2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z"/><path d="M6.12 9.24a2 2 0 1 1 2.83-2.83l1.41 1.41a2 2 0 1 1-2.83 2.83z"/><path d="M2 12a2 2 0 0 1 2-2h2a2 2 0 0 1 0 4H4a2 2 0 0 1-2-2z"/><path d="M9 19a2 2 0 1 1 2.83-2.83l1.41 1.41A2 2 0 1 1 9 19zm8.88-9.76a2 2 0 1 1-2.83-2.83l1.41 1.41a2 2 0 1 1 2.83 2.83z"/><path d="M16 12a2 2 0 0 1 2-2h2a2 2 0 0 1 0 4h-2a2 2 0 0 1-2-2zm-3 7a2 2 0 1 1-2.83 2.83l-1.41-1.41A2 2 0 1 1 13 19z"/></svg>`
        : `<svg class="w-[17px] h-[17px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>`;

      const copyBtnHtml = m.role === "assistant"
        ? `<button class="copy-msg-btn" data-index="${index}" title="${escapeHtml(t("chat.copyResponse", "Copy response"))}">
            <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
           </button>`
        : "";

      return `
        <div class="message-wrapper ${m.role}">
          <div class="message-avatar ${m.role}">${avatarSvg}</div>
          <div class="message-body">
            <div class="flex items-center justify-between px-0.5">
              <span class="message-sender ${m.role}">${m.role === "assistant" ? t("chat.nex", "Nex") : t("chat.you", "You")}</span>
              ${copyBtnHtml}
            </div>
            <div class="message-bubble ${m.role}">${body}</div>
          </div>
        </div>`;
    })
    .join("");

  scrollToBottom();
}

export function appendMessage(role: "user" | "assistant", text: string, imageData?: string, imageMime?: string): void {
  const session = getActiveSession();
  if (!session) return;
  const image = imageData && imageMime && isSafeImageMime(imageMime)
    ? { image_data: imageData, image_mime: imageMime }
    : {};
  session.messages.push({ role, text, timestamp: Date.now(), ...image });
  session.updatedAt = Date.now();
  hideWelcome();
  renderMessages();
  renderSidebar();
  persistState();
}

function showLoading(): void {
  chatContainerEl.insertAdjacentHTML(
    "beforeend",
    `<div class="message-wrapper assistant" id="loading-msg">
      <div class="message-avatar assistant">
        <svg class="w-[17px] h-[17px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a2 2 0 0 1 2 2v2a2 2 0 0 1-2 2 2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z"/><path d="M6.12 9.24a2 2 0 1 1 2.83-2.83l1.41 1.41a2 2 0 1 1-2.83 2.83z"/><path d="M2 12a2 2 0 0 1 2-2h2a2 2 0 0 1 0 4H4a2 2 0 0 1-2-2z"/><path d="M9 19a2 2 0 1 1 2.83-2.83l1.41 1.41A2 2 0 1 1 9 19zm8.88-9.76a2 2 0 1 1-2.83-2.83l1.41 1.41a2 2 0 1 1 2.83 2.83z"/><path d="M16 12a2 2 0 0 1 2-2h2a2 2 0 0 1 0 4h-2a2 2 0 0 1-2-2zm-3 7a2 2 0 1 1-2.83 2.83l-1.41-1.41A2 2 0 1 1 13 19z"/></svg>
      </div>
      <div class="message-body">
        <div class="px-0.5"><span class="message-sender assistant">${t("chat.nex", "Nex")}</span></div>
        <div class="message-bubble loading">
          <span>${t("chat.thinking", "Thinking")}</span>
          <span class="pulse-dot"></span>
          <span class="pulse-dot"></span>
          <span class="pulse-dot"></span>
        </div>
      </div>
    </div>`
  );
  scrollToBottom();
}

function removeLoading(): void {
  document.getElementById("loading-msg")?.remove();
}

function showStreamingUI(): HTMLElement {
  removeLoading();
  const wrapper = document.createElement("div");
  wrapper.className = "message-wrapper assistant";
  wrapper.id = "streaming-msg";
  wrapper.innerHTML = `
    <div class="message-avatar assistant">
      <svg class="w-[17px] h-[17px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a2 2 0 0 1 2 2v2a2 2 0 0 1-2 2 2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z"/><path d="M6.12 9.24a2 2 0 1 1 2.83-2.83l1.41 1.41a2 2 0 1 1-2.83 2.83z"/><path d="M2 12a2 2 0 0 1 2-2h2a2 2 0 0 1 0 4H4a2 2 0 0 1-2-2z"/><path d="M9 19a2 2 0 1 1 2.83-2.83l1.41 1.41A2 2 0 1 1 9 19zm8.88-9.76a2 2 0 1 1-2.83-2.83l1.41 1.41a2 2 0 1 1 2.83 2.83z"/><path d="M16 12a2 2 0 0 1 2-2h2a2 2 0 0 1 0 4h-2a2 2 0 0 1-2-2zm-3 7a2 2 0 1 1-2.83 2.83l-1.41-1.41A2 2 0 1 1 13 19z"/></svg>
    </div>
    <div class="message-body">
      <div class="px-0.5"><span class="message-sender assistant">${t("chat.nex", "Nex")}</span></div>
      <div id="streaming-tools"></div>
      <div class="message-bubble assistant" id="streaming-bubble"></div>
    </div>
  </div>`;
  chatContainerEl.appendChild(wrapper);
  scrollToBottom();
  return wrapper;
}

function addToolCard(tool: string, args: Record<string, unknown>, description?: string): string {
  const id = "tool-" + generateId();
  const argsPreview = Object.entries(args)
    .filter(([k]) => k !== "workspace_root")
    .map(([k, v]) => `${k}: ${String(v).slice(0, 60)}`)
    .join(", ");

  const container = document.getElementById("streaming-tools");
  if (!container) return id;

  const card = document.createElement("div");
  card.className = "tool-call";
  card.id = id;
  card.innerHTML = `
    <div class="tool-call-header">
      <div class="tool-call-spinner"></div>
      <span class="tool-call-name"></span>
      <span class="tool-call-status">${t("tool.running", "running")}</span>
    </div>
    <div class="tool-call-body"></div>
  `;
  card.querySelector(".tool-call-name")!.textContent = tool;
  card.querySelector(".tool-call-body")!.textContent = argsPreview;
  if (description) {
    const why = document.createElement("div");
    why.className = "tool-call-why";
    why.textContent = `💡 ${description}`;
    card.querySelector(".tool-call-status")!.insertAdjacentElement("afterend", why);
  }
  container.appendChild(card);
  scrollToBottom();
  return id;
}

function updateToolCard(id: string, result: Record<string, unknown>): void {
  const card = document.getElementById(id);
  if (!card) return;
  const spinner = card.querySelector(".tool-call-spinner") as HTMLElement | null;
  const status = card.querySelector(".tool-call-status") as HTMLElement | null;
  if (!spinner || !status) return;

  const hasError = Boolean(result && result.error);
  spinner.style.display = "none";
  status.className = `tool-call-status ${hasError ? "tool-call-error" : "tool-call-done"}`;
  status.textContent = hasError ? t("tool.error", "error") : t("tool.done", "done");
}

function finalizeStreaming(text: string): void {
  const wrapper = document.getElementById("streaming-msg");
  if (!wrapper) return;
  wrapper.id = "";

  const session = getActiveSession();
  if (session) {
    session.messages.push({ role: "assistant", text, timestamp: Date.now() });
    session.updatedAt = Date.now();
  }

  const bubble = wrapper.querySelector("#streaming-bubble") as HTMLElement | null;
  if (bubble) {
    bubble.innerHTML = renderMarkdown(text);
    bubble.id = "";
  }
  const tools = document.getElementById("streaming-tools");
  if (tools) tools.id = "";

  renderSidebar();
  persistState();
}

function parseSseData<T>(dataStr: string): T {
  try {
    return JSON.parse(dataStr) as T;
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    throw new Error(`${t("chat.invalidSseData", "Invalid SSE data")}: ${detail}`);
  }
}

export async function sendMessage(): Promise<void> {
  const text = messageInput.value.trim();
  if (!text || isSending) return;
  const session = getActiveSession();
  if (!session) return;

  messageInput.value = "";
  messageInput.style.height = "auto";

  const pendingImage = window.__pendingImage;
  const imgData = pendingImage?.data;
  const imgMime = pendingImage?.mime;
  clearImagePreview();

  appendMessage("user", text, imgData, imgMime);

  const autoTitle = (document.getElementById("setting-auto-title") as HTMLInputElement | null)?.checked;
  if (autoTitle !== false && /^Chat\s+\d+/.test(session.title)) {
    const title = text.slice(0, 50).replace(/\n/g, " ");
    session.title = title + (text.length > 50 ? "..." : "");
    renderSidebar();
    persistState();
  }

  isSending = true;
  activeStreamSessionId = session.id;
  emitOrb("send");
  sendBtn.disabled = true;
  stopBtn.classList.add("visible");

  streamAbortController = new AbortController();

  let assistantText = "";
  showLoading();

  const body: Record<string, unknown> = { message: text, session_id: session.id };

  const providerSelect = document.getElementById("setting-provider") as HTMLSelectElement | null;
  const modelSelect = document.getElementById("setting-model") as HTMLSelectElement | null;
  const langSelect = document.getElementById("setting-language") as HTMLSelectElement | null;
  if (providerSelect?.value) body.provider = providerSelect.value;
  if (modelSelect?.value) body.model = modelSelect.value;
  if (langSelect?.value) body.language = langSelect.value;

  if (imgData && imgMime && isSafeImageMime(imgMime)) {
    body.image_data = imgData;
    body.image_mime = imgMime;
  }

  let streamErrorMessage = "";
  let finished = false;

  try {
    const response = await apiFetch(`${API_BASE}/api/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: streamAbortController.signal,
    });

    removeLoading();

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`);
    }
    if (!response.body) {
      throw new Error(t("chat.errorUnknown", "Unknown error"));
    }

    showStreamingUI();
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let cancelled = false;

    streamLoop: while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop() || "";

      for (const part of parts) {
        if (!part.trim()) continue;
        let eventType = "";
        let dataStr = "";

        for (const line of part.split("\n")) {
          if (line.startsWith("event: ")) eventType = line.slice(7);
          else if (line.startsWith("data: ")) dataStr = line.slice(6);
        }

        if (!eventType || !dataStr) continue;

        if (eventType === "tool_start") {
          const d = parseSseData<{ tool: string; args: Record<string, unknown>; description?: string }>(dataStr);
          emitOrb("tool_start", { tool: d.tool });
          addToolCard(d.tool, d.args || {}, d.description);
        } else if (eventType === "tool_end") {
          const d = parseSseData<{ result: Record<string, unknown> }>(dataStr);
          emitOrb("tool_end", { ok: !(d.result && d.result.error) });
          const cards = document.querySelectorAll<HTMLElement>(".tool-call");
          const lastCard = cards[cards.length - 1];
          if (lastCard) updateToolCard(lastCard.id, d.result || {});
        } else if (eventType === "text") {
          const chunk = parseSseData<string>(dataStr);
          if (typeof chunk !== "string") {
            throw new Error(t("chat.invalidSseData", "Invalid SSE data"));
          }
          emitOrb("text", { chars: chunk.length });
          assistantText += chunk;
          const bubble = document.getElementById("streaming-bubble");
          if (bubble) bubble.textContent = assistantText;
          scrollToBottom();
        } else if (eventType === "error") {
          const d = parseSseData<{ message?: string }>(dataStr);
          streamErrorMessage = typeof d.message === "string" ? d.message : t("chat.errorUnknown", "Unknown error");
          emitOrb("error");
        } else if (eventType === "cancelled") {
          cancelled = true;
          streamErrorMessage = t("chat.cancelled", "Execution cancelled");
          emitOrb("stop");
        } else if (eventType === "done") {
          emitOrb("done");
          finalizeStreaming(assistantText || streamErrorMessage || (cancelled ? t("chat.cancelled", "Execution cancelled") : ""));
          finished = true;
          break streamLoop;
        }
      }
    }

    if (!finished && (assistantText || streamErrorMessage)) {
      emitOrb("done");
      finalizeStreaming(assistantText || streamErrorMessage);
    }
  } catch (error: unknown) {
    if (error instanceof DOMException && error.name === "AbortError") return;
    emitOrb("error");
    removeLoading();
    document.getElementById("streaming-msg")?.remove();
    const msg = error instanceof Error ? error.message : t("chat.errorUnknown", "Unknown error");
    appendMessage("assistant", `${t("chat.errorPrefix", "⚠️ Error connecting to backend")}: ${msg}`);
  } finally {
    isSending = false;
    activeStreamSessionId = null;
    sendBtn.disabled = false;
    stopBtn.classList.remove("visible");
    messageInput.focus();
    streamAbortController = null;
  }
}

export function stopExecution(): void {
  const sessionId = activeStreamSessionId ?? getActiveSessionId();
  if (sessionId) {
    void apiDelete(`/api/v1/chat/stream/${encodeURIComponent(sessionId)}`);
  }
  streamAbortController?.abort();
  streamAbortController = null;
  emitOrb("stop");
  isSending = false;
  activeStreamSessionId = null;
  sendBtn.disabled = false;
  stopBtn.classList.remove("visible");
  removeLoading();
  const hadStreamingUI = Boolean(document.getElementById("streaming-msg"));
  document.getElementById("streaming-msg")?.remove();
  if (hadStreamingUI) {
    appendMessage("assistant", t("chat.cancelled", "Execution cancelled"));
  }
}

export function clearImagePreview(): void {
  const container = document.getElementById("image-preview");
  if (container) {
    container.classList.add("hidden");
    container.innerHTML = "";
  }
  delete window.__pendingImage;
}

function isHighlightingEnabled(): boolean {
  const el = document.getElementById("setting-syntax-highlighting") as HTMLInputElement | null;
  return el?.checked !== false;
}

function highlightCodeBlocks(root: ParentNode): void {
  if (!isHighlightingEnabled()) return;
  root.querySelectorAll<HTMLElement>("pre code").forEach((code) => {
    try {
      hljs.highlightElement(code);
    } catch (error) {
      console.warn("No se pudo resaltar un bloque de código", error);
    }
  });
}

function renderMarkdown(text: string): string {
  const raw = marked.parse(text, { gfm: true, breaks: true }) as string;
  const clean = sanitizeHtml(raw);
  const template = document.createElement("template");
  template.innerHTML = clean;
  highlightCodeBlocks(template.content);
  return template.innerHTML;
}
