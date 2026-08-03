import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MarketingConsole } from "./MarketingConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("lists marketing campaigns and starts an approved campaign", async () => {
  const fetchMock = vi.fn(async (path: string, init?: RequestInit) => ({ ok: true, json: async () => responseFor(path, init) }));
  vi.stubGlobal("fetch", fetchMock);
  render(<MarketingConsole />);
  expect(await screen.findByText("秋季新品触达")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "启动" }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/marketing/api/campaigns/1/action/", expect.objectContaining({ method: "POST" })));
});

function responseFor(path: string, init?: RequestInit) {
  if (path === "/marketing/api/dashboard/") return { code: 0, data: { credentials: [{ id: 1, name: "企业邮件", channel: "email", provider: "smtp", status: "live_verified", masked_summary: { password: "****" } }], campaigns: [{ id: 1, name: "秋季新品触达", objective: "新品推广", status: "approved", budget_amount: 5000, audience_count: 3, metrics: { tasks_total: 3, delivered: 1 } }] } };
  if (path.includes("/action/")) return { code: 0, data: { id: 1, name: "秋季新品触达", status: "running" } };
  if (init?.method === "POST") return { code: 0, data: {} };
  return { code: 0, data: [] };
}
