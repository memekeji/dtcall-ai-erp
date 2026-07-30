import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { PersonalNotesConsole } from "./PersonalNotesConsole";

describe("PersonalNotesConsole", () => {
  it("loads notes and posts the legacy add form", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 3, title: "客户访谈", content: "记录", category: "work", tags: "客户", is_important: true, is_private: true, created_at: "2026-07-28T10:00:00Z" }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, msg: "笔记保存成功！" }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<PersonalNotesConsole />);
    expect(await screen.findByText("客户访谈")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新增笔记" }));
    fireEvent.change(screen.getByLabelText(/笔记标题/), { target: { value: "会议记录" } });
    fireEvent.change(screen.getByLabelText(/笔记内容/), { target: { value: "讨论迁移" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await screen.findByRole("status");
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/personal/note/add/", expect.objectContaining({ method: "POST" }));
  });
});
