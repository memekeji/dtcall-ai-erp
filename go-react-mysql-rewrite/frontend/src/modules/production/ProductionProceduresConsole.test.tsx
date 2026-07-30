import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ProductionProceduresConsole } from "./ProductionProceduresConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it("lists procedures and creates a procedure", async () => {
  const fetchMock = vi.fn(async (path: string) => ({ ok: true, json: async () => path === "/production/api/procedure/" ? { code: 0, data: [{ id: 1, name: "焊接", code: "PROC-WELD", standard_time: 1.5, cost_per_hour: 30, status: 1 }] } : { code: 0, data: { id: 2 } } }));
  vi.stubGlobal("fetch", fetchMock);
  render(<ProductionProceduresConsole />);
  expect(await screen.findByText("PROC-WELD")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "新建工序" }));
  fireEvent.change(screen.getByLabelText("工序名称"), { target: { value: "喷涂" } });
  fireEvent.change(screen.getByLabelText("工序编码"), { target: { value: "PROC-PAINT" } });
  fireEvent.click(screen.getByRole("button", { name: "保存" }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/api/procedure/", expect.objectContaining({ method: "POST" })));
});
