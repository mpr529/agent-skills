import { render, screen } from "@testing-library/react";
import { IntlProvider } from "react-intl";
import { describe, expect, it, vi } from "vitest";
import { MyMessage } from "./MyMessage.jsx";
import * as analytics from "../analytics";

describe("MyMessage", async () => {
  it("Should be rendered correctly", async () => {
    render(
      <IntlProvider locale="en">
        <MyMessage />
      </IntlProvider>,
    );
    expect(screen.getByText("Hello from the example library!")).not.toBeNull();
  });

  it("Should emit an analytic on mount", async () => {
    const spy = vi.spyOn(analytics, "trackEvent");
    render(
      <IntlProvider locale="en">
        <MyMessage />
      </IntlProvider>,
    );
    expect(spy).toHaveBeenCalledWith("MyMessage_mounted");
    spy.mockRestore();
  });
});
