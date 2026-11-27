import { afterEach, describe, expect, it, vi } from "vitest";

import { authHeaders, getAdminToken, joinApi, setAdminToken, withKey } from "./base";

describe("joinApi", () => {
  it("sense base deixa la ruta relativa (proxy de Vite en local)", () => {
    expect(joinApi(undefined, "/api/health")).toBe("/api/health");
    expect(joinApi("", "/api/health")).toBe("/api/health");
    expect(joinApi("   ", "/api/health")).toBe("/api/health");
  });
  it("amb base l'API és absoluta i no duplica barres", () => {
    expect(joinApi("https://dada-api.up.railway.app", "/api/health")).toBe("https://dada-api.up.railway.app/api/health");
    expect(joinApi("https://dada-api.up.railway.app///", "/api/health")).toBe("https://dada-api.up.railway.app/api/health");
  });
});

describe("withKey", () => {
  it("afegeix la clau amb ? o & segons la ruta i la codifica", () => {
    expect(withKey("/api/validator/runs/3", "abc")).toBe("/api/validator/runs/3?k=abc");
    expect(withKey("/api/validator/runs/3/export?format=csv", "a b")).toBe("/api/validator/runs/3/export?format=csv&k=a%20b");
  });
  it("sense clau (local) no canvia res", () => {
    expect(withKey("/api/x", null)).toBe("/api/x");
    expect(withKey("/api/x", undefined)).toBe("/api/x");
    expect(withKey("/api/x", "")).toBe("/api/x");
  });
});

describe("token d'administració", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("sense sessionStorage (SSR, Node antic) no peta i no envia res", () => {
    vi.stubGlobal("sessionStorage", undefined);
    expect(getAdminToken()).toBeNull();
    setAdminToken("secret");
    expect(authHeaders()).toEqual({});
  });

  it("es desa a sessionStorage, s'envia com a Bearer i s'esborra", () => {
    const store = new Map<string, string>();
    vi.stubGlobal("sessionStorage", {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
      removeItem: (k: string) => void store.delete(k),
    });
    setAdminToken("  token-llarg  ");
    expect(getAdminToken()).toBe("token-llarg");
    expect(authHeaders()).toEqual({ Authorization: "Bearer token-llarg" });
    setAdminToken(null);
    expect(authHeaders()).toEqual({});
  });

  it("un emmagatzematge bloquejat no trenca l'app", () => {
    vi.stubGlobal("sessionStorage", {
      getItem: () => { throw new Error("blocked"); },
      setItem: () => { throw new Error("blocked"); },
      removeItem: () => { throw new Error("blocked"); },
    });
    expect(getAdminToken()).toBeNull();
    expect(() => setAdminToken("x")).not.toThrow();
  });
});
