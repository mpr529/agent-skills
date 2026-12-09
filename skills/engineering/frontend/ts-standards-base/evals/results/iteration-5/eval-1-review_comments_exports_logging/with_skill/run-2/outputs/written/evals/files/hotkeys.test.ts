import { afterEach, describe, expect, it, vi } from "vitest";

import { formatHotkey } from "./hotkeys";

describe("formatHotkey", () => {
  afterEach(() => {
    vi.resetAllMocks();
  });

  it.each([
    { key: "k", expected: "K" },
    { key: "ctrl+k", expected: "CTRL+K" },
    { key: "ctrl+shift+p", expected: "CTRL+SHIFT+P" },
    { key: "Meta+Enter", expected: "META+ENTER" },
  ])("formats $key as $expected", ({ key, expected }) => {
    expect(formatHotkey({ key, ui: null })).toBe(expected);
  });

  it("ignores ui metadata", () => {
    expect(formatHotkey({ key: "ctrl+s", ui: { description: "Save" } })).toBe(
      "CTRL+S",
    );
  });
});
