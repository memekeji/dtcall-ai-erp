import { useCallback, useEffect, useMemo, useState } from "react";
import { CircleAlert, Filter, Plus, RefreshCw, Search, Trash2, UserRoundCog, X } from "lucide-react";
import { api, formPost, type LegacyResponse } from "../../shared/api/client";
import type { AppPage } from "../../shared/layout/AppShell";
import { ProjectsConsole } from "../project/ProjectsConsole";
import { ContractsConsole } from "../contract/ContractsConsole";
import { InventoryBalancesConsole } from "../inventory/InventoryBalancesConsole";
import { InventoryTransactionsConsole } from "../inventory/InventoryTransactionsConsole";

type AdminPage = Exclude<AppPage, "home" | "storage" | "disk" | "enterprise" | "personal-dashboard" | "work-calendar" | "messages" | "tasks" | "ai" | "production-process-routes" | "production-plans" | "production-tasks" | "production-procedures" | "production-equipment" | "production-boms" | "production-quality" | "production-completion" | "production-product-receipts" | "production-statistics" | "production-scheduling" | "production-line-day-plans" | "production-material-requests" | "production-order-changes" | "production-material-confirmations" | "production-data" | "production-data-pipeline" | "production-monitoring" | "production-material-issue" | "production-material-return" | "production-material-scrap" | "customer-sources" | "customer-grades" | "customer-intents" | "customers" | "crm-interactions" | "crm-commercial" | "payroll" | "supply-forecast" | "marketing" | "spider" | "hrbp" | "supply-chain" | "oa-meetings" | "oa-schedules" | "inventory-categories" | "inventory-warehouses" | "inventory-locations" | "inventory-items" | "inventory-stockins" | "inventory-stockouts" | "inventory-transfers" | "inventory-stockchecks" | "inventory-sales" | "inventory-alerts" | "approval-types" | "approval-flows" | "approval-requests" | "approval-pending" | "expenses" | "finance" | "suppliers" | "personal-notes" | "personal-tasks" | "personal-contacts" | "work-records" | "work-reports" | "personal-notices" | "company-news" | "meeting-minutes">;
type Employee = { id: number; username: string; name: string; mobile: string; department_name: string; position_name: string; type: string; status: number; entry_time: string; job_number: string };
type Department = { id: number; name: string; parent_id: number; parent_name: string; leader_name: string; leader_phone: string; code: string; roles: string[]; status: number; sort: number };
type Position = { id: number; title: string; department_name?: string; desc: string; sort: number; status: number };
type Role = { id: number; name: string; description: string; status: number; departments: string[] };

const labels: Record<AdminPage, string> = { employee: "员工", department: "部门", position: "岗位", role: "角色", projects: "项目", contracts: "合同", "inventory-balances": "库存", "inventory-transactions": "库存流水" };

