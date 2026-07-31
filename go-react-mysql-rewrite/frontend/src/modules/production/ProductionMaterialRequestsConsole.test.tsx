import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ProductionMaterialRequestsConsole } from "./ProductionMaterialRequestsConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("lists material requests and reviews a pending request", async () => {
  const fetchMock = vi.fn(async (path: string) => ({ ok: true, json: async () => path.includes("/review/") ? { code: 0, data: null } : { code: 0, data: [{ id: 8, code: "REQ-001", production_plan_name: "门板生产", request_date: "2026-07-30", total_amount: 7, status: 1, status_display: "待审核" }] } }));
  vi.stubGlobal("fetch", fetchMock);
  render(<ProductionMaterialRequestsConsole />);
  expect(await screen.findByText("REQ-001")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "审核申请" }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/api/material-request/8/review/", expect.objectContaining({ method: "POST" })));
});

it("creates a material request with a line item", async () => {
  const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => ({ ok: true, json: async () => {
    if (path === "/production/api/plan/") return { code: 0, data: [{ id: 3, code: "PP-001", name: "门板生产" }] };
    if (path === "/inventory/api/items/") return { code: 0, data: [{ id: 5, code: "MAT-001", name: "板材", unit: "张" }] };
    if (path === "/production/api/material-request/") return { code: 0, data: [{ id: 8, code: "REQ-001", status: 1, status_display: "待审核" }] };
    return { code: 0, data: { id: 9 } };
  } }));
  vi.stubGlobal("fetch", fetchMock);
  render(<ProductionMaterialRequestsConsole />);
  await screen.findByText("REQ-001");
  fireEvent.click(screen.getByRole("button", { name: "新建申请" }));
  await screen.findByLabelText("生产计划");
  fireEvent.change(screen.getByLabelText("生产计划"), { target: { value: "3" } });
  fireEvent.change(screen.getByLabelText("物料"), { target: { value: "5" } });
  fireEvent.change(screen.getByLabelText("申请数量"), { target: { value: "2" } });
  fireEvent.change(screen.getByLabelText("单价"), { target: { value: "3.5" } });
  fireEvent.click(screen.getByRole("button", { name: "保存" }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/api/material-request/", expect.objectContaining({ method: "POST" })));
  const call = fetchMock.mock.calls.find(([path, init]) => path === "/production/api/material-request/" && init?.method === "POST");
  expect(JSON.parse(call?.[1]?.body as string)).toMatchObject({ production_plan_id: 3, items: [{ item_id: 5, request_quantity: 2, unit_cost: 3.5 }] });
});
