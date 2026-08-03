import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { HRBPConsole } from "./HRBPConsole";

describe("HRBPConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("loads recruitment workbench and approves a candidate", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: { open_positions: 1, total_candidates: 1, pending_reviews: 1, interviews: 0, pending_exam_reviews: 0, onboarding_count: 0 } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [{ id: 1, title: "Go 工程师", status: "published", location: "上海", headcount: 1 }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [{ id: 2, candidate_name: "李四", position_title: "Go 工程师", current_stage: "hr_review", active: true }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: { id: 2, current_stage: "contact_interview" } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: { open_positions: 1, total_candidates: 1, pending_reviews: 0, interviews: 1, pending_exam_reviews: 0, onboarding_count: 0 } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [{ id: 2, candidate_name: "李四", position_title: "Go 工程师", current_stage: "contact_interview", active: true }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<HRBPConsole />);
    expect(await screen.findByText("招聘管理")).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: "通过 李四" }));
    expect(await screen.findByText("候选人已通过筛选并进入面试联系阶段")).toBeInTheDocument();
  });
});
