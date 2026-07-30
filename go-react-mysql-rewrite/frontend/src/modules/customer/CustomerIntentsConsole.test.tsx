import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CustomerIntentsConsole } from "./CustomerIntentsConsole";

describe("CustomerIntentsConsole", () => {
  it("loads customer intents from the legacy-compatible endpoint", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 4, name: "高意向", sort: 1, status: 1, create_time: "2026-07-29 09:00:00" }] }) }));
    render(<CustomerIntentsConsole />);
    expect(await screen.findByText("高意向")).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith(expect.stringContaining("/customer/intent/list/data/?"), expect.anything());
  });
});
