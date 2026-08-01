import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ProductionMaterialFlowConsole } from "./ProductionMaterialFlowConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("lists issue documents and reviews a pending issue", async () => {
  const fetchMock = vi.fn(async (path: string) => ({ ok: true, json: async () => path.includes("review") ? { code: 0 } : { code: 0, data: [{ id: 8, code: "ISS-001", document_type: "issue", status: 1, status_display: "待审核", warehouse_name: "原料仓", total_quantity: 2 }] } }));
  vi.stubGlobal("fetch", fetchMock);
  render(<ProductionMaterialFlowConsole type="issue" />);
  expect(await screen.findByText("ISS-001")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "审核领料" }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/api/material-issue/8/review/", expect.objectContaining({ method: "POST" })));
});

it("creates an issue linked to a reviewed material request item", async () => {
  const fetchMock = vi.fn(async (path: string, options?: RequestInit) => {
    if (path === "/production/api/material-issue/" && options?.method === "POST") return { ok: true, json: async () => ({ code: 0, data: { id: 9 } }) };
    if (path === "/production/api/material-request/") return { ok: true, json: async () => ({ code: 0, data: [{ id: 12, code: "REQ-012", production_plan_id: 3, status: 2, items: [{ id: 18, item_id: 5, material_code: "MAT-005", material_name: "板材", request_quantity: 5, issued_quantity: 1, unit_cost: 3 }] }] }) };
    if (path === "/production/api/plan/") return { ok: true, json: async () => ({ code: 0, data: [{ id: 3, code: "PLAN-003", name: "门板" }] }) };
    if (path === "/inventory/api/warehouse/") return { ok: true, json: async () => ({ code: 0, data: [{ id: 2, name: "原料仓" }] }) };
    if (path === "/inventory/api/item/") return { ok: true, json: async () => ({ code: 0, data: [{ id: 5, code: "MAT-005", name: "板材", unit: "张", standard_cost: 3 }] }) };
    return { ok: true, json: async () => ({ code: 0, data: [] }) };
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<ProductionMaterialFlowConsole type="issue" />);
  fireEvent.click(await screen.findByRole("button", { name: "新建领料" }));
  expect(await screen.findByLabelText("领料申请")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("领料申请"), { target: { value: "12" } });
  fireEvent.change(screen.getByLabelText("仓库"), { target: { value: "2" } });
  fireEvent.change(screen.getByLabelText("物料"), { target: { value: "5" } });
  fireEvent.click(screen.getByRole("button", { name: "保存" }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/api/material-issue/", expect.objectContaining({ body: expect.stringContaining('"material_request_id":12') })));
  const request = fetchMock.mock.calls.find(([path, options]) => path === "/production/api/material-issue/" && (options as RequestInit | undefined)?.method === "POST");
  expect((request?.[1] as RequestInit).body).toContain('"material_request_item_id":18');
});
