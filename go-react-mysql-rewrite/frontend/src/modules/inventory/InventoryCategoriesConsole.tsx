import { useCallback, useEffect, useState, type FormEvent } from "react";
import { CircleAlert, Pencil, Plus, RefreshCw, Trash2, X } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type Category = {
  id: number;
  name: string;
  code: string;
  category_type: string;
  parent_id: number;
  parent_name: string;
  description: string;
  status: number;
  status_display: string;
  sort: number;
};

type Values = Record<string, string>;

const categoryTypes = [
  ["material", "原材料"], ["product", "产成品"], ["semi", "半成品"], ["pack", "包装物"], ["consumable", "消耗品"], ["other", "其他"],
] as const;

export function InventoryCategoriesConsole() {
  const [items, setItems] = useState<Category[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [editing, setEditing] = useState<Category | null | undefined>(undefined);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await api<LegacyResponse<Category[]>>("/inventory/api/category/");
      if (response.code !== 0) throw new Error(response.msg ?? "类别数据加载失败");
      setItems(response.data ?? []);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "类别数据加载失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  function message(text: string) {
    setNotice(text);
    window.setTimeout(() => setNotice(""), 2600);
  }

  async function save(values: Values) {
    setError("");
    const payload = {
      name: values.name?.trim(), code: values.code?.trim(), category_type: values.category_type,
      parent_id: Number(values.parent_id || 0), description: values.description?.trim() ?? "",
      status: Number(values.status), sort: Number(values.sort || 0),
    };
    try {
      const path = editing ? `/inventory/api/category/${editing.id}/` : "/inventory/api/category/";
      const response = await api<LegacyResponse<{ id: number }>>(path, { method: editing ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      if (response.code !== 0) throw new Error(response.msg ?? "保存失败");
      message(response.msg ?? "保存成功");
      setEditing(undefined);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "保存失败");
    }
  }

  async function remove(item: Category) {
    if (!window.confirm(`确定删除类别“${item.name}”吗？`)) return;
    setError("");
    try {
      const response = await api<LegacyResponse<unknown>>(`/inventory/api/category/${item.id}/`, { method: "DELETE" });
      if (response.code !== 0) throw new Error(response.msg ?? "删除失败");
      message(response.msg ?? "删除成功");
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "删除失败");
    }
  }

  return <div className="resource-page">
    <div className="resource-heading"><div><p className="eyebrow">库存管理</p><h1 className="page-title">库存类别</h1><span className="resource-count">当前 {items.length} 条</span></div><button type="button" className="primary-command" onClick={() => setEditing(null)}><Plus size={16} aria-hidden="true" />新增类别</button></div>
    <div className="enterprise-toolbar"><span>维护物料、产成品与耗材的分类层级</span><button type="button" className="icon-button" title="刷新列表" onClick={() => void load()} disabled={loading}><RefreshCw size={17} aria-hidden="true" /></button></div>
    {notice ? <div className="notice" role="status">{notice}</div> : null}
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} aria-hidden="true" /><span>{error}</span><button type="button" onClick={() => void load()}>重试</button></div> : null}
    <div className="data-frame enterprise-table"><table><thead><tr><th>编码</th><th>类别名称</th><th>类别类型</th><th>上级类别</th><th>排序</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>
      {items.length ? items.map((item) => <tr key={item.id}><td>{item.code}</td><td><strong>{item.name}</strong><small>{item.description || "未填写描述"}</small></td><td>{item.category_type}</td><td>{item.parent_name || "顶级类别"}</td><td>{item.sort}</td><td><StatusBadge status={item.status} label={item.status_display} /></td><td className="table-actions"><button type="button" className="table-icon" title="编辑类别" aria-label="编辑类别" onClick={() => setEditing(item)}><Pencil size={15} aria-hidden="true" /></button><button type="button" className="table-icon danger" title="删除类别" aria-label="删除类别" onClick={() => void remove(item)}><Trash2 size={15} aria-hidden="true" /></button></td></tr>) : <tr><td className="empty-cell" colSpan={7}>{loading ? "正在加载..." : "暂无类别数据"}</td></tr>}
    </tbody></table></div>
    {editing !== undefined ? <CategoryDialog item={editing} categories={items} onClose={() => setEditing(undefined)} onSave={save} /> : null}
  </div>;
}

function StatusBadge({ status, label }: { status: number; label: string }) {
  return <span className={`status-badge ${status === 1 ? "is-active" : "is-inactive"}`}>{label || (status === 1 ? "启用" : "禁用")}</span>;
}

function CategoryDialog({ item, categories, onClose, onSave }: Readonly<{ item: Category | null; categories: Category[]; onClose: () => void; onSave: (values: Values) => Promise<void> }>) {
  const [saving, setSaving] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    try { await onSave(Object.fromEntries(new FormData(event.currentTarget).entries()) as Values); } finally { setSaving(false); }
  }
  return <div className="modal-backdrop" role="presentation"><section className="form-dialog enterprise-dialog" role="dialog" aria-modal="true" aria-labelledby="inventory-category-dialog-title">
    <header><div><p className="eyebrow">库存管理</p><h2 id="inventory-category-dialog-title">{item ? "编辑类别" : "新增类别"}</h2></div><button type="button" className="icon-button" title="关闭" onClick={onClose}><X size={18} aria-hidden="true" /></button></header>
    <form onSubmit={submit}><div className="form-grid"><Field name="name" label="类别名称" required defaultValue={item?.name} /><Field name="code" label="类别编码" required defaultValue={item?.code} /><label className="form-field"><span>类别类型</span><select name="category_type" defaultValue={categoryTypeCode(item?.category_type)}>{categoryTypes.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label><label className="form-field"><span>上级类别</span><select name="parent_id" defaultValue={item?.parent_id || ""}><option value="">顶级类别</option>{categories.filter((category) => category.id !== item?.id).map((category) => <option key={category.id} value={category.id}>{category.code} - {category.name}</option>)}</select></label><Field name="sort" label="排序" type="number" defaultValue={String(item?.sort ?? 0)} /><label className="form-field"><span>状态</span><select name="status" defaultValue={String(item?.status ?? 1)}><option value="1">启用</option><option value="0">禁用</option></select></label></div><label className="form-field"><span>类别描述</span><textarea name="description" rows={4} defaultValue={item?.description} /></label><footer><button type="button" className="secondary-command" onClick={onClose}>取消</button><button type="submit" className="primary-command" disabled={saving}>{saving ? "保存中..." : "保存"}</button></footer></form>
  </section></div>;
}

function Field({ name, label, required, defaultValue, type = "text" }: Readonly<{ name: string; label: string; required?: boolean; defaultValue?: string; type?: string }>) {
  return <label className="form-field"><span>{label}{required ? <b> *</b> : null}</span><input name={name} type={type} required={required} defaultValue={defaultValue} /></label>;
}

function categoryTypeCode(value = "material") {
  return categoryTypes.find(([, label]) => label === value)?.[0] ?? value;
}
