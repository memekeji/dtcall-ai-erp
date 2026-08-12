import { useCallback, useEffect, useState } from "react";
import { CircleAlert, File, Folder, FolderPlus, MoveRight, Pencil, RefreshCw, RotateCcw, Star, Trash2, Upload, X } from "lucide-react";
import { api, formPost, type LegacyResponse } from "../../shared/api/client";

type FolderItem = { id: number; name: string; parent_id: number | null; updated_at: string };
type FileItem = { id: number; name: string; file_type: string; file_size: number; updated_at: string };
type DiskItem = FileItem | FolderItem;
type Listing = { folders: FolderItem[]; files: FileItem[] };
type View = "files" | "starred" | "recycle";

export function DiskConsole() {
  const [data, setData] = useState<Listing>({ folders: [], files: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [creating, setCreating] = useState(false);
  const [moving, setMoving] = useState<DiskItem | null>(null);
  const [renaming, setRenaming] = useState<DiskItem | null>(null);
  const [view, setView] = useState<View>("files");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const path = view === "files" ? "/disk/personal/data/" : view === "starred" ? "/disk/starred/" : "/disk/recycle/";
      const response = await api<LegacyResponse<Listing | { starred_files: FileItem[] } | { deleted_folders: FolderItem[]; deleted_files: FileItem[] }>>(path);
      if (response.code !== 0) throw new Error(response.msg ?? "文件加载失败");
      const payload = response.data;
      if (view === "starred") setData({ folders: [], files: (payload as { starred_files?: FileItem[] })?.starred_files ?? [] });
      else if (view === "recycle") setData({ folders: (payload as { deleted_folders?: FolderItem[] })?.deleted_folders ?? [], files: (payload as { deleted_files?: FileItem[] })?.deleted_files ?? [] });
      else setData((payload as Listing) ?? { folders: [], files: [] });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "文件加载失败");
    } finally {
      setLoading(false);
    }
  }, [view]);
  useEffect(() => { void load(); }, [load]);

  async function create(values: Record<string, string>) {
    try {
      const response = await formPost("/disk/folder/create/", values);
      if (response.code !== 0) throw new Error(response.msg);
      setNotice(response.msg ?? "文件夹创建成功");
      setCreating(false);
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "创建失败"); }
  }
  async function remove(kind: "file" | "folder", id: number) {
    if (!window.confirm("确定删除此项目？")) return;
    const response = await api<LegacyResponse<unknown>>(`/disk/${kind}/delete/${id}/`, { method: "POST" });
    if (response.code === 0) { setNotice(response.msg ?? "删除成功"); await load(); } else setError(response.msg ?? "删除失败");
  }
  async function move(target: string) {
    if (!moving) return;
    const kind = isFile(moving) ? "file" : "folder";
    const response = await formPost(`/disk/${kind}/move/${moving.id}/`, { target_folder_id: target });
    if (response.code === 0) { setNotice(response.msg ?? "移动成功"); setMoving(null); await load(); } else setError(response.msg ?? "移动失败");
  }
  async function rename(name: string) {
    if (!renaming) return;
    const kind = isFile(renaming) ? "file" : "folder";
    const response = await formPost(`/disk/${kind}/rename/${renaming.id}/`, { name });
    if (response.code === 0) { setNotice(response.msg ?? "重命名成功"); setRenaming(null); await load(); } else setError(response.msg ?? "重命名失败");
  }
  async function upload(file: File | undefined) {
    if (!file) return;
    const form = new FormData(); form.set("file", file);
    const response = await api<LegacyResponse<unknown>>("/disk/upload/", { method: "POST", body: form });
    if (response.code === 0) { setNotice(response.msg ?? "文件上传成功"); await load(); } else setError(response.msg ?? "上传失败");
  }
  async function restore(kind: "file" | "folder", id: number) {
    try { const response = await api<LegacyResponse<unknown>>(`/disk/${kind}/restore/${id}/`, { method: "POST" }); if (response.code !== 0) throw new Error(response.msg ?? "恢复失败"); setNotice(response.msg ?? "恢复成功"); await load(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "恢复失败"); }
  }
  async function star(id: number) {
    try { const response = await api<LegacyResponse<unknown>>(`/disk/file/star/${id}/`, { method: "POST" }); if (response.code !== 0) throw new Error(response.msg ?? "收藏失败"); setNotice(response.msg ?? "收藏成功"); await load(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "收藏失败"); }
  }

  const items = [...data.folders, ...data.files];
  return <div className="resource-page">
    <div className="resource-heading"><div><p className="eyebrow">文件管理</p><h1 className="page-title">个人网盘</h1></div><div className="table-actions">
      <button type="button" className="primary-command" onClick={() => setCreating(true)}><FolderPlus size={16} />新建文件夹</button>
      <label className="icon-button" title="上传文件"><Upload size={17} /><input aria-label="上传文件" hidden type="file" onChange={(event) => void upload(event.target.files?.[0])} /></label>
      <button type="button" className="icon-button" aria-label="刷新列表" title="刷新列表" onClick={() => void load()}><RefreshCw size={17} /></button>
    </div></div>
    <div className="tool-row" role="tablist" aria-label="网盘视图"><button type="button" role="tab" aria-selected={view === "files"} className={view === "files" ? "primary-command" : "secondary-command"} onClick={() => setView("files")}>文件</button><button type="button" role="tab" aria-selected={view === "starred"} className={view === "starred" ? "primary-command" : "secondary-command"} onClick={() => setView("starred")}><Star size={15} />收藏</button><button type="button" role="tab" aria-selected={view === "recycle"} className={view === "recycle" ? "primary-command" : "secondary-command"} onClick={() => setView("recycle")}><Trash2 size={15} />回收站</button></div>
    {notice ? <div className="notice" role="status">{notice}</div> : null}
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} /><span>{error}</span></div> : null}
    <div className="data-frame"><table><thead><tr><th>名称</th><th>类型</th><th>大小</th><th>更新时间</th><th aria-label="操作" /></tr></thead><tbody>
      {items.length ? items.map((item) => <DiskRow key={`${isFile(item) ? "f" : "d"}-${item.id}`} item={item} recycle={view === "recycle"} onMove={setMoving} onRename={setRenaming} onDelete={remove} onRestore={restore} onStar={star} />) : <tr><td colSpan={5} className="empty-cell">{loading ? "正在加载..." : view === "recycle" ? "回收站为空" : "暂无文件"}</td></tr>}
    </tbody></table></div>
    {creating ? <FolderDialog onClose={() => setCreating(false)} onSave={create} /> : null}
    {moving ? <MoveDialog folders={data.folders} onClose={() => setMoving(null)} onSave={move} /> : null}
    {renaming ? <RenameDialog item={renaming} onClose={() => setRenaming(null)} onSave={rename} /> : null}
  </div>;
}

