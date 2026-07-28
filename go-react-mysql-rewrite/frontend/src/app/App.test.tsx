import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

describe("App", () => {
  afterEach(() => {
    cleanup();
    window.location.hash = "";
    vi.unstubAllGlobals();
  });

  it("renders the enterprise management page for the enterprise hash", async () => {
    window.location.hash = "#enterprise";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, data: [] }) }));

    render(<App />);

    expect(await screen.findByRole("heading", { name: "企业管理" })).toBeInTheDocument();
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

  it("renders personal notes for the personal-notes hash", async () => {
    window.location.hash = "#personal-notes";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, count: 0, data: [] }) }));
    render(<App />);
    expect(await screen.findByRole("heading", { name: "个人笔记" })).toBeInTheDocument();
  });

  it("renders personal tasks for the personal-tasks hash", async () => {
    window.location.hash = "#personal-tasks";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, count: 0, data: [] }) }));
    render(<App />);
    expect(await screen.findByRole("heading", { name: "个人任务" })).toBeInTheDocument();
  });
});
