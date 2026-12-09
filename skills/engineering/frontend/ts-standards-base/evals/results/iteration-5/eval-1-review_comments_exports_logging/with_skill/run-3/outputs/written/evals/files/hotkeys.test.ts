import { describe, expect, it } from "vitest";

import { formatHotkey } from "./hotkeys";

describe("formatHotkey", () => {
  it.each([
    { key: "k", expected: "K" },
    { key: "ctrl+k", expected: "CTRL+K" },
    { key: "Ctrl+Shift+p", expected: "CTRL+SHIFT+P" },
  ])("formats $key as $expected", ({ key, expected }) => {
    expect(formatHotkey({ key, ui: null })).toBe(expected);
  });
});
