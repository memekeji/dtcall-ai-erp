import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { WorkRecordsConsole } from "./WorkRecordsConsole";

describe("WorkRecordsConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
  it("loads work records and posts a new record through the legacy path", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 6, title: "客户访谈", content: "需求沟通", work_type: "meeting", work_date: "2026-07-28", start_time: "09:00", end_time: "10:30", duration: 1.5, progress: 80, difficulty: 3, result: "", problem: "", next_plan: "" }] }) }).mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, msg: "工作记录保存成功！", data: { id: 7 } }) }).mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 2, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<WorkRecordsConsole />);
    expect(await screen.findByText("客户访谈")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新增记录" }));
    fireEvent.change(screen.getByLabelText(/工作标题/), { target: { value: "整理周报" } });
    fireEvent.change(screen.getByLabelText(/工作内容/), { target: { value: "汇总本周事项" } });
    fireEvent.change(screen.getByLabelText(/工作日期/), { target: { value: "2026-07-28" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await screen.findByRole("status");
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/personal/record/add/", expect.objectContaining({ method: "POST" }));
  });
});
