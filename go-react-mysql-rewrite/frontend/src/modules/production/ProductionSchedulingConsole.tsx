import { useEffect, useState } from "react";
import { CalendarClock, RefreshCw } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type ScheduledTask = { task_id: number; task_name: string; task_code: string; scheduled_start: string; scheduled_end: string; equipment_name: string; duration_hours: number };
type Schedule = { strategy: string; scheduled_tasks: ScheduledTask[]; optimization_score: number };
type Bottleneck = { equipment_id?: number; equipment_name?: string; procedure_id?: number; procedure_name?: string; task_count: number; total_hours?: number; utilization_rate?: number };
type Analysis = { bottleneck_equipment: Bottleneck[]; bottleneck_procedures: Bottleneck[] };
type GanttTask = { id: number; name: string; start: string; end: string; equipment: string; progress: number };
type Gantt = { tasks: GanttTask[] };
type Prediction = { plan_id: number; predicted_rate: number; confidence: number; predicted_date: string; status: string; factors: string[] };

const dateRange = () => {
  const start = new Date();
  const end = new Date(start); end.setDate(end.getDate() + 30);
  return `start_date=${start.toISOString().slice(0, 10)}&end_date=${end.toISOString().slice(0, 10)}`;
};

export function ProductionSchedulingConsole() {
  const [strategy, setStrategy] = useState("hybrid");
  const [schedule, setSchedule] = useState<Schedule>({ strategy: "hybrid", scheduled_tasks: [], optimization_score: 0 });
  const [analysis, setAnalysis] = useState<Analysis>({ bottleneck_equipment: [], bottleneck_procedures: [] });
  const [gantt, setGantt] = useState<Gantt>({ tasks: [] });
  const [predictions, setPredictions] = useState<Prediction[]>([]);
  const [error, setError] = useState("");
  const load = async (selected = strategy) => {
    try {
      const query = dateRange();
      const [scheduled, bottlenecks, ganttData, delivery] = await Promise.all([
        api<LegacyResponse<Schedule>>(`/production/api/scheduling/optimize/?${query}&strategy=${selected}`),
        api<LegacyResponse<Analysis>>(`/production/api/scheduling/bottleneck/?${query}`),
        api<LegacyResponse<Gantt>>(`/production/api/scheduling/gantt/?${query}`),
        api<LegacyResponse<Prediction[]>>(`/production/api/delivery/prediction/?${query}`),
      ]);
      if (scheduled.code || bottlenecks.code || ganttData.code || delivery.code) throw new Error();
      setSchedule(scheduled.data && !Array.isArray(scheduled.data) ? scheduled.data : { strategy: selected, scheduled_tasks: [], optimization_score: 0 });
      setAnalysis(bottlenecks.data && !Array.isArray(bottlenecks.data) ? bottlenecks.data : { bottleneck_equipment: [], bottleneck_procedures: [] });
      setGantt(ganttData.data && !Array.isArray(ganttData.data) ? ganttData.data : { tasks: [] });
      setPredictions(Array.isArray(delivery.data) ? delivery.data : []);
      setError("");
    } catch { setError("生产排程数据加载失败"); }
  };
  useEffect(() => { void load(); }, []);
  const chooseStrategy = (value: string) => { setStrategy(value); void load(value); };
  return <div className="resource-page">
    <div className="resource-heading">
      <div><p className="eyebrow">资源调度</p><h1 className="page-title">生产资源排程</h1></div>
      <button type="button" className="primary-command" onClick={() => void load()}><RefreshCw size={16} />重新排程</button>
    </div>
    {error ? <div className="error-state" role="alert">{error}</div> : null}
    <section className="section-block">
      <header className="resource-heading"><h2>排程策略</h2><span>优化评分 {schedule.optimization_score.toFixed(2)}</span></header>
      <div className="segmented-control" aria-label="排程策略">
        {[ ["fifo", "先到先排"], ["edd", "最早交期"], ["priority", "优先级"], ["hybrid", "混合策略"] ].map(([value, label]) => <button type="button" key={value} className={strategy === value ? "active" : ""} onClick={() => chooseStrategy(value)}>{label}</button>)}
      </div>
      <div className="data-frame"><table><thead><tr><th>任务</th><th>设备</th><th>开始</th><th>结束</th><th>工时</th></tr></thead><tbody>{schedule.scheduled_tasks.length ? schedule.scheduled_tasks.map(item => <tr key={item.task_id}><td><strong>{item.task_code}</strong> {item.task_name}</td><td>{item.equipment_name}</td><td>{formatDate(item.scheduled_start)}</td><td>{formatDate(item.scheduled_end)}</td><td>{item.duration_hours.toFixed(2)}</td></tr>) : <Empty cols={5} text="暂无可排程任务" />}</tbody></table></div>
    </section>
    <section className="section-block"><header className="resource-heading"><h2>设备与工序瓶颈</h2></header><div className="split-data-grid"><DataTable title="设备负荷" items={analysis.bottleneck_equipment} name={item => item.equipment_name ?? "未分配"} detail={item => `${item.task_count} 项任务 / ${(item.utilization_rate ?? 0).toFixed(2)}%`} /><DataTable title="工序负荷" items={analysis.bottleneck_procedures} name={item => item.procedure_name ?? "未定义"} detail={item => `${item.task_count} 项任务 / ${(item.total_hours ?? 0).toFixed(2)} 工时`} /></div></section>
    <section className="section-block"><header className="resource-heading"><h2>甘特排程</h2><CalendarClock size={18} /></header><div className="data-frame"><table><thead><tr><th>任务</th><th>资源</th><th>开始</th><th>结束</th><th>进度</th></tr></thead><tbody>{gantt.tasks.length ? gantt.tasks.map(task => <tr key={task.id}><td>{task.name}</td><td>{task.equipment}</td><td>{formatDate(task.start)}</td><td>{formatDate(task.end)}</td><td>{task.progress.toFixed(2)}%</td></tr>) : <Empty cols={5} text="暂无甘特任务" />}</tbody></table></div></section>
    <section className="section-block"><header className="resource-heading"><h2>交期预测</h2></header><div className="data-frame"><table><thead><tr><th>计划</th><th>预计完成</th><th>达成率</th><th>置信度</th><th>结果</th></tr></thead><tbody>{predictions.length ? predictions.map(item => <tr key={item.plan_id}><td>{item.plan_id}</td><td>{formatDate(item.predicted_date)}</td><td>{item.predicted_rate.toFixed(2)}%</td><td>{item.confidence.toFixed(2)}%</td><td>{item.status === "on_time" ? "按期完成" : item.status === "delayed" ? "预计延期" : "暂无预测"}</td></tr>) : <Empty cols={5} text="暂无交期预测" />}</tbody></table></div></section>
  </div>;
}

function DataTable({ title, items, name, detail }: { title: string; items: Bottleneck[]; name: (item: Bottleneck) => string; detail: (item: Bottleneck) => string }) { return <div className="data-frame"><table><caption>{title}</caption><thead><tr><th>资源</th><th>负荷</th></tr></thead><tbody>{items.length ? items.map((item, index) => <tr key={`${name(item)}-${index}`}><td>{name(item)}</td><td>{detail(item)}</td></tr>) : <Empty cols={2} text="暂无负荷数据" />}</tbody></table></div>; }
function Empty({ cols, text }: { cols: number; text: string }) { return <tr><td className="empty-cell" colSpan={cols}>{text}</td></tr>; }
function formatDate(value: string) { return value ? new Date(value).toLocaleString("zh-CN", { hour12: false }) : "-"; }
