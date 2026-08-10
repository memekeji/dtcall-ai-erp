import { useEffect, useState } from "react";
import { Copy, Pencil, Plus, Trash2 } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type BOMItem = {
  id?: number;
  material_name: string;
  material_code: string;
  specification: string;
  unit: string;
  quantity: number;
  unit_cost: number;
  supplier: string;
  remark: string;
};
type BOM = {
  id: number;
  name: string;
  code: string;
  product_id: number;
  version: string;
  description: string;
  status: number;
  items: BOMItem[];
};
type BOMForm = Omit<BOM, "id">;

const blankItem = (): BOMItem => ({ material_name: "", material_code: "", specification: "", unit: "", quantity: 1, unit_cost: 0, supplier: "", remark: "" });
const blankForm = (): BOMForm => ({ name: "", code: "", product_id: 0, version: "1.0", description: "", status: 1, items: [blankItem()] });

export function ProductionBOMsConsole() {
  const [items, setItems] = useState<BOM[]>([]);
  const [form, setForm] = useState<BOMForm>(blankForm);
  const [editID, setEditID] = useState<number | null>(null);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");

  const load = async () => {
    try {
      const response = await api<LegacyResponse<BOM[]>>("/production/api/bom/");
      if (response.code !== 0) throw new Error(response.msg);
      setItems(response.data ?? []);
      setError("");
    } catch {
      setError("BOM 数据加载失败");
    }
  };

  useEffect(() => { void load(); }, []);

  const begin = (bom?: BOM) => {
    setEditID(bom?.id ?? null);
    setForm(bom ? {
      name: bom.name,
      code: bom.code,
      product_id: bom.product_id ?? 0,
      version: bom.version || "1.0",
      description: bom.description ?? "",
      status: bom.status,
      items: bom.items?.length ? bom.items.map(({ id: _id, ...item }) => ({
        ...blankItem(),
        ...item,
        material_name: item.material_name ?? "",
        material_code: item.material_code ?? "",
        specification: item.specification ?? "",
        unit: item.unit ?? "",
        quantity: item.quantity ?? 1,
        unit_cost: item.unit_cost ?? 0,
        supplier: item.supplier ?? "",
        remark: item.remark ?? "",
      })) : [blankItem()],
    } : blankForm());
    setOpen(true);
  };

  const updateItem = (index: number, key: keyof BOMItem, value: string | number) => {
    setForm((current) => ({ ...current, items: current.items.map((item, itemIndex) => itemIndex === index ? { ...item, [key]: value } : item) }));
  };

  const save = async () => {
    if (!form.name.trim() || !form.code.trim()) {
      setError("请填写 BOM 名称和编码");
      return;
    }
    if (!form.items.length || form.items.some((item) => !item.material_name.trim() || !item.material_code.trim() || !item.unit.trim() || item.quantity <= 0 || item.unit_cost < 0)) {
      setError("请完整填写物料名称、编码、单位、用量和单价");
      return;
    }
    try {
      const payload = {
        ...form,
        name: form.name.trim(),
        code: form.code.trim(),
        version: form.version.trim() || "1.0",
        description: form.description.trim(),
        items: form.items.map((item) => ({ ...item, material_name: item.material_name.trim(), material_code: item.material_code.trim(), specification: item.specification.trim(), unit: item.unit.trim(), supplier: item.supplier.trim(), remark: item.remark.trim() })),
      };
      const response = await api<LegacyResponse<unknown>>(editID ? `/production/api/bom/${editID}/` : "/production/api/bom/", {
        method: editID ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (response.code !== 0) throw new Error(response.msg);
      setOpen(false);
      await load();
    } catch {
      setError("BOM 保存失败");
    }
  };

  const remove = async (id: number) => {
    try {
      const response = await api<LegacyResponse<null>>(`/production/api/bom/${id}/`, { method: "DELETE" });
      if (response.code !== 0) throw new Error(response.msg);
      await load();
    } catch {
      setError("BOM 删除失败");
    }
  };
  const copy = async (id: number) => {
    try {
      const response = await api<LegacyResponse<{ id: number }>>(`/production/api/bom/${id}/copy/`, { method: "POST" });
      if (response.code !== 0) throw new Error(response.msg);
      await load();
    } catch {
      setError("BOM 复制失败");
    }
  };

  return <div className="resource-page">
    <div className="resource-heading"><div><p className="eyebrow">生产基础数据</p><h1 className="page-title">BOM 管理</h1></div><button type="button" className="primary-command" onClick={() => begin()}><Plus size={16} />新建 BOM</button></div>
    {error ? <div className="error-state" role="alert">{error}</div> : null}
    <div className="data-frame"><table><thead><tr><th>BOM 编码</th><th>BOM 名称</th><th>版本</th><th>关联产品 ID</th><th>物料数</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>{items.length ? items.map((bom) => <tr key={bom.id}><td><strong>{bom.code}</strong></td><td>{bom.name}</td><td>{bom.version || "1.0"}</td><td>{bom.product_id || "-"}</td><td>{bom.items?.length ?? 0}</td><td>{bom.status === 1 ? "启用" : "停用"}</td><td><button type="button" className="table-icon" aria-label="编辑 BOM" title="编辑 BOM" onClick={() => begin(bom)}><Pencil size={16} /></button><button type="button" className="table-icon" aria-label="复制 BOM" title="复制 BOM" onClick={() => void copy(bom.id)}><Copy size={16} /></button><button type="button" className="table-icon" aria-label="删除 BOM" title="删除 BOM" onClick={() => void remove(bom.id)}><Trash2 size={16} /></button></td></tr>) : <tr><td className="empty-cell" colSpan={7}>暂无 BOM</td></tr>}</tbody></table></div>
    {open ? <section className="form-dialog" role="dialog" aria-modal="true" aria-label="BOM 表单"><header><h2>{editID ? "编辑 BOM" : "新建 BOM"}</h2></header><div className="form-grid"><Field label="BOM 名称" value={form.name} onChange={(name) => setForm({ ...form, name })} /><Field label="BOM 编码" value={form.code} onChange={(code) => setForm({ ...form, code })} /><Field label="版本号" value={form.version} onChange={(version) => setForm({ ...form, version })} /><Field label="关联产品 ID" type="number" value={form.product_id || ""} onChange={(product_id) => setForm({ ...form, product_id: Number(product_id) })} /><label className="form-field"><span>状态</span><select aria-label="状态" value={form.status} onChange={(event) => setForm({ ...form, status: Number(event.target.value) })}><option value={1}>启用</option><option value={0}>停用</option></select></label><label className="form-field"><span>BOM 说明</span><textarea aria-label="BOM 说明" value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></label></div><section className="detail-editor" aria-label="物料明细"><header><h3>物料明细</h3><button type="button" className="secondary-command" onClick={() => setForm({ ...form, items: [...form.items, blankItem()] })}>新增物料</button></header>{form.items.map((item, index) => <div className="form-grid" key={index}><Field label="物料名称" value={item.material_name} onChange={(value) => updateItem(index, "material_name", value)} /><Field label="物料编码" value={item.material_code} onChange={(value) => updateItem(index, "material_code", value)} /><Field label="规格型号" value={item.specification} onChange={(value) => updateItem(index, "specification", value)} /><Field label="单位" value={item.unit} onChange={(value) => updateItem(index, "unit", value)} /><Field label="用量" type="number" value={item.quantity} onChange={(value) => updateItem(index, "quantity", Number(value))} /><Field label="单价" type="number" value={item.unit_cost} onChange={(value) => updateItem(index, "unit_cost", Number(value))} /><Field label="供应商" value={item.supplier} onChange={(value) => updateItem(index, "supplier", value)} /><label className="form-field"><span>物料备注</span><textarea aria-label="物料备注" value={item.remark} onChange={(event) => updateItem(index, "remark", event.target.value)} /></label>{form.items.length > 1 ? <button type="button" className="secondary-command" onClick={() => setForm({ ...form, items: form.items.filter((_, itemIndex) => itemIndex !== index) })}>删除物料</button> : null}</div>)}</section><footer><button type="button" className="secondary-command" onClick={() => setOpen(false)}>取消</button><button type="button" className="primary-command" onClick={() => void save()}>保存</button></footer></section> : null}
  </div>;
}

function Field({ label, value, onChange, type = "text" }: { label: string; value: string | number; onChange: (value: string) => void; type?: string }) {
  return <label className="form-field"><span>{label}</span><input aria-label={label} type={type} min={type === "number" ? "0" : undefined} value={value} onChange={(event) => onChange(event.target.value)} /></label>;
}
