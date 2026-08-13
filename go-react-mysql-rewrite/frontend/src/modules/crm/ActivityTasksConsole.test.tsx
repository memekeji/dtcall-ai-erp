import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ActivityTasksConsole } from "./ActivityTasksConsole";

describe("ActivityTasksConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("loads tasks and records a completed task", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: { tasks: [{ id: 8, title: "回访方案", status: "pending", priority: "high", opportunity_id: 3 }], activities: [{ id: 5, subject: "需求沟通", activity_type: "meeting", opportunity_id: 3 }], opportunities: [{ id: 3, name: "年度项目" }] } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: { id: 8, status: "completed" } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: { tasks: [{ id: 8, title: "回访方案", status: "completed", priority: "high", opportunity_id: 3 }], activities: [], opportunities: [{ id: 3, name: "年度项目" }] } }) });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("prompt", vi.fn().mockReturnValue("已完成回访"));
    render(<ActivityTasksConsole />);
    expect(await screen.findByText("回访方案")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "完成任务 回访方案" }));
    await screen.findByText("任务已完成");
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/customer/crm/tasks/8/complete/", expect.objectContaining({ method: "POST" }));
  });
});
