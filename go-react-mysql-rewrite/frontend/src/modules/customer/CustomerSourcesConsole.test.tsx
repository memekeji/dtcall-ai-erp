import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CustomerSourcesConsole } from "./CustomerSourcesConsole";

describe("CustomerSourcesConsole", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("lists sources and submits a new customer source", async () => {
    const fetchMock = vi.fn((path: string) => {
      if (path === "/customer/source/form/") return Promise.resolve({ ok: true, json: async () => ({ code: 0, msg: "保存成功" }) });
      return Promise.resolve({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 4, title: "展会", sort: 10, status: 1, create_time: "2026-07-29 09:00:00" }] }) });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<CustomerSourcesConsole />);

    expect(await screen.findByText("展会")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新增来源" }));
    fireEvent.change(screen.getByLabelText(/来源名称/), { target: { value: "官网咨询" } });
    fireEvent.change(screen.getByLabelText("排序"), { target: { value: "20" } });
    fireEvent.change(screen.getByLabelText("状态"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));

    await screen.findByRole("status");
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/customer/source/form/", expect.objectContaining({ method: "POST" })));
  });

  it("sends source title filtering to the list endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, count: 0, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<CustomerSourcesConsole />);

    await screen.findByText("暂无相关数据");
    fireEvent.change(screen.getByPlaceholderText("搜索来源名称"), { target: { value: "官网" } });
    await waitFor(() => expect(fetchMock.mock.calls.some(([path]) => String(path).includes("search=%E5%AE%98%E7%BD%91"))).toBe(true));
  });
});
