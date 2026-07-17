import { describe, it, expect } from "vitest";
import { subtract } from "./entrypoint";

describe("subtract", () => {
  it("should subtract", () => {
    expect(subtract(5, 6)).toBe(-1);
  });
});