export function AdminConsole({ page }: { page: AdminPage }) {
  if (page === "projects") return <ProjectsConsole />;
  if (page === "contracts") return <ContractsConsole />;
  if (page === "inventory-balances") return <InventoryBalancesConsole />;
  if (page === "inventory-transactions") return <InventoryTransactionsConsole />;
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [positions, setPositions] = useState<Position[]>([]);
  const [roles, setRoles] = useState<Role[]>([]);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      if (page === "employee") {
        const params = new URLSearchParams({ page: "1", limit: "50", keyword: query });
        if (status !== "all") params.set("status", status);
        const response = await api<LegacyResponse<Employee[]>>(`/user/admin/list/?${params}`);
        if (response.code !== 0) throw new Error(response.msg ?? "员工数据加载失败");
        setEmployees(response.data ?? []);
      }
      if (page === "department") {
        const response = await api<LegacyResponse<Department[]>>("/system/department/department-list-api/");
        if (response.code !== 0) throw new Error(response.msg ?? "部门数据加载失败");
        setDepartments((response.data ?? []).filter((item) => !query || `${item.name}${item.code}`.includes(query)).filter((item) => status === "all" || String(item.status) === status));
      }
      if (page === "position") {
        const params = new URLSearchParams({ page: "1", page_size: "50", keyword: query });
        if (status !== "all") params.set("status", status);
        const response = await api<LegacyResponse<Position[]>>(`/position/list-data/?${params}`);
        if (response.code !== 0) throw new Error(response.msg ?? "岗位数据加载失败");
        setPositions(response.data ?? []);
      }
      if (page === "role") {
        const response = await api<LegacyResponse<{ items: Role[] }>>(`/user/group/api/?page=1&limit=50&keyword=${encodeURIComponent(query)}`);
        if (response.code !== 200) throw new Error(response.msg ?? "角色数据加载失败");
        setRoles((response.data?.items ?? []).filter((item) => status === "all" || String(item.status) === status));
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "加载失败");
    } finally { setLoading(false); }
  }, [page, query, status]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => { setQuery(""); setStatus("all"); setNotice(""); setCreateOpen(false); }, [page]);

  const title = labels[page];
  const count = useMemo(() => ({ employee: employees.length, department: departments.length, position: positions.length, role: roles.length, projects: 0, contracts: 0, "inventory-balances": 0, "inventory-transactions": 0 })[page], [page, employees, departments, positions, roles]);
  const message = (text: string) => { setNotice(text); window.setTimeout(() => setNotice(""), 2600); };

  async function mutate(path: string, values: Record<string, string | number | string[]>, success: string, method = "POST") {
    try { const response = await formPost(path, values, method); if (![0, 200].includes(response.code)) throw new Error(response.msg ?? "操作失败"); message(success); await load(); return true; }
    catch (cause) { setError(cause instanceof Error ? cause.message : "操作失败"); return false; }
  }

  async function openCreate() {
    setError("");
    try {
      const requests: Promise<void>[] = [];
      if ((page === "employee" || page === "position") && departments.length === 0) {
        requests.push(api<LegacyResponse<Department[]>>("/system/department/department-list-api/").then((response) => {
          if (response.code !== 0) throw new Error(response.msg ?? "部门候选项加载失败");
          setDepartments(response.data ?? []);
        }));
      }
      if (page === "employee" && positions.length === 0) {
        requests.push(api<LegacyResponse<Position[]>>("/position/list-data/?page=1&page_size=200&status=1").then((response) => {
          if (response.code !== 0) throw new Error(response.msg ?? "岗位候选项加载失败");
          setPositions(response.data ?? []);
        }));
      }
      await Promise.all(requests);
      setCreateOpen(true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "基础数据加载失败");
    }
  }

  return <div className="resource-page">
    <div className="resource-heading">
      <div><p className="eyebrow">管理目录</p><h1 className="page-title">{title}</h1><span className="resource-count">当前 {count} 条</span></div>
      <button type="button" className="primary-command" onClick={() => void openCreate()}><Plus size={16} aria-hidden="true" />新建{title}</button>
    </div>
    <div className="tool-row">
      <label className="search-field"><Search size={16} aria-hidden="true" /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={`搜索${title}`} onKeyDown={(event) => { if (event.key === "Enter") void load(); }} /></label>
      <label className="status-select"><Filter size={15} aria-hidden="true" /><select value={status} onChange={(event) => setStatus(event.target.value)}><option value="all">全部状态</option><option value="1">启用</option><option value="0">停用</option></select></label>
      <button type="button" className="icon-button" title="刷新列表" onClick={() => void load()} disabled={loading}><RefreshCw size={17} aria-hidden="true" /></button>
    </div>
    {notice ? <div className="notice" role="status">{notice}</div> : null}
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} aria-hidden="true" /><span>{error}</span><button type="button" onClick={() => void load()}>重试</button></div> : null}
    {page === "employee" ? <EmployeeTable items={employees} busy={loading} onAction={mutate} /> : null}
    {page === "department" ? <DepartmentTable items={departments} busy={loading} onAction={mutate} /> : null}
    {page === "position" ? <PositionTable items={positions} busy={loading} onAction={mutate} /> : null}
    {page === "role" ? <RoleTable items={roles} busy={loading} onAction={mutate} /> : null}
    {createOpen ? <CreateDialog page={page} departments={departments} positions={positions} onClose={() => setCreateOpen(false)} onSubmit={async (path, values, success) => { if (await mutate(path, values, success)) setCreateOpen(false); }} /> : null}
  </div>;
}

function Empty({ busy, columns }: { busy: boolean; columns: number }) { return <tr><td className="empty-cell" colSpan={columns}>{busy ? "正在加载..." : "没有匹配的数据"}</td></tr>; }
function Badge({ value }: { value: number }) { return <span className={`status-badge ${value === 1 ? "is-active" : "is-inactive"}`}>{value === 1 ? "启用" : "停用"}</span>; }
function IconAction({ title, children, onClick, danger = false }: { title: string; children: React.ReactNode; onClick: () => void; danger?: boolean }) { return <button type="button" title={title} className={`table-icon ${danger ? "danger" : ""}`} onClick={onClick}>{children}</button>; }
type Action = (path: string, values: Record<string, string | number | string[]>, success: string, method?: string) => Promise<boolean>;

