import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SpiderConsole } from "./SpiderConsole";

describe("SpiderConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
  it("loads tasks and queues a collection task", async () => {
    let status = "draft";
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path.includes("/action/")) status = "queued";
      const data = path.includes("/tasks/") ? [{ id: 1, name: "华东企业", target_description: "制造企业", target_count: 50, status, priority: 100 }] : [];
      return { ok: true, json: async () => ({ code: 0, data }) };
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<SpiderConsole />);
    fireEvent.click(await screen.findByRole("button", { name: "排队 华东企业" }));
    expect(await screen.findByText("采集任务已排队")).toBeInTheDocument();
  });
});
