import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CrmInteractionsConsole } from "./CrmInteractionsConsole";

describe("CrmInteractionsConsole", () => {
  it("loads contacts, follow records and call records from compatible endpoints", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation((input: string) => Promise.resolve({ ok: true, json: async () => input.includes("contact") ? { code: 0, data: [{ id: 1, customer_id: 9, contact_person: "李工", phone: "13800000000" }] } : input.includes("followup") ? { code: 0, data: [{ id: 2, customer_id: 9, follow_type: "phone", content: "已沟通" }] } : { code: 0, data: [{ id: 3, customer_id: 9, phone: "13800000000", status: 1, duration: 60 }] } })));
    render(<CrmInteractionsConsole />);
    expect(await screen.findByText("李工")).toBeInTheDocument();
    expect(await screen.findByText("已沟通")).toBeInTheDocument();
    expect((await screen.findAllByText("13800000000")).length).toBeGreaterThan(0);
  });
});
