import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { CircleAlert, Pencil, Plus, RefreshCw, Trash2, X } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type Item = {
  id: number;
  name: string;
  code: string;
  category_id: number;
  category_name: string;
  specification: string;
  unit: string;
  weight: number;
  length: number;
  width: number;
  height: number;
  volume: number;
  qr_code: string;
  standard_cost: number;
  average_cost: number;
  latest_cost: number;
  retail_price: number;
  wholesale_price: number;
  min_stock: number;
  max_stock: number;
  reorder_point: number;
  safety_stock: number;
  shelf_life: number;
  barcode: string;
  image: string;
  description: string;
  status: number;
  status_display: string;
};

type Category = { id: number; name: string; code: string };
type Values = Record<string, string>;

export function InventoryItemsConsole() {
  const [items, setItems] = useState<Item[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [editing, setEditing] = useState<Item | null | undefined>(undefined);
  const [filters, setFilters] = useState({ code: "", name: "", category: "" });

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [itemResponse, categoryResponse] = await Promise.all([
        api<LegacyResponse<Item[]>>("/inventory/api/item/"),
        api<LegacyResponse<Category[]>>("/inventory/api/category/"),
      ]);
      if (itemResponse.code !== 0) throw new Error(itemResponse.msg ?? "物料数据加载失败");
      if (categoryResponse.code !== 0) throw new Error(categoryResponse.msg ?? "物料分类加载失败");
      setItems(itemResponse.data ?? []);
      setCategories(categoryResponse.data ?? []);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "物料数据加载失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const visibleItems = useMemo(() => items.filter((item) => (
    (!filters.code || item.code.toLowerCase().includes(filters.code.toLowerCase()))
    && (!filters.name || item.name.toLowerCase().includes(filters.name.toLowerCase()))
    && (!filters.category || String(item.category_id) === filters.category)
  )), [filters, items]);

  function message(text: string) {
    setNotice(text);
    window.setTimeout(() => setNotice(""), 2600);
  }

  async function save(values: Values) {
    setError("");
    const payload = {
      name: values.name.trim(), code: values.code.trim(), category_id: Number(values.category_id || 0),
      specification: values.specification.trim(), unit: values.unit.trim(), weight: numberValue(values.weight), length: numberValue(values.length),
      width: numberValue(values.width), height: numberValue(values.height), volume: numberValue(values.volume), qr_code: values.qr_code.trim(),
      standard_cost: numberValue(values.standard_cost), average_cost: numberValue(values.average_cost), latest_cost: numberValue(values.latest_cost), retail_price: numberValue(values.retail_price), wholesale_price: numberValue(values.wholesale_price),
      min_stock: numberValue(values.min_stock), max_stock: numberValue(values.max_stock), reorder_point: numberValue(values.reorder_point),
      safety_stock: numberValue(values.safety_stock), shelf_life: numberValue(values.shelf_life), barcode: values.barcode.trim(),
      image: values.image.trim(), description: values.description.trim(), status: Number(values.status),
    };
    try {
      const path = editing ? `/inventory/api/item/${editing.id}/` : "/inventory/api/item/";
      const response = await api<LegacyResponse<{ id: number }>>(path, { method: editing ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      if (response.code !== 0) throw new Error(response.msg ?? "保存失败");
      message(response.msg ?? "保存成功");
      setEditing(undefined);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "保存失败");
    }
  }

  async function remove(item: Item) {
    if (!window.confirm(`确定删除物料“${item.name}”吗？`)) return;
    setError("");
    try {
      const response = await api<LegacyResponse<unknown>>(`/inventory/api/item/${item.id}/`, { method: "DELETE" });
      if (response.code !== 0) throw new Error(response.msg ?? "删除失败");
      message(response.msg ?? "删除成功");
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "删除失败");
    }
  }

  return <div className="resource-page">
    <div className="resource-heading"><div><p className="eyebrow">库存管理</p><h1 className="page-title">物料管理</h1><span className="resource-count">当前 {visibleItems.length} 条</span></div><button type="button" className="primary-command" onClick={() => setEditing(null)}><Plus size={16} aria-hidden="true" />新增物料</button></div>
    <div className="enterprise-toolbar"><label><span className="sr-only">物料编码</span><input value={filters.code} placeholder="物料编码" onChange={(event) => setFilters((value) => ({ ...value, code: event.target.value }))} /></label><label><span className="sr-only">物料名称</span><input value={filters.name} placeholder="物料名称" onChange={(event) => setFilters((value) => ({ ...value, name: event.target.value }))} /></label><label><span className="sr-only">物料分类筛选</span><select value={filters.category} onChange={(event) => setFilters((value) => ({ ...value, category: event.target.value }))}><option value="">全部分类</option>{categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}</select></label><button type="button" className="icon-button" title="刷新列表" onClick={() => void load()} disabled={loading}><RefreshCw size={17} aria-hidden="true" /></button></div>
    {notice ? <div className="notice" role="status">{notice}</div> : null}
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} aria-hidden="true" /><span>{error}</span><button type="button" onClick={() => void load()}>重试</button></div> : null}
    <div className="data-frame enterprise-table"><table><thead><tr><th>编码</th><th>物料</th><th>分类</th><th>规格型号</th><th>单位</th><th>标准成本</th><th>零售价格</th><th>最低库存</th><th>最高库存</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>{visibleItems.length ? visibleItems.map((item) => <tr key={item.id}><td>{item.code}</td><td><strong>{item.name}</strong><small>{item.description || "未填写描述"}</small></td><td>{item.category_name || "未分类"}</td><td>{item.specification || "-"}</td><td>{item.unit}</td><td>{currency(item.standard_cost)}</td><td>{currency(item.retail_price)}</td><td>{item.min_stock}</td><td>{item.max_stock}</td><td><StatusBadge status={item.status} label={item.status_display} /></td><td className="table-actions"><button type="button" className="table-icon" title="编辑物料" aria-label="编辑物料" onClick={() => setEditing(item)}><Pencil size={15} aria-hidden="true" /></button><button type="button" className="table-icon danger" title="删除物料" aria-label="删除物料" onClick={() => void remove(item)}><Trash2 size={15} aria-hidden="true" /></button></td></tr>) : <tr><td className="empty-cell" colSpan={11}>{loading ? "正在加载..." : "暂无物料"}</td></tr>}</tbody></table></div>
    {editing !== undefined ? <ItemDialog item={editing} categories={categories} onClose={() => setEditing(undefined)} onSave={save} /> : null}
  </div>;
}

