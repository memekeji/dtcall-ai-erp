import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Circle, CircleAlert, ClipboardCheck, Plus, RefreshCw, X } from "lucide-react";
import { api, formPost, type LegacyResponse } from "../../shared/api/client";

type Task = { id: number; title: string; description: string; priority: number; status: string; progress: number };
type TaskValues = Record<string, string>;

const statusLabel: Record<string, string> = { todo: "待办", in_progress: "进行中", completed: "已完成", cancelled: "已取消" };

export function PersonalTasksConsole() {
  const [items, setItems] = useState<Task[]>([]);
  const [count, setCount] = useState(0);
  const [status, setStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [creating, setCreating] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams();
      if (status) params.set("status", status);
      const response = await api<LegacyResponse<Task[]>>(`/personal/task/?${params}`);
      if (response.code !== 0) throw new Error(response.msg ?? "任务加载失败");
      setItems(response.data ?? []);
      setCount(response.count ?? 0);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "任务加载失败");
    } finally {
      setLoading(false);
    }
  }, [status]);

  useEffect(() => { void load(); }, [load]);

  async function toggle(item: Task) {
    try {
      const response = await formPost(`/personal/task/${item.id}/toggle/`, {});
      if (response.code !== 0) throw new Error(response.msg ?? "操作失败");
      setNotice(item.status === "completed" ? "任务已恢复待办" : "任务已标记完成");
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "操作失败");
    }
  }

  async function create(values: TaskValues) {
    try {
      const response = await formPost("/personal/task/add/", values);
      if (response.code !== 0) throw new Error(response.msg ?? "保存失败");
      setNotice(response.msg ?? "任务新增成功");
      setCreating(false);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "保存失败");
    }
  }

  return <div className="resource-page">
    <div className="resource-heading"><div><p className="eyebrow">个人办公</p><h1 className="page-title">个人任务</h1><span className="resource-count">当前 {count} 条</span></div><button type="button" className="primary-command" title="新增任务" onClick={() => setCreating(true)}><Plus size={16} />新增任务</button></div>
    <div className="tool-row"><label className="status-select"><select value={status} onChange={(event) => setStatus(event.target.value)}><option value="">全部状态</option>{Object.entries(statusLabel).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label><button type="button" className="icon-button" title="刷新列表" onClick={() => void load()}><RefreshCw size={17} /></button></div>
    {notice ? <div className="notice" role="status">{notice}</div> : null}
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} /><span>{error}</span><button type="button" onClick={() => void load()}>重试</button></div> : null}
    <div className="data-frame"><table><thead><tr><th>任务</th><th>优先级</th><th>进度</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>{items.length ? items.map((item) => <tr key={item.id}><td><strong>{item.title}</strong><small>{item.description || "无任务说明"}</small></td><td><span className={`task-priority priority-${item.priority}`}>{["", "低", "中", "高", "紧急"][item.priority]}</span></td><td><div className="task-progress"><i style={{ width: `${item.progress}%` }} /><span>{item.progress}%</span></div></td><td>{statusLabel[item.status] ?? item.status}</td><td className="table-actions"><button type="button" className="table-icon" title={item.status === "completed" ? "恢复待办" : "标记完成"} aria-label={item.status === "completed" ? "恢复待办" : "标记完成"} onClick={() => void toggle(item)}>{item.status === "completed" ? <CheckCircle2 size={16} /> : <Circle size={16} />}</button></td></tr>) : <tr><td className="empty-cell" colSpan={5}>{loading ? "正在加载..." : "暂无任务"}</td></tr>}</tbody></table></div>
    {creating ? <TaskDialog onClose={() => setCreating(false)} onSave={create} /> : null}
  </div>;
}

function TaskDialog({ onClose, onSave }: { onClose: () => void; onSave: (values: TaskValues) => Promise<void> }) {
  const [saving, setSaving] = useState(false);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    try {
      await onSave(Object.fromEntries(new FormData(event.currentTarget).entries()) as TaskValues);
    } finally {
      setSaving(false);
    }
  }

  return <div className="modal-backdrop"><section className="form-dialog" role="dialog" aria-modal="true" aria-labelledby="task-dialog-title">
    <header><div><p className="eyebrow">个人办公</p><h2 id="task-dialog-title">新增任务</h2></div><button type="button" className="icon-button" title="关闭" onClick={onClose}><X size={18} /></button></header>
    <form onSubmit={submit}>
      <label className="form-field"><span>任务标题 <b>*</b></span><input name="title" required autoFocus /></label>
      <label className="form-field"><span>任务说明</span><textarea name="description" rows={5} /></label>
      <div className="form-grid"><label className="form-field"><span>优先级</span><select name="priority" defaultValue="2"><option value="1">低</option><option value="2">中</option><option value="3">高</option><option value="4">紧急</option></select></label><label className="form-field"><span>状态</span><select name="status" defaultValue="todo">{Object.entries(statusLabel).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label></div>
      <label className="form-field"><span>进度</span><input name="progress" type="number" min="0" max="100" defaultValue="0" /></label>
      <footer><button type="button" className="secondary-command" onClick={onClose}>取消</button><button type="submit" className="primary-command" disabled={saving}>{saving ? "保存中..." : "保存"}</button></footer>
    </form>
  </section></div>;
}
