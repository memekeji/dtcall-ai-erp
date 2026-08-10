import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ProductionBOMsConsole } from "./ProductionBOMsConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("lists BOMs and creates a BOM with a material item", async () => {
  const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => ({
    ok: true,
    json: async () => path === "/production/api/bom/"
      ? { code: 0, data: [{ id: 3, name: "车架 BOM", code: "BOM-FRAME", version: "1.0", status: 1, items: [{ id: 4, material_name: "钢管", material_code: "MAT-PIPE", unit: "根", quantity: 2, unit_cost: 10 }] }] }
      : { code: 0, data: { id: 5 } },
  }));
  vi.stubGlobal("fetch", fetchMock);

  render(<ProductionBOMsConsole />);
  expect(await screen.findByText("BOM-FRAME")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "新建 BOM" }));
  fireEvent.change(screen.getByLabelText("BOM 名称"), { target: { value: "门板 BOM" } });
  fireEvent.change(screen.getByLabelText("BOM 编码"), { target: { value: "BOM-DOOR" } });
  fireEvent.change(screen.getByLabelText("物料名称"), { target: { value: "铝板" } });
  fireEvent.change(screen.getByLabelText("物料编码"), { target: { value: "MAT-AL" } });
  fireEvent.change(screen.getByLabelText("单位"), { target: { value: "张" } });
  fireEvent.change(screen.getByLabelText("用量"), { target: { value: "3" } });
  fireEvent.click(screen.getByRole("button", { name: "保存" }));

  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/api/bom/", expect.objectContaining({ method: "POST" })));
  const call = fetchMock.mock.calls.find(([path, init]) => path === "/production/api/bom/" && init?.method === "POST");
  expect(JSON.parse(call?.[1]?.body as string)).toMatchObject({ name: "门板 BOM", code: "BOM-DOOR", items: [{ material_name: "铝板", material_code: "MAT-AL", unit: "张", quantity: 3 }] });
});

it("edits an existing BOM through the update endpoint", async () => {
  const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => ({
    ok: true,
    json: async () => path === "/production/api/bom/"
      ? { code: 0, data: [{ id: 3, name: "车架 BOM", code: "BOM-FRAME", version: "1.0", status: 1, items: [{ id: 4, material_name: "钢管", material_code: "MAT-PIPE", unit: "根", quantity: 2, unit_cost: 10 }] }] }
      : { code: 0, data: null },
  }));
  vi.stubGlobal("fetch", fetchMock);

  render(<ProductionBOMsConsole />);
  await screen.findByText("BOM-FRAME");
  fireEvent.click(screen.getByRole("button", { name: "编辑 BOM" }));
  fireEvent.change(screen.getByLabelText("BOM 名称"), { target: { value: "车架 BOM 2.0" } });
  fireEvent.click(screen.getByRole("button", { name: "保存" }));

  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/api/bom/3/", expect.objectContaining({ method: "PUT" })));
});

it("copies an existing BOM with its material items", async () => {
  const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => ({
    ok: true,
    json: async () => path === "/production/api/bom/"
      ? { code: 0, data: [{ id: 3, name: "车架 BOM", code: "BOM-FRAME", version: "1.0", status: 1, items: [{ id: 4, material_name: "钢管", material_code: "MAT-PIPE", unit: "根", quantity: 2, unit_cost: 10 }] }] }
      : { code: 0, data: { id: 6 } },
  }));
  vi.stubGlobal("fetch", fetchMock);

  render(<ProductionBOMsConsole />);
  await screen.findByText("BOM-FRAME");
  fireEvent.click(screen.getByRole("button", { name: "复制 BOM" }));

  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/api/bom/3/copy/", expect.objectContaining({ method: "POST" })));
});
