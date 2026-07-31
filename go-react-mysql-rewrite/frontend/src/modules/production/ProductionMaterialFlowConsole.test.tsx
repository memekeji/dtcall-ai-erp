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
