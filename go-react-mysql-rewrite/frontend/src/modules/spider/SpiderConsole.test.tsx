import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SpiderConsole } from "./SpiderConsole";

describe("SpiderConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
  it("loads tasks, public intelligence, and queues a collection task", async () => {
    let status = "draft";
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path.includes("/action/")) status = "queued";
      const data = path.includes("/dossier/customer/") ? { identity: { name: "华东制造", confidence: 1, marketing_eligible: true }, contacts: { count: 1, items: [{ name: "王工", position: "采购负责人" }] } }
        : path.includes("/tasks/") ? [{ id: 1, name: "华东企业", target_description: "制造企业", target_count: 50, status, priority: 100 }]
        : path.includes("/profiles/") ? [{ id: 9, customer_id: 12, name: "华东制造", marketing_eligible: true, confidence: 1 }]
        : path.includes("/public-records/") ? [{ id: 4, profile_id: 9, category: "patent", title: "智能检测装置", record_date: "2026-01-01" }]
        : [];
      return { ok: true, json: async () => ({ code: 0, data }) };
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<SpiderConsole />);
    fireEvent.click(await screen.findByRole("button", { name: "排队 华东企业" }));
    expect(await screen.findByText("采集任务已排队")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "公开情报" }));
    expect(await screen.findByText("智能检测装置")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "企业档案" }));
    fireEvent.click(await screen.findByRole("button", { name: "查看档案 华东制造" }));
    expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining("/spider/dossier/customer/12/"), expect.anything());
    expect((await screen.findByText("联系人")).parentElement).toHaveTextContent("联系人1 条");
  });
});
