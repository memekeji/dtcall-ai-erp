import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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

  it("shows question banks and automatic generation controls", async () => {
    vi.stubGlobal("fetch", vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => ({ code: 0, data: path === "/hrbp/api/question-banks/" ? [{ id: 6, name: "Go 题库", difficulty: "medium", question_count: 12 }] : path === "/hrbp/api/auto-rules/" ? [{ id: 7, name: "Go 自动组卷", total_questions: 10, status: "active" }] : path === "/hrbp/api/dashboard/" ? { open_positions: 0, total_candidates: 0, pending_reviews: 0, interviews: 0, pending_exam_reviews: 0, onboarding_count: 0 } : [] }) })));
    render(<HRBPConsole />);
    expect(await screen.findByText("题库与自动组卷")).toBeInTheDocument();
    expect(await screen.findByText("Go 自动组卷")).toBeInTheDocument();
  });

  it("uploads selected resume files with candidate metadata and refreshes the workbench", async () => {
    const fetchMock = vi.fn((path: string, init?: RequestInit) => {
      if (path === "/hrbp/api/positions/1/resumes/upload/") {
        expect(init?.method).toBe("POST");
        expect(init?.body).toBeInstanceOf(FormData);
        expect(new Headers(init?.headers).get("Content-Type")).toBeNull();
        const body = init?.body as FormData;
        expect(body.get("candidate_name")).toBe("王五");
        expect(body.get("candidate_phone")).toBe("13800138000");
        expect(body.getAll("resume_files")).toHaveLength(2);
        return Promise.resolve({ ok: true, json: async () => ({ code: 0, data: [] }) });
      }
      return Promise.resolve({
        ok: true,
        json: async () => ({
          code: 0,
          data: path === "/hrbp/api/dashboard/"
            ? { open_positions: 1, total_candidates: 0, pending_reviews: 0, interviews: 0, pending_exam_reviews: 0, onboarding_count: 0 }
            : path === "/hrbp/api/positions/"
              ? [{ id: 1, title: "Go 工程师", status: "published", location: "上海", headcount: 1 }]
              : [],
        }),
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<HRBPConsole />);

    fireEvent.click(await screen.findByRole("button", { name: "登记候选人" }));
    fireEvent.change(screen.getByLabelText("应聘岗位"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("候选人姓名"), { target: { value: "王五" } });
    fireEvent.change(screen.getByLabelText("联系电话"), { target: { value: "13800138000" } });
    const files = [new File(["first"], "resume.pdf", { type: "application/pdf" }), new File(["second"], "portfolio.docx", { type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" })];
    fireEvent.change(screen.getByLabelText("选择简历附件"), { target: { files } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));

    expect(await screen.findByText("简历上传成功，已登记 2 份候选人简历")).toBeInTheDocument();
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/hrbp/api/positions/1/resumes/upload/", expect.any(Object)));
    expect(fetchMock.mock.calls.filter(([path]) => path === "/hrbp/api/dashboard/")).toHaveLength(2);
  });
});