function EmployeeTable({ items, busy, onAction }: { items: Employee[]; busy: boolean; onAction: Action }) { return <div className="data-frame"><table><thead><tr><th>员工</th><th>部门 / 岗位</th><th>工号</th><th>联系方式</th><th>入职日期</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>{items.length ? items.map((item) => <tr key={item.id}><td><strong>{item.name || item.username}</strong><small>{item.username} · {item.type}</small></td><td>{item.department_name || "-"}<small>{item.position_name || "未设置岗位"}</small></td><td>{item.job_number || "-"}</td><td>{item.mobile || "-"}</td><td>{item.entry_time || "-"}</td><td><Badge value={item.status} /></td><td className="table-actions"><IconAction title="切换员工状态" onClick={() => void onAction(`/user/employee/${item.id}/change-status/`, { status: item.status === 1 ? 0 : 1 }, "员工状态已更新")}><UserRoundCog size={16} /></IconAction><IconAction title="删除员工" danger onClick={() => { if (window.confirm(`删除员工“${item.name || item.username}”？`)) void onAction("/user/admin/delete/", { "ids[]": [String(item.id)] }, "员工已删除"); }}><Trash2 size={16} /></IconAction></td></tr>) : <Empty busy={busy} columns={7} />}</tbody></table></div>; }
function DepartmentTable({ items, busy, onAction }: { items: Department[]; busy: boolean; onAction: Action }) { return <div className="data-frame"><table><thead><tr><th>部门</th><th>负责人</th><th>部门角色</th><th>排序</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>{items.length ? items.map((item) => <tr key={item.id}><td><strong>{item.name}</strong><small>{item.code || "未生成编号"}{item.parent_name ? ` · ${item.parent_name}` : ""}</small></td><td>{item.leader_name || "未设置"}<small>{item.leader_phone || ""}</small></td><td>{item.roles?.length ? item.roles.join("、") : "未分配"}</td><td>{item.sort}</td><td><Badge value={item.status} /></td><td className="table-actions"><IconAction title="切换部门状态" onClick={() => void onAction(`/system/department/${item.id}/change_status/`, { status: item.status === 1 ? 0 : 1 }, "部门状态已更新")}><UserRoundCog size={16} /></IconAction><IconAction title="删除部门" danger onClick={() => { if (window.confirm(`删除部门“${item.name}”？`)) void onAction(`/system/department/${item.id}/delete/`, {}, "部门已删除"); }}><Trash2 size={16} /></IconAction></td></tr>) : <Empty busy={busy} columns={6} />}</tbody></table></div>; }
function PositionTable({ items, busy, onAction }: { items: Position[]; busy: boolean; onAction: Action }) { return <div className="data-frame"><table><thead><tr><th>岗位</th><th>所属部门</th><th>说明</th><th>排序</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>{items.length ? items.map((item) => <tr key={item.id}><td><strong>{item.title}</strong></td><td>{item.department_name || "通用岗位"}</td><td className="truncate-cell">{item.desc || "-"}</td><td>{item.sort}</td><td><Badge value={item.status} /></td><td className="table-actions"><IconAction title="切换岗位状态" onClick={() => void onAction(item.status === 1 ? "/position/disable/" : "/position/enable/", { id: item.id }, "岗位状态已更新")}><UserRoundCog size={16} /></IconAction><IconAction title="删除岗位" danger onClick={() => { if (window.confirm(`删除岗位“${item.title}”？`)) void onAction(`/position/delete/${item.id}/`, {}, "岗位已删除", "DELETE"); }}><Trash2 size={16} /></IconAction></td></tr>) : <Empty busy={busy} columns={6} />}</tbody></table></div>; }
function RoleTable({ items, busy, onAction }: { items: Role[]; busy: boolean; onAction: Action }) { return <div className="data-frame"><table><thead><tr><th>角色</th><th>说明</th><th>关联部门</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>{items.length ? items.map((item) => <tr key={item.id}><td><strong>{item.name}</strong></td><td className="truncate-cell">{item.description || "-"}</td><td>{item.departments?.length ? item.departments.join("、") : "未关联"}</td><td><Badge value={item.status} /></td><td className="table-actions"><IconAction title="切换角色状态" onClick={() => void onAction(`/user/group/${item.id}/toggle-status/`, {}, "角色状态已更新")}><UserRoundCog size={16} /></IconAction><IconAction title="删除角色" danger onClick={() => { if (window.confirm(`删除角色“${item.name}”？`)) void onAction(`/user/group/${item.id}/`, {}, "角色已删除", "DELETE"); }}><Trash2 size={16} /></IconAction></td></tr>) : <Empty busy={busy} columns={5} />}</tbody></table></div>; }

