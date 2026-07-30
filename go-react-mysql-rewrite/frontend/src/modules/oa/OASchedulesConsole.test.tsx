import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { OASchedulesConsole } from "./OASchedulesConsole";

describe("OASchedulesConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("loads schedules and posts a new personal work schedule", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 4, title: "整理报价", start_time: "2026-07-28T09:00", end_time: "2026-07-28T10:30", labor_time: 1.5, labor_type: 1, labor_type_display: "案头工作", content: "更新报价单", work_cate: "", task: "", project: "" }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, msg: "操作成功", data: { id: 5 } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 2, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<OASchedulesConsole />);
    expect(await screen.findByText("整理报价")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新增日程" }));
    fireEvent.change(screen.getByLabelText(/日程标题/), { target: { value: "复核合同" } });
    fireEvent.change(screen.getByLabelText(/开始时间/), { target: { value: "2026-07-28T13:00" } });
    fireEvent.change(screen.getByLabelText(/结束时间/), { target: { value: "2026-07-28T14:00" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await screen.findByRole("status");
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/oa/schedule/add/", expect.objectContaining({ method: "POST" }));
  });

  it("switches to calendar and loads daily schedule events", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 0, data: [] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ([{ id: 6, title: "[2工时] 客户会议", start: "2026-07-28T09:00", end: "2026-07-28T11:00" }, { id: 0, title: "【当天总工时：2】", start: "2026-07-28", end: "2026-07-28" }]) });
    vi.stubGlobal("fetch", fetchMock);

    render(<OASchedulesConsole initialDate={new Date(2026, 6, 1)} />);
    await screen.findByText("暂无工作日程");
    fireEvent.click(screen.getByRole("tab", { name: "日历视图" }));
    expect(await screen.findByText(/客户会议/)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/oa/schedule/calendar/?start=2026-07-01&end=2026-07-31", expect.anything());
  });
});
