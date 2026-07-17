import { render, screen } from "@testing-library/react";
import { IntlProvider } from "react-intl";
import { describe, expect, it } from "vitest";
import { MyMessage } from "./MyMessage.jsx";

describe("MyMessage", async () => {
  it("Should be rendered correctly", async () => {
    render(
      <IntlProvider locale="en">
        <MyMessage />
      </IntlProvider>,
    );
    expect(screen.getByText("Hello from the example library!")).not.toBeNull();
  });
});
