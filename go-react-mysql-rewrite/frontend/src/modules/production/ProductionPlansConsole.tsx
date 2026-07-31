import { useEffect, useState } from "react";
import { Ban, ClipboardCheck, CircleCheckBig, Pause, Play, Plus, RotateCcw } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type Plan = {
  id: number;
  name: string;
  code: string;
  quantity: number;
  unit: string;
  plan_start_date: string;
  plan_end_date: string;
  status: number;
  priority: number;
  description: string;
};

const statusLabels: Record<number, string> = { 1: "待审核", 2: "已审核", 3: "生产中", 4: "已完成", 5: "已取消", 6: "已挂起" };
const priorityLabels: Record<number, string> = { 1: "低", 2: "普通", 3: "高", 4: "紧急" };

export function ProductionPlansConsole() {
  const [plans, setPlans] = useState<Plan[]>([]);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const [form, setForm] = useState({ name: "", code: "", quantity: "", unit: "件", planStartDate: "", planEndDate: "", priority: "2", productId: "", bomId: "", managerId: "", description: "" });

  const load = async () => {
    try {
      const response = await api<LegacyResponse<Plan[]>>("/production/api/plan/");
      if (response.code !== 0) throw new Error(response.msg);
      setPlans(response.data ?? []);
      setError("");
    } catch {
      setError("生产计划加载失败");
    }
  };
  useEffect(() => { void load(); }, []);

  const transition = async (id: number, action: "review" | "start" | "complete" | "cancel" | "suspend" | "resume") => {
    try {
      const response = await api<LegacyResponse<null>>(`/production/api/plan/${id}/${action}/`, { method: "POST" });
      if (response.code !== 0) throw new Error(response.msg);
      await load();
    } catch {
      setError("生产计划状态更新失败");
    }
  };
  const save = async () => {
    if (!form.name.trim() || Number(form.quantity) <= 0 || !form.unit.trim() || !form.planStartDate || !form.planEndDate) {
      setError("请完整填写生产计划信息");
      return;
    }
    try {
      const response = await api<LegacyResponse<{ id: number }>>("/production/api/plan/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: form.name.trim(), code: form.code.trim(), quantity: Number(form.quantity), unit: form.unit.trim(), plan_start_date: form.planStartDate, plan_end_date: form.planEndDate, priority: Number(form.priority), product_id: Number(form.productId) || 0, bom_id: Number(form.bomId) || 0, manager_id: Number(form.managerId) || 0, description: form.description.trim() }),
      });
      if (response.code !== 0) throw new Error(response.msg);
      setOpen(false);
      setForm({ name: "", code: "", quantity: "", unit: "件", planStartDate: "", planEndDate: "", priority: "2", productId: "", bomId: "", managerId: "", description: "" });
      await load();
    } catch {
      setError("生产计划创建失败");
    }
  };

  return <div className="resource-page"><div className="resource-heading"><div><p className="eyebrow">生产执行</p><h1 className="page-title">生产计划</h1></div><button type="button" className="primary-command" onClick={() => setOpen(true)}><Plus size={16} />新建计划</button></div>{error ? <div className="error-state" role="alert">{error}</div> : null}<div className="data-frame"><table><thead><tr><th>计划编号</th><th>计划名称</th><th>计划数量</th><th>计划周期</th><th>优先级</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>{plans.length ? plans.map((plan) => <tr key={plan.id}><td><strong>{plan.code || `PP-${plan.id}`}</strong></td><td>{plan.name}</td><td>{plan.quantity} {plan.unit}</td><td>{plan.plan_start_date || "-"} 至 {plan.plan_end_date || "-"}</td><td>{priorityLabels[plan.priority] ?? "普通"}</td><td>{statusLabels[plan.status] ?? "未知"}</td><td>{plan.status === 1 ? <><button type="button" className="table-icon" aria-label="审核计划" title="审核计划" onClick={() => void transition(plan.id, "review")}><ClipboardCheck size={16} /></button><button type="button" className="table-icon" aria-label="取消计划" title="取消计划" onClick={() => void transition(plan.id, "cancel")}><Ban size={16} /></button></> : plan.status === 2 ? <><button type="button" className="table-icon" aria-label="启动计划" title="启动计划" onClick={() => void transition(plan.id, "start")}><Play size={16} /></button><button type="button" className="table-icon" aria-label="取消计划" title="取消计划" onClick={() => void transition(plan.id, "cancel")}><Ban size={16} /></button></> : plan.status === 3 ? <><button type="button" className="table-icon" aria-label="完成计划" title="完成计划" onClick={() => void transition(plan.id, "complete")}><CircleCheckBig size={16} /></button><button type="button" className="table-icon" aria-label="挂起计划" title="挂起计划" onClick={() => void transition(plan.id, "suspend")}><Pause size={16} /></button></> : plan.status === 6 ? <><button type="button" className="table-icon" aria-label="恢复计划" title="恢复计划" onClick={() => void transition(plan.id, "resume")}><RotateCcw size={16} /></button><button type="button" className="table-icon" aria-label="取消计划" title="取消计划" onClick={() => void transition(plan.id, "cancel")}><Ban size={16} /></button></> : null}</td></tr>) : <tr><td className="empty-cell" colSpan={7}>暂无生产计划</td></tr>}</tbody></table></div>{open ? <section className="form-dialog" role="dialog" aria-modal="true" aria-label="新建生产计划"><header><h2>新建生产计划</h2></header><div className="form-grid"><Field label="计划名称" value={form.name} onChange={(name) => setForm({ ...form, name })} required /><Field label="计划编号" value={form.code} onChange={(code) => setForm({ ...form, code })} /><Field label="计划数量" type="number" value={form.quantity} onChange={(quantity) => setForm({ ...form, quantity })} required /><Field label="计量单位" value={form.unit} onChange={(unit) => setForm({ ...form, unit })} required /><Field label="计划开始日期" type="date" value={form.planStartDate} onChange={(planStartDate) => setForm({ ...form, planStartDate })} required /><Field label="计划结束日期" type="date" value={form.planEndDate} onChange={(planEndDate) => setForm({ ...form, planEndDate })} required /><label className="form-field"><span>优先级</span><select aria-label="优先级" value={form.priority} onChange={(event) => setForm({ ...form, priority: event.target.value })}><option value="1">低</option><option value="2">普通</option><option value="3">高</option><option value="4">紧急</option></select></label><Field label="产品 ID" type="number" value={form.productId} onChange={(productId) => setForm({ ...form, productId })} /><Field label="BOM ID" type="number" value={form.bomId} onChange={(bomId) => setForm({ ...form, bomId })} /><Field label="负责人 ID" type="number" value={form.managerId} onChange={(managerId) => setForm({ ...form, managerId })} /><label className="form-field"><span>计划说明</span><textarea aria-label="计划说明" value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></label></div><footer><button type="button" className="secondary-command" onClick={() => setOpen(false)}>取消</button><button type="button" className="primary-command" onClick={() => void save()}>保存</button></footer></section> : null}</div>;
}

function Field({ label, value, onChange, type = "text", required = false }: { label: string; value: string; onChange: (value: string) => void; type?: string; required?: boolean }) {
  return <label className="form-field"><span>{label}</span><input aria-label={label} type={type} min={type === "number" ? "0" : undefined} value={value} required={required} onChange={(event) => onChange(event.target.value)} /></label>;
}
