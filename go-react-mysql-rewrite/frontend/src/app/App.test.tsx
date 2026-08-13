import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

describe("App", () => {
  afterEach(() => {
    cleanup();
    window.location.hash = "";
    vi.unstubAllGlobals();
  });

  it("renders the enterprise management page for the enterprise hash", async () => {
    window.location.hash = "#enterprise";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, data: [] }) }));

    render(<App />);

    expect(await screen.findByRole("heading", { name: "企业管理" })).toBeInTheDocument();
  });

  it("renders the storage configuration page for the storage hash", async () => {
    window.location.hash = "#storage";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ code: 0, data: [] }),
    }));

    render(<App />);

    expect(await screen.findByRole("heading", { name: "存储配置管理" })).toBeInTheDocument();
  });

  it("renders the service configuration page for the service-config hash", async () => {
    window.location.hash = "#service-config";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, data: [] }) }));
    render(<App />);
    expect(await screen.findByRole("heading", { name: "服务配置管理" })).toBeInTheDocument();
  });

  it("renders the personal disk page for the disk hash", async () => {
    window.location.hash = "#disk";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ code: 0, data: { folders: [], files: [] } }),
    }));

    render(<App />);

    expect(await screen.findByRole("heading", { name: "个人网盘" })).toBeInTheDocument();
  });

  it("renders personal notes for the personal-notes hash", async () => {
    window.location.hash = "#personal-notes";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, count: 0, data: [] }) }));
    render(<App />);
    expect(await screen.findByRole("heading", { name: "个人笔记" })).toBeInTheDocument();
  });

  it("renders personal tasks for the personal-tasks hash", async () => {
    window.location.hash = "#personal-tasks";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, count: 0, data: [] }) }));
    render(<App />);
    expect(await screen.findByRole("heading", { name: "个人任务" })).toBeInTheDocument();
  });

  it.each([
    ["#personal-dashboard", "我的工作台"],
    ["#work-calendar", "工作日历"],
    ["#messages", "站内消息"],
    ["#tasks", "任务管理"],
    ["#production-tasks", "生产工单"],
    ["#production-data-pipeline", "数据源与采集管道"],
    ["#production-scheduling", "生产资源排程"],
    ["#projects", "项目管理"],
    ["#contracts", "销售合同"],
    ["#inventory-balances", "库存查询"],
    ["#inventory-transactions", "库存变动记录"],
    ["#customer-sources", "客户来源管理"],
    ["#customer-grades", "客户等级管理"],
    ["#customer-intents", "客户意向管理"],
    ["#customers", "客户档案"],
	["#crm-leads", "销售线索"],
	["#crm-interactions", "客户互动记录"],
	["#crm-commercial", "商机与报价"],
	["#payroll", "薪酬管理"],
	["#supply-forecast", "需求预测与备料评审"],
    ["#marketing", "营销工作台"],
    ["#update-center", "版本更新中心"],
    ["#system-tasks", "定时任务"],
    ["#admin-office", "行政办公"],
    ["#oa-schedules", "工作日程"],
    ["#inventory-categories", "库存类别"],
    ["#inventory-warehouses", "仓库管理"],
    ["#approval-types", "审批类型"],
    ["#approval-flows", "审批流程"],
    ["#approval-requests", "我的审批"],
    ["#approval-pending", "待我审批"],
    ["#expenses", "报销申请"],
    ["#suppliers", "供应商管理"],
    ["#inventory-locations", "库位管理"],
    ["#inventory-items", "物料管理"],
  ])("renders %s navigation page", async (hash, heading) => {
    window.location.hash = hash;
    const dashboard = hash === "#personal-dashboard";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      code: 0,
      count: 0,
      data: dashboard ? { stats: { total_tasks: 0, pending_tasks: 0, completed_tasks: 0, total_notes: 0 }, today_records: [], pending_tasks: [], recent_notes: [] } : [],
      results: [],
      unread_count: 0,
    }) }));

    render(<App />);

    expect(await screen.findByRole("heading", { name: heading })).toBeInTheDocument();
  });
});
