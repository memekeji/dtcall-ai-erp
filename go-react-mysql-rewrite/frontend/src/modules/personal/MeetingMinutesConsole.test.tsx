import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MeetingMinutesConsole } from "./MeetingMinutesConsole";

describe("MeetingMinutesConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("lists accessible minutes and saves a new minute through legacy endpoints", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 7, title: "项目启动会", meeting_type: "project", meeting_date: "2026-07-28T10:00", location: "会议室A", host: "张三", attendees: "张三,李四", content: "确认范围", decisions: "本周排期", action_items: "李四跟进", attachments: "", is_public: true, recorder_name: "张三" }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: { id: 8 } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 2, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<MeetingMinutesConsole />);
    expect(await screen.findByText("项目启动会")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "下载会议纪要" })).toHaveAttribute("href", "/personal/minutes/download/7/");
    fireEvent.click(screen.getByRole("button", { name: "新建会议纪要" }));
    fireEvent.change(screen.getByLabelText(/会议主题/), { target: { value: "周例会" } });
    fireEvent.change(screen.getByLabelText(/会议时间/), { target: { value: "2026-07-28T10:00" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await screen.findByRole("status");
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/personal/minutes/add/", expect.objectContaining({ method: "POST" }));
  });
});
