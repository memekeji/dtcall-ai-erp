import { useCallback, useEffect, useState } from "react";
import { CircleAlert, Pencil, Plus, RefreshCw, Search, ToggleLeft, Trash2, X } from "lucide-react";
import { api, formPost, type LegacyResponse } from "../../shared/api/client";

type Grade = { id: number; title: string; sort: number; status: number; create_time: string };
type GradeValues = Record<string, string>;

export function CustomerGradesConsole() {
  const [items, setItems] = useState<Grade[]>([]);
  const [count, setCount] = useState(0);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [editing, setEditing] = useState<Grade | null | undefined>(undefined);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const params = new URLSearchParams({ page: "1", limit: "20" });
      if (search) params.set("search", search);
      const response = await api<LegacyResponse<Grade[]>>(`/customer/grade/list/data/?${params}`);
      if (response.code !== 0) throw new Error(response.msg ?? "客户等级数据加载失败");
      setItems(response.data ?? []); setCount(response.count ?? 0);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "客户等级数据加载失败"); }
    finally { setLoading(false); }
  }, [search]);
  useEffect(() => { void load(); }, [load]);
  function message(value: string) { setNotice(value); window.setTimeout(() => setNotice(""), 2600); }

  async function save(values: GradeValues) {
    try {
      const response = await formPost(editing ? `/customer/grade/form/${editing.id}/` : "/customer/grade/form/", values);
      if (response.code !== 0) throw new Error(response.msg ?? "保存失败");
      message(response.msg ?? "保存成功"); setEditing(undefined); await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "保存失败"); }
  }
  async function toggle(item: Grade) {
    try {
      const response = await formPost(`/customer/grade/toggle/${item.id}/`, {});
      if (response.code !== 0) throw new Error(response.msg ?? "切换状态失败");
      message(response.msg ?? "状态已更新"); await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "切换状态失败"); }
  }
  async function remove(item: Grade) {
    if (!window.confirm(`确定删除等级“${item.title}”？`)) return;
    try {
      const response = await formPost(`/customer/grade/delete/${item.id}/`, {});
      if (response.code !== 0) throw new Error(response.msg ?? "删除失败");
      message(response.msg ?? "删除成功"); await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "删除失败"); }
  }

  return <div className="resource-page"><div className="resource-heading"><div><p className="eyebrow">客户管理</p><h1 className="page-title">客户等级管理</h1><span className="resource-count">当前 {count} 条</span></div><button type="button" className="primary-command" onClick={() => setEditing(null)}><Plus size={16} aria-hidden="true" />新增等级</button></div><div className="tool-row"><label className="search-field"><Search size={16} aria-hidden="true" /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索等级名称" /></label><button type="button" className="icon-button" title="刷新列表" onClick={() => void load()} disabled={loading}><RefreshCw size={17} aria-hidden="true" /></button></div>{notice ? <div className="notice" role="status">{notice}</div> : null}{error ? <div className="error-state" role="alert"><CircleAlert size={18} aria-hidden="true" /><span>{error}</span><button type="button" onClick={() => void load()}>重试</button></div> : null}<div className="data-frame"><table><thead><tr><th>ID</th><th>等级名称</th><th>排序</th><th>状态</th><th>创建时间</th><th aria-label="操作" /></tr></thead><tbody>{items.length ? items.map((item) => <tr key={item.id}><td>{item.id}</td><td><strong>{item.title}</strong></td><td>{item.sort}</td><td><span className={item.status === 1 ? "status-badge is-active" : "status-badge is-inactive"}>{item.status === 1 ? "启用" : "禁用"}</span></td><td>{formatDate(item.create_time)}</td><td className="table-actions"><button type="button" className="table-icon" title="编辑等级" onClick={() => setEditing(item)}><Pencil size={15} aria-hidden="true" /></button><button type="button" className="table-icon" title="切换状态" onClick={() => void toggle(item)}><ToggleLeft size={16} aria-hidden="true" /></button><button type="button" className="table-icon danger" title="删除等级" onClick={() => void remove(item)}><Trash2 size={15} aria-hidden="true" /></button></td></tr>) : <tr><td className="empty-cell" colSpan={6}>{loading ? "正在加载..." : "暂无相关数据"}</td></tr>}</tbody></table></div>{editing !== undefined ? <GradeDialog grade={editing} onClose={() => setEditing(undefined)} onSave={save} /> : null}</div>;
}

function GradeDialog({ grade, onClose, onSave }: { grade: Grade | null; onClose: () => void; onSave: (values: GradeValues) => Promise<void> }) {
  const [saving, setSaving] = useState(false);
  async function submit(event: React.FormEvent<HTMLFormElement>) { event.preventDefault(); setSaving(true); try { await onSave(Object.fromEntries(new FormData(event.currentTarget).entries()) as GradeValues); } finally { setSaving(false); } }
  return <div className="modal-backdrop"><section className="form-dialog" role="dialog" aria-modal="true" aria-labelledby="grade-dialog-title"><header><div><p className="eyebrow">客户管理</p><h2 id="grade-dialog-title">{grade ? "编辑客户等级" : "新增客户等级"}</h2></div><button type="button" className="icon-button" title="关闭" onClick={onClose}><X size={18} aria-hidden="true" /></button></header><form onSubmit={submit}><div className="form-grid"><Field name="title" label="等级名称" required defaultValue={grade?.title} /><Field name="sort" label="排序" type="number" defaultValue={String(grade?.sort ?? 0)} /></div><label className="form-field"><span>状态</span><select name="status" defaultValue={String(grade?.status ?? 1)}><option value="1">启用</option><option value="0">禁用</option></select></label><footer><button type="button" className="secondary-command" onClick={onClose}>取消</button><button type="submit" className="primary-command" disabled={saving}>{saving ? "保存中..." : "保存"}</button></footer></form></section></div>;
}

function Field({ name, label, required, defaultValue, type = "text" }: { name: string; label: string; required?: boolean; defaultValue?: string; type?: string }) { return <label className="form-field"><span>{label}{required ? <b> *</b> : null}</span><input name={name} required={required} type={type} defaultValue={defaultValue} /></label>; }
function formatDate(value: string) { return value ? value.replace("T", " ").slice(0, 16) : "-"; }
