import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CustomerGradesConsole } from "./CustomerGradesConsole";

describe("CustomerGradesConsole", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("lists grades and submits a new customer grade", async () => {
    const fetchMock = vi.fn((path: string) => {
      if (path === "/customer/grade/form/") return Promise.resolve({ ok: true, json: async () => ({ code: 0, msg: "保存成功" }) });
      return Promise.resolve({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 4, title: "重点客户", sort: 10, status: 1, create_time: "2026-07-29 09:00:00" }] }) });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<CustomerGradesConsole />);

    expect(await screen.findByText("重点客户")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新增等级" }));
    fireEvent.change(screen.getByLabelText(/等级名称/), { target: { value: "普通客户" } });
    fireEvent.change(screen.getByLabelText("排序"), { target: { value: "20" } });
    fireEvent.change(screen.getByLabelText("状态"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));

    await screen.findByRole("status");
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/customer/grade/form/", expect.objectContaining({ method: "POST" })));
  });
});
