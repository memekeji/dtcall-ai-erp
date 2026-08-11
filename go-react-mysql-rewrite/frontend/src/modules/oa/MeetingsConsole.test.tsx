import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MeetingsConsole } from "./MeetingsConsole";

describe("MeetingsConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("loads visible meetings and creates a room booking with participants", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 4, title: "项目周会", meeting_date: "2026-08-11 09:00:00", meeting_end_time: "2026-08-11 10:00:00", host_name: "张三", room: "A101", join_names: "李四", summary: "", resolution: "" }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [{ id: 2, title: "A101", capacity: 12 }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [{ id: 3, name: "李四", department: "研发" }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, msg: "会议预订成功", data: { id: 8 } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 2, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<MeetingsConsole />);
    expect(await screen.findByText("项目周会")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "预订会议" }));
    expect(await screen.findByText("新建会议" )).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/会议主题/), { target: { value: "评审会" } });
    fireEvent.change(screen.getByLabelText(/开始时间/), { target: { value: "2026-08-11T14:00" } });
    fireEvent.change(screen.getByLabelText(/结束时间/), { target: { value: "2026-08-11T15:00" } });
    fireEvent.click(screen.getByRole("button", { name: "提交预订" }));
    expect(await screen.findByRole("status")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenNthCalledWith(4, "/oa/meeting/apply/", expect.objectContaining({ method: "POST" }));
  });
});