function ItemDialog({ item, categories, onClose, onSave }: Readonly<{ item: Item | null; categories: Category[]; onClose: () => void; onSave: (values: Values) => Promise<void> }>) {
  const [saving, setSaving] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    try { await onSave(Object.fromEntries(new FormData(event.currentTarget).entries()) as Values); } finally { setSaving(false); }
  }
  return <div className="modal-backdrop" role="presentation"><section className="form-dialog enterprise-dialog" role="dialog" aria-modal="true" aria-labelledby="inventory-item-dialog-title"><header><div><p className="eyebrow">库存管理</p><h2 id="inventory-item-dialog-title">{item ? "编辑物料" : "新增物料"}</h2></div><button type="button" className="icon-button" title="关闭" onClick={onClose}><X size={18} aria-hidden="true" /></button></header><form onSubmit={submit}><div className="form-grid"><Field name="code" label="物料编码" required defaultValue={item?.code} /><Field name="name" label="物料名称" required defaultValue={item?.name} /><label className="form-field"><span>物料分类</span><select name="category_id" defaultValue={String(item?.category_id ?? "")}><option value="">请选择分类</option>{categories.map((category) => <option key={category.id} value={category.id}>{category.code} - {category.name}</option>)}</select></label><Field name="specification" label="规格型号" defaultValue={item?.specification} /><Field name="unit" label="计量单位" required defaultValue={item?.unit} /><Field name="weight" label="重量" type="number" step="0.0001" defaultValue={numberString(item?.weight)} /><Field name="length" label="长度" type="number" step="0.01" defaultValue={numberString(item?.length)} /><Field name="width" label="宽度" type="number" step="0.01" defaultValue={numberString(item?.width)} /><Field name="height" label="高度" type="number" step="0.01" defaultValue={numberString(item?.height)} /><Field name="volume" label="体积" type="number" step="0.000001" defaultValue={numberString(item?.volume)} /><Field name="qr_code" label="二维码" defaultValue={item?.qr_code} /><Field name="standard_cost" label="标准成本" type="number" step="0.01" defaultValue={numberString(item?.standard_cost)} /><Field name="average_cost" label="平均成本" type="number" step="0.01" defaultValue={numberString(item?.average_cost)} /><Field name="latest_cost" label="最近成本" type="number" step="0.01" defaultValue={numberString(item?.latest_cost)} /><Field name="retail_price" label="零售价格" type="number" step="0.01" defaultValue={numberString(item?.retail_price)} /><Field name="wholesale_price" label="批发价格" type="number" step="0.01" defaultValue={numberString(item?.wholesale_price)} /><Field name="shelf_life" label="保质期(天)" type="number" defaultValue={numberString(item?.shelf_life)} /><Field name="min_stock" label="最低库存" type="number" step="0.01" defaultValue={numberString(item?.min_stock)} /><Field name="max_stock" label="最高库存" type="number" step="0.01" defaultValue={numberString(item?.max_stock)} /><Field name="safety_stock" label="安全库存" type="number" step="0.01" defaultValue={numberString(item?.safety_stock)} /><Field name="reorder_point" label="再订货点" type="number" step="0.01" defaultValue={numberString(item?.reorder_point)} /><Field name="barcode" label="条形码" defaultValue={item?.barcode} /><Field name="image" label="物料图片" defaultValue={item?.image} /><label className="form-field"><span>状态</span><select name="status" defaultValue={String(item?.status ?? 1)}><option value="1">启用</option><option value="0">禁用</option></select></label></div><label className="form-field"><span>物料描述</span><textarea name="description" rows={4} defaultValue={item?.description} /></label><footer><button type="button" className="secondary-command" onClick={onClose}>取消</button><button type="submit" className="primary-command" disabled={saving}>{saving ? "保存中..." : "保存"}</button></footer></form></section></div>;
}

function Field({ name, label, required, defaultValue, type = "text", step }: Readonly<{ name: string; label: string; required?: boolean; defaultValue?: string; type?: string; step?: string }>) {
  return <label className="form-field"><span>{label}{required ? <b aria-hidden="true"> *</b> : null}</span><input name={name} type={type} step={step} required={required} defaultValue={defaultValue} /></label>;
}

function StatusBadge({ status, label }: { status: number; label: string }) {
  return <span className={`status-badge ${status === 1 ? "is-active" : "is-inactive"}`}>{label || (status === 1 ? "启用" : "禁用")}</span>;
}

function numberValue(value: string) { return Number(value || 0); }
function numberString(value: number | undefined) { return String(value ?? 0); }
function currency(value: number) { return Number(value || 0).toFixed(2); }