function DiskRow({ item, recycle, onMove, onRename, onDelete, onRestore, onStar }: { item: DiskItem; recycle: boolean; onMove: (item: DiskItem) => void; onRename: (item: DiskItem) => void; onDelete: (kind: "file" | "folder", id: number) => void; onRestore: (kind: "file" | "folder", id: number) => void; onStar: (id: number) => void }) {
  const file = isFile(item);
  return <tr><td><strong>{file ? <File size={16} /> : <Folder size={16} />} {item.name}</strong></td><td>{file ? item.file_type : "文件夹"}</td><td>{file ? formatSize(item.file_size) : "-"}</td><td>{item.updated_at || "-"}</td><td className="table-actions">
    {recycle ? <button type="button" className="table-icon" title="恢复" aria-label={`恢复${item.name}`} onClick={() => void onRestore(file ? "file" : "folder", item.id)}><RotateCcw size={15} /></button> : <><button type="button" className="table-icon" title="重命名" aria-label={`重命名${item.name}`} onClick={() => onRename(item)}><Pencil size={15} /></button><button type="button" className="table-icon" title="移动" aria-label={`移动${item.name}`} onClick={() => onMove(item)}><MoveRight size={15} /></button>{file ? <button type="button" className="table-icon" title="收藏" aria-label={`收藏${item.name}`} onClick={() => void onStar(item.id)}><Star size={15} /></button> : null}<button type="button" className="table-icon danger" title="删除" aria-label={`删除${item.name}`} onClick={() => void onDelete(file ? "file" : "folder", item.id)}><Trash2 size={15} /></button></>}
  </td></tr>;
}

function FolderDialog({ onClose, onSave }: { onClose: () => void; onSave: (values: Record<string, string>) => Promise<void> }) {
  const [name, setName] = useState("");
  return <Dialog title="新建文件夹" onClose={onClose}><label className="form-field"><span>文件夹名称</span><input aria-label="文件夹名称" value={name} onChange={(event) => setName(event.target.value)} /></label><footer><button className="secondary-command" type="button" onClick={onClose}>取消</button><button className="primary-command" type="button" onClick={() => void onSave({ name })}>创建</button></footer></Dialog>;
}
function MoveDialog({ folders, onClose, onSave }: { folders: FolderItem[]; onClose: () => void; onSave: (value: string) => Promise<void> }) {
  const [value, setValue] = useState("");
  return <Dialog title="移动到文件夹" onClose={onClose}><select aria-label="目标文件夹" value={value} onChange={(event) => setValue(event.target.value)}><option value="">根目录</option>{folders.map((folder) => <option key={folder.id} value={folder.id}>{folder.name}</option>)}</select><footer><button className="secondary-command" type="button" onClick={onClose}>取消</button><button className="primary-command" type="button" onClick={() => void onSave(value)}>移动</button></footer></Dialog>;
}
function RenameDialog({ item, onClose, onSave }: { item: DiskItem; onClose: () => void; onSave: (value: string) => Promise<void> }) {
  const [name, setName] = useState(item.name);
  return <Dialog title="重命名" onClose={onClose}><label className="form-field"><span>新名称</span><input aria-label="新名称" value={name} onChange={(event) => setName(event.target.value)} /></label><footer><button className="secondary-command" type="button" onClick={onClose}>取消</button><button className="primary-command" type="button" onClick={() => void onSave(name)}>保存</button></footer></Dialog>;
}
function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) { return <div className="modal-backdrop"><section className="form-dialog" role="dialog" aria-modal="true"><header><h2>{title}</h2><button className="icon-button" type="button" title="关闭" onClick={onClose}><X size={18} /></button></header>{children}</section></div>; }
function isFile(item: DiskItem): item is FileItem { return "file_type" in item; }
function formatSize(size: number) { return size < 1024 ? `${size} B` : `${(size / 1024).toFixed(1)} KB`; }
