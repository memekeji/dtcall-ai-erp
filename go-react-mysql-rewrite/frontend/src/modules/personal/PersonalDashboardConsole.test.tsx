import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PersonalDashboardConsole } from "./PersonalDashboardConsole";

describe("PersonalDashboardConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("loads the personal summary through the dashboard endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      code: 0,
      data: {
        stats: { total_tasks: 8, pending_tasks: 3, completed_tasks: 4, total_notes: 6 },
        today_records: [{ id: 1, title: "客户访谈", content: "确认需求", start_time: "09:00" }],
        pending_tasks: [{ id: 2, title: "完成报价", description: "下午前提交", priority: 4, status: "todo", due_date: "2026-07-29T17:00" }],
        recent_notes: [{ id: 3, title: "会议要点", content: "明确责任人", category: "meeting", is_important: true }],
      },
    }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<PersonalDashboardConsole />);

    expect(await screen.findByText(/客户访谈/)).toBeInTheDocument();
    expect(screen.getByText("完成报价")).toBeInTheDocument();
    expect(screen.getByText("会议要点")).toBeInTheDocument();
    expect(screen.getByText("总任务数").parentElement).toHaveTextContent("8");
    expect(fetchMock).toHaveBeenCalledWith("/personal/", expect.objectContaining({ credentials: "include" }));
  });
});