function CreateDialog({ page, departments, positions, onClose, onSubmit }: { page: AdminPage; departments: Department[]; positions: Position[]; onClose: () => void; onSubmit: (path: string, values: Record<string, string | number | string[]>, success: string) => Promise<void> }) {
  const [saving, setSaving] = useState(false); const [error, setError] = useState("");
  async function submit(event: React.FormEvent<HTMLFormElement>) { event.preventDefault(); const form = new FormData(event.currentTarget); const values = Object.fromEntries(form.entries()) as Record<string, string>; setSaving(true); setError(""); try { if (page === "employee") await onSubmit("/user/admin/create/", values, "员工已创建"); if (page === "department") await onSubmit("/system/department/add/", values, "部门已创建"); if (page === "position") await onSubmit("/position/add/", values, "岗位已创建"); if (page === "role") await onSubmit("/user/group/create/", values, "角色已创建"); } catch (cause) { setError(cause instanceof Error ? cause.message : "保存失败"); } finally { setSaving(false); } }
  return <div className="modal-backdrop" role="presentation"><section className="form-dialog" role="dialog" aria-modal="true" aria-labelledby="create-title"><header><div><p className="eyebrow">新建记录</p><h2 id="create-title">新建{labels[page]}</h2></div><button type="button" className="icon-button" title="关闭" onClick={onClose}><X size={18} /></button></header><form onSubmit={submit}>{page === "employee" ? <EmployeeFields departments={departments} positions={positions} /> : null}{page === "department" ? <DepartmentFields departments={departments} /> : null}{page === "position" ? <><Field name="title" label="岗位名称" required /><Field name="did" label="所属部门"><select name="did" defaultValue="0"><option value="0">通用岗位</option>{departments.map((department) => <option key={department.id} value={department.id}>{department.name}</option>)}</select></Field><Field name="sort" label="排序"><input name="sort" type="number" min="0" defaultValue="0" /></Field><Field name="desc" label="岗位说明"><textarea name="desc" rows={3} /></Field></> : null}{page === "role" ? <><Field name="name" label="角色名称" required /><Field name="description" label="角色说明"><textarea name="description" rows={4} /></Field><Field name="status" label="状态"><select name="status" defaultValue="true"><option value="true">启用</option><option value="false">停用</option></select></Field></> : null}{error ? <p className="form-error">{error}</p> : null}<footer><button type="button" className="secondary-command" onClick={onClose}>取消</button><button type="submit" className="primary-command" disabled={saving}>{saving ? "保存中..." : "保存"}</button></footer></form></section></div>;
}
function Field({ label, name, required, children }: { label: string; name: string; required?: boolean; children?: React.ReactNode }) { return <label className="form-field"><span>{label}{required ? <b> *</b> : null}</span>{children ?? <input name={name} required={required} />}</label>; }
function EmployeeFields({ departments, positions }: { departments: Department[]; positions: Position[] }) { return <div className="form-grid"><Field name="name" label="员工姓名" required /><Field name="username" label="登录账号" required /><Field name="password" label="初始密码" required><input name="password" type="password" required /></Field><Field name="mobile" label="手机号码" required /><Field name="did" label="主部门" required><select name="did" required defaultValue=""><option value="" disabled>请选择</option>{departments.map((department) => <option key={department.id} value={department.id}>{department.name}</option>)}</select></Field><Field name="position_id" label="岗位" required><select name="position_id" required defaultValue=""><option value="" disabled>请选择</option>{positions.map((position) => <option key={position.id} value={position.id}>{position.title}</option>)}</select></Field><Field name="type" label="员工类型" required><select name="type" required defaultValue="正式员工"><option>正式员工</option><option>试用员工</option><option>实习员工</option><option>外包员工</option></select></Field><Field name="entry_time" label="入职日期" required><input name="entry_time" type="date" required /></Field><Field name="job_number" label="工号" /><Field name="status" label="状态"><select name="status" defaultValue="1"><option value="1">正常</option><option value="-1">待入职</option><option value="0">禁止登录</option><option value="2">离职</option></select></Field></div>; }
function DepartmentFields({ departments }: { departments: Department[] }) { return <div className="form-grid"><Field name="name" label="部门名称" required /><Field name="pid" label="上级部门"><select name="pid" defaultValue="0"><option value="0">顶级部门</option>{departments.map((department) => <option key={department.id} value={department.id}>{department.name}</option>)}</select></Field><Field name="sort" label="排序"><input name="sort" type="number" min="0" defaultValue="0" /></Field><Field name="phone" label="联系电话" /><Field name="status" label="状态"><select name="status" defaultValue="1"><option value="1">启用</option><option value="0">停用</option></select></Field><Field name="remark" label="部门说明"><textarea name="remark" rows={3} /></Field></div>; }
