import { beforeEach, describe, expect, it } from "vitest";
import {
  getMaxSessions,
  loadSessions,
  sanitizeStoredSession,
  sanitizeStoredSessions,
} from "./history";

const store = new Map<string, string>();

const fakeLocalStorage = {
  getItem: (key: string) => store.get(key) ?? null,
  setItem: (key: string, value: string) => { store.set(key, value); },
  removeItem: (key: string) => { store.delete(key); },
  clear: () => { store.clear(); },
  key: (index: number) => Array.from(store.keys())[index] ?? null,
  get length() { return store.size; },
};

describe("historial local", () => {
  beforeEach(() => {
    store.clear();
    Object.defineProperty(globalThis, "localStorage", {
      value: fakeLocalStorage,
      configurable: true,
      writable: true,
    });
  });

  it("descarta imágenes y mensajes inválidos", () => {
    const session = sanitizeStoredSession({
      id: "abc-123",
      title: "  Sesión  ",
      createdAt: 1000,
      updatedAt: 2000,
      messages: [
        { role: "user", text: "hola", image_data: "AAAA", image_mime: "image/png" },
        { role: "assistant", text: "adiós" },
        { role: "system", text: "ignorar" },
        null,
      ],
    });

    expect(session).not.toBeNull();
    expect(session?.title).toBe("Sesión");
    expect(session?.messages).toHaveLength(2);
    expect(session?.messages[0]).not.toHaveProperty("image_data");
    expect(session?.messages[0]).not.toHaveProperty("image_mime");
  });

  it("rechaza ids inseguros", () => {
    expect(sanitizeStoredSession({ id: '<img src=x onerror=alert(1)>', messages: [] })).toBeNull();
  });

  it("respeta max_sessions guardado", () => {
    localStorage.setItem("nex_setting_max_sessions", JSON.stringify(7));
    expect(getMaxSessions()).toBe(7);
    const sessions = [1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => ({
      id: `s${n}`, title: `Chat ${n}`, messages: [], createdAt: n, updatedAt: n,
    }));
    expect(sanitizeStoredSessions(sessions).map((s) => s.id)).toEqual(["s3", "s4", "s5", "s6", "s7", "s8", "s9"]);
  });

  it("carga un activeId válido o usa la primera sesión", () => {
    localStorage.setItem("nex_sessions", JSON.stringify({
      sessions: [
        { id: "one", title: "One", messages: [], createdAt: 1, updatedAt: 1 },
        { id: "two", title: "Two", messages: [], createdAt: 2, updatedAt: 2 },
      ],
      activeId: "missing",
    }));
    expect(loadSessions()?.activeId).toBe("one");
  });
});
