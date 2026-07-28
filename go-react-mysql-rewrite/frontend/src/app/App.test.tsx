import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

describe("App", () => {
  afterEach(() => {
    window.location.hash = "";
    vi.unstubAllGlobals();
  });

  it("renders the storage configuration page for the storage hash", async () => {
    window.location.hash = "#storage";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ code: 0, data: [] }),
    }));

    render(<App />);

    expect(await screen.findByRole("heading", { name: "存储配置管理" })).toBeInTheDocument();
  });
});
