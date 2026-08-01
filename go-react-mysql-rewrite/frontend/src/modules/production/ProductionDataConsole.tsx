import { useEffect, useState } from "react";
import { Copy, Pencil, Plus, Trash2 } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type Collection = {
  id: number;
  task_id: number;
  task_code: string;
  equipment_id: number;
  equipment_name: string;
  parameter_name: string;
  parameter_value: number;
  unit: string;
  standard_min: number | null;
  standard_max: number | null;
  is_normal: boolean;
  collect_time: string;
};
type SOP = {
  id: number;
  name: string;
  code: string;
  procedure_id: number;
  procedure_name: string;
  version: string;
  content: string;
  safety_requirements: string;
  quality_standards: string;
  tools_required: string;
  file_path: string;
  status: boolean;
};
type CollectionForm = Omit<
  Collection,
  "id" | "task_code" | "equipment_name" | "is_normal"
>;
type SOPForm = Omit<SOP, "id" | "procedure_name">;
const blankCollection = (): CollectionForm => ({
  task_id: 0,
  equipment_id: 0,
  parameter_name: "",
  parameter_value: 0,
  unit: "",
  standard_min: null,
  standard_max: null,
  collect_time: "",
});
const blankSOP = (): SOPForm => ({
  name: "",
  code: "",
  procedure_id: 0,
  version: "1.0",
  content: "",
  safety_requirements: "",
  quality_standards: "",
  tools_required: "",
  file_path: "",
  status: true,
});

