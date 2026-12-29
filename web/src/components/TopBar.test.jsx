import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import TopBar from "./TopBar";

const { apiMock, updateUserMock } = vi.hoisted(() => ({
  apiMock: vi.fn(),
  updateUserMock: vi.fn(),
}));

vi.mock("../lib/api", () => ({ api: apiMock }));
vi.mock("../state/session", () => ({
  useSession: () => ({
    user: { id: 8, email: "user@example.test", city: "Bengaluru", diet: "nonveg" },
    signOut: vi.fn(),
    updateUser: updateUserMock,
  }),
}));

describe("TopBar preferences", () => {
  beforeEach(() => {
    apiMock.mockReset();
    updateUserMock.mockReset();
    apiMock.mockResolvedValue({
      id: 8,
      email: "user@example.test",
      city: "Chennai",
      diet: "veg",
    });
  });

  it("saves top-bar diet and location changes to the signed-in profile", async () => {
    const user = userEvent.setup();
    render(<MemoryRouter><TopBar /></MemoryRouter>);

    await user.click(screen.getByRole("button", { name: /Diet/ }));
    await user.click(await screen.findByRole("menuitem", { name: "Veg" }));
    await waitFor(() => {
      expect(apiMock).toHaveBeenCalledWith("/auth/profile", {
        method: "PATCH",
        body: JSON.stringify({ diet: "veg" }),
      });
    });
    expect(updateUserMock).toHaveBeenCalledWith(expect.objectContaining({ diet: "veg" }));

    await user.click(screen.getByRole("button", { name: /Location/ }));
    await user.click(await screen.findByRole("menuitem", { name: "Chennai" }));
    await waitFor(() => {
      expect(apiMock).toHaveBeenLastCalledWith("/auth/profile", {
        method: "PATCH",
        body: JSON.stringify({ city: "Chennai" }),
      });
    });
    expect(updateUserMock).toHaveBeenLastCalledWith(expect.objectContaining({ city: "Chennai" }));
  });
});
