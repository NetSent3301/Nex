import type { ChatSession, Message } from "../types";

const STORAGE_KEY = "nex_sessions";
const MAX_SESSIONS_KEY = "nex_setting_max_sessions";
const DEFAULT_MAX_SESSIONS = 50;
const ID_PATTERN = /^[A-Za-z0-9_-]{1,80}$/;

export function getMaxSessions(): number {
  try {
    const raw = localStorage.getItem(MAX_SESSIONS_KEY);
    if (raw === null) return DEFAULT_MAX_SESSIONS;
    const parsed = JSON.parse(raw);
    if (typeof parsed !== "number" || !Number.isFinite(parsed)) return DEFAULT_MAX_SESSIONS;
    return Math.max(5, Math.min(500, Math.floor(parsed)));
  } catch {
    return DEFAULT_MAX_SESSIONS;
  }
}

export function sanitizeStoredSession(value: unknown): ChatSession | null {
  if (value == null || typeof value !== "object") return null;
  const raw = value as Record<string, unknown>;
  if (typeof raw.id !== "string" || !ID_PATTERN.test(raw.id)) return null;

  const now = Date.now();
  const createdAt = typeof raw.createdAt === "number" && Number.isFinite(raw.createdAt)
    ? raw.createdAt
    : now;
  const updatedAt = typeof raw.updatedAt === "number" && Number.isFinite(raw.updatedAt)
    ? raw.updatedAt
    : createdAt;
  const title = typeof raw.title === "string" && raw.title.trim()
    ? raw.title.trim().slice(0, 200)
    : "Chat";

  const messages: Message[] = [];
  if (Array.isArray(raw.messages)) {
    for (const item of raw.messages) {
      if (item == null || typeof item !== "object") continue;
      const msg = item as Record<string, unknown>;
      if (msg.role !== "user" && msg.role !== "assistant") continue;
      if (typeof msg.text !== "string") continue;
      const clean: Message = { role: msg.role, text: msg.text.slice(0, 200000) };
      if (typeof msg.timestamp === "number" && Number.isFinite(msg.timestamp)) {
        clean.timestamp = msg.timestamp;
      }
      messages.push(clean);
    }
  }

  return { id: raw.id, title, messages, createdAt, updatedAt };
}

export function sanitizeStoredSessions(values: unknown[]): ChatSession[] {
  const clean: ChatSession[] = [];
  for (const value of values) {
    const session = sanitizeStoredSession(value);
    if (session) clean.push(session);
  }
  return clean.slice(-getMaxSessions());
}

export function saveSessions(sessions: ChatSession[], activeId: string): void {
  try {
    const clean = sanitizeStoredSessions(sessions);
    const resolvedActive = clean.some((s) => s.id === activeId) ? activeId : clean[0]?.id ?? "";
    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ sessions: clean, activeId: resolvedActive, updatedAt: Date.now() }),
    );
  } catch (error) {
    console.warn("No se pudo guardar el historial local", error);
  }
}

export function loadSessions(): {
  sessions: ChatSession[];
  activeId: string | null;
} | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const data = JSON.parse(raw) as Record<string, unknown>;
    if (!Array.isArray(data.sessions)) return null;
    const sessions = sanitizeStoredSessions(data.sessions);
    if (sessions.length === 0) return null;
    const activeId = typeof data.activeId === "string"
      && ID_PATTERN.test(data.activeId)
      && sessions.some((s) => s.id === data.activeId)
      ? data.activeId
      : sessions[0].id;
    return { sessions, activeId };
  } catch (error) {
    console.warn("No se pudo leer el historial local", error);
    return null;
  }
}
