import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ProductReceiptsConsole } from "./ProductReceiptsConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("lists product receipts and runs the approval-to-stock-in lifecycle", async () => {
  const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => ({ ok: true, json: async () => path.includes("/review/") || path.includes("/execute/") || path.includes("/cancel/") ? { code: 0, data: null } : { code: 0, data: [{ id: 8, code: "PRD-001", completion_report_code: "WC-001", production_plan_name: "门板生产", receipt_date: "2026-07-30", receipt_quantity: 20, storage_location: "成品仓", status: 1, status_display: "待审核" }] } }));
  vi.stubGlobal("fetch", fetchMock);

  render(<ProductReceiptsConsole />);
  expect(await screen.findByText("PRD-001")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "审核入库" }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/api/product-receipt/8/review/", expect.objectContaining({ method: "POST" })));
});

it("creates a receipt from a completion report", async () => {
  const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => ({ ok: true, json: async () => {
    if (path === "/production/api/completion/") return { code: 0, data: [{ id: 3, code: "WC-001", production_task_id: 4, report_date: "2026-07-30", qualified_quantity: 8, status: 2 }] };
    if (path === "/production/api/plan/") return { code: 0, data: [{ id: 5, code: "PP-001", name: "门板生产" }] };
    if (path === "/production/api/product-receipt/") return { code: 0, data: [{ id: 8, code: "PRD-001", receipt_quantity: 20, status: 1, status_display: "待审核" }] };
    return { code: 0, data: { id: 9 } };
  } }));
  vi.stubGlobal("fetch", fetchMock);

  render(<ProductReceiptsConsole />);
  await screen.findByText("PRD-001");
  fireEvent.click(screen.getByRole("button", { name: "新建入库" }));
  await screen.findByLabelText("完工申报单");
  fireEvent.change(screen.getByLabelText("完工申报单"), { target: { value: "3" } });
  fireEvent.change(screen.getByLabelText("生产计划"), { target: { value: "5" } });
  fireEvent.change(screen.getByLabelText("入库数量"), { target: { value: "8" } });
  fireEvent.change(screen.getByLabelText("存储位置"), { target: { value: "成品仓" } });
  fireEvent.click(screen.getByRole("button", { name: "保存" }));

  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/api/product-receipt/", expect.objectContaining({ method: "POST" })));
  const call = fetchMock.mock.calls.find(([path, init]) => path === "/production/api/product-receipt/" && init?.method === "POST");
  expect(JSON.parse(call?.[1]?.body as string)).toMatchObject({ completion_report_id: 3, production_plan_id: 5, receipt_quantity: 8, storage_location: "成品仓" });
});
