import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PersonalContactsConsole } from "./PersonalContactsConsole";

describe("PersonalContactsConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("searches contacts and posts the legacy contact form", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 8, name: "王丽", company: "联络公司", position: "顾问", phone: "", mobile: "13800000000", email: "wang@example.com", address: "", notes: "", tags: "客户,重点", is_important: true, created_at: "2026-07-28T10:00:00Z" }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, msg: "联系人保存成功！", data: { id: 9 } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 2, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<PersonalContactsConsole />);
    expect(await screen.findByText("王丽")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新增联系人" }));
    fireEvent.change(screen.getByLabelText(/姓名/), { target: { value: "张敏" } });
    fireEvent.change(screen.getByLabelText(/邮箱/), { target: { value: "zhang@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await screen.findByRole("status");
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/personal/contact/add/", expect.objectContaining({ method: "POST" }));
  });
});