export function ProductionDataConsole() {
  const [collections, setCollections] = useState<Collection[]>([]);
  const [sops, setSOPs] = useState<SOP[]>([]);
  const [collection, setCollection] = useState<CollectionForm>(blankCollection);
  const [sop, setSOP] = useState<SOPForm>(blankSOP);
  const [editCollection, setEditCollection] = useState<number | null>(null);
  const [editSOP, setEditSOP] = useState<number | null>(null);
  const [dialog, setDialog] = useState<"collection" | "sop" | null>(null);
  const [error, setError] = useState("");
  const load = async () => {
    try {
      const [dataResponse, sopResponse] = await Promise.all([
        api<LegacyResponse<Collection[]>>("/production/api/data/"),
        api<LegacyResponse<SOP[]>>("/production/api/sop/"),
      ]);
      if (dataResponse.code !== 0 || sopResponse.code !== 0) throw new Error();
      setCollections(dataResponse.data ?? []);
      setSOPs(sopResponse.data ?? []);
      setError("");
    } catch {
      setError("生产基础数据加载失败");
    }
  };
  useEffect(() => {
    void load();
  }, []);
  const saveCollection = async () => {
    if (
      collection.task_id <= 0 ||
      collection.equipment_id <= 0 ||
      !collection.parameter_name.trim() ||
      !collection.unit.trim() ||
      (collection.standard_min !== null &&
        collection.standard_max !== null &&
        collection.standard_min > collection.standard_max)
    ) {
      setError("请填写任务、设备、参数名称、单位及有效标准范围");
      return;
    }
    try {
      const response = await api<LegacyResponse<unknown>>(
        editCollection
          ? `/production/api/data/${editCollection}/`
          : "/production/api/data/",
        {
          method: editCollection ? "PUT" : "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            ...collection,
            parameter_name: collection.parameter_name.trim(),
            unit: collection.unit.trim(),
          }),
        },
      );
      if (response.code !== 0) throw new Error();
      setDialog(null);
      await load();
    } catch {
      setError("数据采集保存失败");
    }
  };
  const saveSOP = async () => {
    if (
      !sop.name.trim() ||
      !sop.code.trim() ||
      sop.procedure_id <= 0 ||
      !sop.content.trim()
    ) {
      setError("请填写 SOP 名称、编号、关联工序及内容");
      return;
    }
    try {
      const response = await api<LegacyResponse<unknown>>(
        editSOP ? `/production/api/sop/${editSOP}/` : "/production/api/sop/",
        {
          method: editSOP ? "PUT" : "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            ...sop,
            name: sop.name.trim(),
            code: sop.code.trim(),
            content: sop.content.trim(),
          }),
        },
      );
      if (response.code !== 0) throw new Error();
      setDialog(null);
      await load();
    } catch {
      setError("SOP 保存失败");
    }
  };
  const remove = async (type: "data" | "sop", id: number) => {
    try {
      const response = await api<LegacyResponse<null>>(
        `/production/api/${type}/${id}/`,
        { method: "DELETE" },
      );
      if (response.code !== 0) throw new Error();
      await load();
    } catch {
      setError(type === "data" ? "数据采集删除失败" : "SOP 删除失败");
    }
  };
  const copy = async (id: number) => {
    try {
      const response = await api<LegacyResponse<unknown>>(
        `/production/api/sop/${id}/copy/`,
        { method: "POST" },
      );
      if (response.code !== 0) throw new Error();
      await load();
    } catch {
      setError("SOP 复制失败");
    }
  };
  const beginCollection = (item?: Collection) => {
    setEditCollection(item?.id ?? null);
    setCollection(
      item
        ? {
            task_id: item.task_id,
            equipment_id: item.equipment_id,
            parameter_name: item.parameter_name,
            parameter_value: item.parameter_value,
            unit: item.unit,
            standard_min: item.standard_min,
            standard_max: item.standard_max,
            collect_time: item.collect_time?.slice(0, 16) ?? "",
          }
        : blankCollection(),
    );
    setDialog("collection");
  };
  const beginSOP = (item?: SOP) => {
    setEditSOP(item?.id ?? null);
    setSOP(
      item
        ? {
            name: item.name,
            code: item.code,
            procedure_id: item.procedure_id,
            version: item.version,
            content: item.content,
            safety_requirements: item.safety_requirements,
            quality_standards: item.quality_standards,
            tools_required: item.tools_required,
            file_path: item.file_path,
            status: item.status,
          }
        : blankSOP(),
    );
    setDialog("sop");
  };
  return (
    <div className="resource-page">
      <div className="resource-heading">
        <div>
          <p className="eyebrow">生产基础数据</p>
          <h1 className="page-title">数据采集与 SOP</h1>
        </div>
      </div>
      {error ? (
        <div className="error-state" role="alert">
          {error}
        </div>
      ) : null}
      <section className="section-block">
        <header className="resource-heading">
          <h2>数据采集记录</h2>
          <button
            type="button"
            className="primary-command"
            onClick={() => beginCollection()}
          >
            <Plus size={16} />
            新建采集
          </button>
        </header>
        <div className="data-frame">
          <table>
            <thead>
              <tr>
                <th>任务</th>
                <th>设备</th>
                <th>参数</th>
                <th>数值</th>
                <th>标准范围</th>
                <th>状态</th>
                <th aria-label="操作" />
              </tr>
            </thead>
            <tbody>
              {collections.length ? (
                collections.map((item) => (
                  <tr key={item.id}>
                    <td>{item.task_code || item.task_id}</td>
                    <td>{item.equipment_name || item.equipment_id}</td>
                    <td>{item.parameter_name}</td>
                    <td>
                      {item.parameter_value} {item.unit}
                    </td>
                    <td>
                      {item.standard_min ?? "-"} ~ {item.standard_max ?? "-"}
                    </td>
                    <td>{item.is_normal ? "正常" : "异常"}</td>
                    <td>
                      <Icon
                        title="编辑采集"
                        onClick={() => beginCollection(item)}
                        icon={<Pencil size={16} />}
                      />
                      <Icon
                        title="删除采集"
                        onClick={() => void remove("data", item.id)}
                        icon={<Trash2 size={16} />}
                      />
                    </td>
                  </tr>
                ))
              ) : (
                <Empty cols={7} text="暂无数据采集记录" />
              )}
            </tbody>
          </table>
        </div>
      </section>
      <section className="section-block">
        <header className="resource-heading">
          <h2>SOP 管理</h2>
          <button
            type="button"
            className="primary-command"
            onClick={() => beginSOP()}
          >
            <Plus size={16} />
            新建 SOP
          </button>
        </header>
        <div className="data-frame">
          <table>
            <thead>
              <tr>
                <th>SOP 编号</th>
                <th>名称</th>
                <th>关联工序</th>
                <th>版本</th>
                <th>状态</th>
                <th aria-label="操作" />
              </tr>
            </thead>
            <tbody>
              {sops.length ? (
                sops.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.code}</strong>
                    </td>
                    <td>{item.name}</td>
                    <td>{item.procedure_name || item.procedure_id}</td>
                    <td>{item.version}</td>
                    <td>{item.status ? "启用" : "停用"}</td>
                    <td>
                      <Icon
                        title="复制 SOP"
                        onClick={() => void copy(item.id)}
                        icon={<Copy size={16} />}
                      />
                      <Icon
                        title="编辑 SOP"
                        onClick={() => beginSOP(item)}
                        icon={<Pencil size={16} />}
                      />
                      <Icon
                        title="删除 SOP"
                        onClick={() => void remove("sop", item.id)}
                        icon={<Trash2 size={16} />}
                      />
                    </td>
                  </tr>
                ))
              ) : (
                <Empty cols={6} text="暂无 SOP" />
              )}
            </tbody>
          </table>
        </div>
      </section>
      {dialog === "collection" ? (
        <section
          className="form-dialog"
          role="dialog"
          aria-label="数据采集表单"
        >
          <header>
            <h2>{editCollection ? "编辑数据采集" : "新建数据采集"}</h2>
          </header>
          <div className="form-grid">
            <NumberField
              label="任务 ID"
              value={collection.task_id}
              onChange={(value) =>
                setCollection({ ...collection, task_id: value === "" ? 0 : value })
              }
            />
            <NumberField
              label="设备 ID"
              value={collection.equipment_id}
              onChange={(value) =>
                setCollection({ ...collection, equipment_id: value === "" ? 0 : value })
              }
            />
            <Text
              label="参数名称"
              value={collection.parameter_name}
              onChange={(value) =>
                setCollection({ ...collection, parameter_name: value })
              }
            />
            <NumberField
              label="参数值"
              value={collection.parameter_value}
              onChange={(value) =>
                setCollection({ ...collection, parameter_value: value === "" ? 0 : value })
              }
            />
            <Text
              label="单位"
              value={collection.unit}
              onChange={(value) =>
                setCollection({ ...collection, unit: value })
              }
            />
            <NumberField
              label="标准下限"
              value={collection.standard_min ?? ""}
              onChange={(value) =>
                setCollection({
                  ...collection,
                  standard_min: value === "" ? null : value,
                })
              }
            />
            <NumberField
              label="标准上限"
              value={collection.standard_max ?? ""}
              onChange={(value) =>
                setCollection({
                  ...collection,
                  standard_max: value === "" ? null : value,
                })
              }
            />
            <label className="form-field">
              <span>采集时间</span>
              <input
                aria-label="采集时间"
                type="datetime-local"
                value={collection.collect_time}
                onChange={(event) =>
                  setCollection({
                    ...collection,
                    collect_time: event.target.value,
                  })
                }
              />
            </label>
          </div>
          <Footer
            onCancel={() => setDialog(null)}
            onSave={() => void saveCollection()}
          />
        </section>
      ) : null}
      {dialog === "sop" ? (
        <section className="form-dialog" role="dialog" aria-label="SOP 表单">
          <header>
            <h2>{editSOP ? "编辑 SOP" : "新建 SOP"}</h2>
          </header>
          <div className="form-grid">
            <Text
              label="SOP 名称"
              value={sop.name}
              onChange={(value) => setSOP({ ...sop, name: value })}
            />
            <Text
              label="SOP 编号"
              value={sop.code}
              onChange={(value) => setSOP({ ...sop, code: value })}
            />
            <NumberField
              label="工序 ID"
              value={sop.procedure_id}
              onChange={(value) => setSOP({ ...sop, procedure_id: value === "" ? 0 : value })}
            />
            <Text
              label="版本号"
              value={sop.version}
              onChange={(value) => setSOP({ ...sop, version: value })}
            />
            <Text
              label="附件路径"
              value={sop.file_path}
              onChange={(value) => setSOP({ ...sop, file_path: value })}
            />
            <label className="form-field">
              <span>SOP 内容</span>
              <textarea
                aria-label="SOP 内容"
                value={sop.content}
                onChange={(event) =>
                  setSOP({ ...sop, content: event.target.value })
                }
              />
            </label>
            <label className="form-field">
              <span>安全要求</span>
              <textarea
                aria-label="安全要求"
                value={sop.safety_requirements}
                onChange={(event) =>
                  setSOP({ ...sop, safety_requirements: event.target.value })
                }
              />
            </label>
            <label className="form-field">
              <span>质量标准</span>
              <textarea
                aria-label="质量标准"
                value={sop.quality_standards}
                onChange={(event) =>
                  setSOP({ ...sop, quality_standards: event.target.value })
                }
              />
            </label>
            <label className="form-field">
              <span>所需工具</span>
              <textarea
                aria-label="所需工具"
                value={sop.tools_required}
                onChange={(event) =>
                  setSOP({ ...sop, tools_required: event.target.value })
                }
              />
            </label>
            <label className="form-field">
              <span>启用状态</span>
              <input
                aria-label="启用状态"
                type="checkbox"
                checked={sop.status}
                onChange={(event) =>
                  setSOP({ ...sop, status: event.target.checked })
                }
              />
            </label>
          </div>
          <Footer
            onCancel={() => setDialog(null)}
            onSave={() => void saveSOP()}
          />
        </section>
      ) : null}
    </div>
  );
}
function Empty({ cols, text }: { cols: number; text: string }) {
  return (
    <tr>
      <td className="empty-cell" colSpan={cols}>
        {text}
      </td>
    </tr>
  );
}
function Icon({
  title,
  onClick,
  icon,
}: {
  title: string;
  onClick: () => void;
  icon: React.ReactNode;
}) {
  return (
    <button
      type="button"
      className="table-icon"
      aria-label={title}
      title={title}
      onClick={onClick}
    >
      {icon}
    </button>
  );
}
function Text({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="form-field">
      <span>{label}</span>
      <input
        aria-label={label}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  );
}
function NumberField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: number | string;
  onChange: (value: number | "") => void;
}) {
  return (
    <label className="form-field">
      <span>{label}</span>
      <input
        aria-label={label}
        type="number"
        value={value}
        onChange={(event) =>
          onChange(
            event.target.value === ""
              ? ""
              : globalThis.Number(event.target.value),
          )
        }
      />
    </label>
  );
}
function Footer({
  onCancel,
  onSave,
}: {
  onCancel: () => void;
  onSave: () => void;
}) {
  return (
    <footer>
      <button type="button" className="secondary-command" onClick={onCancel}>
        取消
      </button>
      <button type="button" className="primary-command" onClick={onSave}>
        保存
      </button>
    </footer>
  );
}
