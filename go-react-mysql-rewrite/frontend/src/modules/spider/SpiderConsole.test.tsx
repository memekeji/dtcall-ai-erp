import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SpiderConsole } from "./SpiderConsole";

describe("SpiderConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
  it("loads tasks and queues a collection task", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [{ id: 1, name: "华东企业", target_description: "制造企业", target_count: 50, status: "draft", priority: 100 }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: { id: 1, status: "queued" } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [{ id: 1, name: "华东企业", target_description: "制造企业", target_count: 50, status: "queued", priority: 100 }] }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<SpiderConsole />);
    fireEvent.click(await screen.findByRole("button", { name: "排队 华东企业" }));
    expect(await screen.findByText("采集任务已排队")).toBeInTheDocument();
  });
});
