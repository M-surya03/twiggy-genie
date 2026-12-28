import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import Dropdown from "./Dropdown";

describe("Dropdown", () => {
  it("opens and closes with Escape, returning focus", async () => {
    const user = userEvent.setup();
    render(<Dropdown label="City" value="Bengaluru" options={["Bengaluru", "Mumbai"]} onChange={vi.fn()} />);
    const trigger = screen.getByRole("button", { name: /city/i });
    await user.click(trigger);
    expect(screen.getByRole("menu")).toBeTruthy();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });
});
