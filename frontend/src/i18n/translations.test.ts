import { describe, expect, it } from "vitest";
import { localeList, locales } from "./translations";

function leafKeys(value: unknown, prefix = ""): string[] {
  if (value == null || typeof value !== "object") return [prefix];
  if (Array.isArray(value)) return [prefix];
  return Object.entries(value as Record<string, unknown>).flatMap(([key, child]) =>
    leafKeys(child, prefix ? `${prefix}.${key}` : key));
}

describe("traducciones", () => {
  it("define los cinco idiomas", () => {
    expect(localeList).toEqual(["es", "en", "fr", "pt", "de"]);
    for (const locale of localeList) expect(locales[locale].locale).toBe(locale);
  });

  it("mantiene las mismas claves en todos los idiomas", () => {
    const reference = leafKeys(locales.en).sort();
    for (const locale of localeList) {
      expect(leafKeys(locales[locale]).sort()).toEqual(reference);
    }
  });

  it("incluye entradas de bienvenida no vacías", () => {
    for (const locale of localeList) {
      expect(locales[locale].welcome.entries.length).toBeGreaterThan(0);
      for (const entry of locales[locale].welcome.entries) {
        expect(entry.message.length).toBeGreaterThan(0);
        expect(entry.subtitle.length).toBeGreaterThan(0);
      }
    }
  });
});
