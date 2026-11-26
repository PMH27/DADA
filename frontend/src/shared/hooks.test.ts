import { describe, expect, it } from "vitest";

import type { FramingConfig } from "./api/client";
import { framingLabel } from "./hooks";

const cfg: FramingConfig = {
  weights: { clickbait: 0.35, evaluative: 0.3, emotional: 0.35 },
  bands: [
    [15, "informatiu"],
    [40, "emfàtic"],
    [101, "alarmista / clickbait"],
  ],
};

describe("framingLabel", () => {
  it("maps a score to the configured band (upper limit exclusive)", () => {
    expect(framingLabel(0, cfg)).toBe("informatiu");
    expect(framingLabel(14.9, cfg)).toBe("informatiu");
    expect(framingLabel(15, cfg)).toBe("emfàtic");
    expect(framingLabel(65, cfg)).toBe("alarmista / clickbait");
    expect(framingLabel(100, cfg)).toBe("alarmista / clickbait");
  });

  it("returns an empty label until the config has loaded", () => {
    expect(framingLabel(50, undefined)).toBe("");
  });
});
