import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ChatWelcome from "./ChatWelcome";

const { apiMock } = vi.hoisted(() => ({ apiMock: vi.fn() }));

vi.mock("../lib/api", () => ({ api: apiMock }));
vi.mock("../state/session", () => ({
  useSession: () => ({ token: "test-token", user: { email: "user@example.test" } }),
}));
vi.mock("../state/cart", () => ({ useCart: () => ({ cart: null }) }));
vi.mock("../lib/stream", () => ({
  readSse: async (_response, onEvent) => {
    onEvent("done", { message: "I found a new option.", last_options: [] });
  },
}));

describe("ChatWelcome", () => {
  beforeEach(() => {
    apiMock.mockReset();
    apiMock.mockResolvedValue([
      { id: 1, role: "user", content: "Show me dinner ideas" },
      { id: 2, role: "assistant", content: "Here are some options." },
    ]);
    vi.stubEnv("VITE_API_BASE_URL", "http://localhost");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true }));
  });

  it("keeps the previous turns visible when another message is sent", async () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route element={<Outlet context={{ activeThreadId: "thread-1" }} />}>
            <Route path="/" element={<ChatWelcome />} />
          </Route>
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByText("Show me dinner ideas")).toBeTruthy();
    const composer = screen.getByRole("textbox", { name: "Message Genie" });
    fireEvent.change(composer, { target: { value: "Find biryani" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    expect(await screen.findByText("I found a new option.")).toBeTruthy();
    await waitFor(() => expect(screen.getByText("Here are some options.")).toBeTruthy());
    expect(screen.getByText("Show me dinner ideas")).toBeTruthy();
    expect(screen.getByText("Find biryani")).toBeTruthy();
  });
});
