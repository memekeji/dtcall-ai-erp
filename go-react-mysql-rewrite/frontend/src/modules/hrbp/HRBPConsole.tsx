import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  Check,
  ClipboardCheck,
  FilePlus2,
  GraduationCap,
  Plus,
  RefreshCw,
  Send,
  UserPlus,
  X,
} from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type Dashboard = {
  open_positions: number;
  total_candidates: number;
  pending_reviews: number;
  interviews: number;
  pending_exam_reviews: number;
  onboarding_count: number;
};
type Position = {
  id: number;
  title: string;
  department_id: number;
  location: string;
  headcount: number;
  status: string;
};
type Pipeline = {
  id: number;
  candidate_name: string;
  position_title: string;
  current_stage: string;
  stage_result: string;
  active: boolean;
};
type Interview = {
  id: number;
  pipeline_id: number;
  candidate_name: string;
  notification_type: string;
  interview_type: string;
  interview_time: string;
  location: string;
  status: string;
  external_id: string;
};
type Exam = {
  id: number;
  title: string;
  exam_type: string;
  difficulty: string;
  duration_minutes: number;
  passing_score: string;
  candidate_count: number;
};
type Onboarding = {
  id: number;
  pipeline_id: number;
  candidate_name: string;
  position_title: string;
  status: string;
  expected_date: string;
  actual_date: string;
};
type QuestionBank = {
  id: number;
  name: string;
  difficulty: string;
  question_count: number;
  position_title?: string;
  is_active?: boolean;
};
type AutoRule = {
  id: number;
  name: string;
  total_questions: number;
  status: string;
  bank_group_ids?: number[];
};
const emptyDashboard: Dashboard = {
  open_positions: 0,
  total_candidates: 0,
  pending_reviews: 0,
  interviews: 0,
  pending_exam_reviews: 0,
  onboarding_count: 0,
};
const stageLabel: Record<string, string> = {
  resume_received: "简历接收",
  hr_review: "HR 筛选",
  contact_interview: "联系面试",
  interview: "面试中",
  interview_result: "面试评估",
  online_exam: "在线考核",
  exam_review: "考核审批",
  offer: "Offer",
  onboarding: "入职办理",
  completed: "已完成",
  rejected: "已淘汰",
};

export function HRBPConsole() {
  const [dashboard, setDashboard] = useState<Dashboard>(emptyDashboard);
  const [positions, setPositions] = useState<Position[]>([]);
  const [pipelines, setPipelines] = useState<Pipeline[]>([]);
  const [interviews, setInterviews] = useState<Interview[]>([]);
  const [exams, setExams] = useState<Exam[]>([]);
  const [onboarding, setOnboarding] = useState<Onboarding[]>([]);
  const [questionBanks, setQuestionBanks] = useState<QuestionBank[]>([]);
  const [autoRules, setAutoRules] = useState<AutoRule[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [dialog, setDialog] = useState<
    | "position"
    | "candidate"
    | "interview"
    | "exam"
    | "onboarding"
    | "bank"
    | "rule"
    | ""
  >("");
  const load = useCallback(async () => {
    try {
      const [d, p, c, i, e, o, b, r] = await Promise.all([
        api<LegacyResponse<Dashboard>>("/hrbp/api/dashboard/"),
        api<LegacyResponse<Position[]>>("/hrbp/api/positions/"),
        api<LegacyResponse<Pipeline[]>>("/hrbp/api/pipelines/"),
        api<LegacyResponse<Interview[]>>("/hrbp/api/interviews/"),
        api<LegacyResponse<Exam[]>>("/hrbp/api/exams/"),
        api<LegacyResponse<Onboarding[]>>("/hrbp/api/onboarding/"),
        api<LegacyResponse<QuestionBank[]>>("/hrbp/api/question-banks/"),
        api<LegacyResponse<AutoRule[]>>("/hrbp/api/auto-rules/"),
      ]);
      if (
        d.code ||
        p.code ||
        c.code ||
        i.code ||
        e.code ||
        o.code ||
        b.code ||
        r.code
      )
        throw new Error(
          d.msg || p.msg || c.msg || b.msg || r.msg || "招聘数据加载失败",
        );
      setDashboard(d.data && !Array.isArray(d.data) ? d.data : emptyDashboard);
      setPositions(Array.isArray(p.data) ? p.data : []);
      setPipelines(Array.isArray(c.data) ? c.data : []);
      setInterviews(Array.isArray(i.data) ? i.data : []);
      setExams(Array.isArray(e.data) ? e.data : []);
      setOnboarding(Array.isArray(o.data) ? o.data : []);
      setQuestionBanks(Array.isArray(b.data) ? b.data : []);
      setAutoRules(Array.isArray(r.data) ? r.data : []);
      setError("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "招聘数据加载失败");
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);
  const post = async (path: string, body: unknown) => {
    const response = await api<LegacyResponse<unknown>>(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (response.code) throw new Error(response.msg || "操作失败");
    return response;
  };
  const uploadResumes = async (
    positionID: number,
    values: Record<string, FormDataEntryValue>,
    files: File[],
  ) => {
    const body = new FormData();
    body.set("candidate_name", String(values.candidate_name || ""));
    body.set("candidate_phone", String(values.phone || ""));
    body.set("candidate_email", String(values.email || ""));
    files.forEach((file) => body.append("resume_files", file));
    const response = await api<LegacyResponse<unknown>>(
      `/hrbp/api/positions/${positionID}/resumes/upload/`,
      { method: "POST", body },
    );
    if (response.code) throw new Error(response.msg || "简历上传失败");
  };
  const review = async (candidate: Pipeline, action: "approve" | "reject") => {
    try {
      await post(`/hrbp/api/pipelines/${candidate.id}/review/`, {
        action,
        comment: action === "approve" ? "符合岗位要求" : "本轮筛选未通过",
      });
      setNotice(
        action === "approve"
          ? "候选人已通过筛选并进入面试联系阶段"
          : "候选人已淘汰",
      );
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "候选人审批失败");
    }
  };
  const notify = async (item: Interview) => {
    try {
      await post(`/hrbp/api/interviews/${item.id}/notify/`, {});
      setNotice("面试通知已交由已配置的真实通道发送");
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "面试通知发送失败");
    }
  };
  const advance = async (candidate: Pipeline) => {
    const next: Record<string, string> = {
      contact_interview: "interview",
      interview: "interview_result",
      interview_result: "online_exam",
      online_exam: "exam_review",
      exam_review: "offer",
      offer: "onboarding",
      onboarding: "completed",
    };
    if (!next[candidate.current_stage]) return;
    try {
      await post(`/hrbp/api/pipelines/${candidate.id}/advance/`, {
        target_stage: next[candidate.current_stage],
      });
      setNotice("候选人流程已推进");
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "流程推进失败");
    }
  };
  const previewRule = async (rule: AutoRule) => {
    try {
      const response = await api<
        LegacyResponse<{ available_questions: number; shortage: number }>
      >(`/hrbp/api/auto-rules/${rule.id}/preview/`);
      if (response.code || !response.data)
        throw new Error(response.msg || "预览失败");
      setNotice(
        response.data.shortage > 0
          ? `可用 ${response.data.available_questions} 题，尚缺 ${response.data.shortage} 题`
          : `可用题目 ${response.data.available_questions} 道，可生成试卷`,
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "组卷预览失败");
    }
  };
  const executeRule = async (rule: AutoRule) => {
    try {
      const response = (await post(`/hrbp/api/auto-rules/${rule.id}/execute/`, {
        title: `${rule.name} 自动组卷`,
      })) as LegacyResponse<{ exam_id: number; question_count: number }>;
      const data = response.data;
      setNotice(
        `已生成考核 #${data?.exam_id ?? ""}，共 ${data?.question_count ?? 0} 题`,
      );
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "自动组卷失败");
    }
  };
  return (
    <div className="resource-page">
      <div className="resource-heading">
        <div>
          <p className="eyebrow">人力资源</p>
          <h1 className="page-title">招聘管理</h1>
          <span className="resource-count">岗位、候选人、考核与入职闭环</span>
        </div>
        <div className="command-cluster">
          <button
            className="secondary-command"
            type="button"
            onClick={() => void load()}
            aria-label="刷新招聘工作台"
          >
            <RefreshCw size={16} />
          </button>
          <button
            className="primary-command"
            type="button"
            onClick={() => setDialog("position")}
          >
            <Plus size={16} />
            新建岗位
          </button>
          <button
            className="secondary-command"
            type="button"
            onClick={() => setDialog("candidate")}
          >
            <UserPlus size={16} />
            登记候选人
          </button>
        </div>
      </div>
      {notice ? (
        <div className="notice" role="status">
          {notice}
        </div>
      ) : null}
      {error ? (
        <div className="error-state" role="alert">
          {error}
        </div>
      ) : null}
      <section className="summary-strip">
        <Metric label="开放岗位" value={dashboard.open_positions} />
        <Metric label="候选人" value={dashboard.total_candidates} />
        <Metric label="待 HR 筛选" value={dashboard.pending_reviews} />
        <Metric label="面试队列" value={dashboard.interviews} />
        <Metric label="待考核审批" value={dashboard.pending_exam_reviews} />
        <Metric label="入职办理" value={dashboard.onboarding_count} />
      </section>
      <section className="section-block">
        <SectionHeader
          title="岗位与候选人"
          action={
            <button
              className="text-command"
              type="button"
              onClick={() => setDialog("candidate")}
            >
              <FilePlus2 size={15} />
              录入简历
            </button>
          }
        />
        <div className="data-frame">
          <table>
            <thead>
              <tr>
                <th>候选人</th>
                <th>应聘岗位</th>
                <th>当前阶段</th>
                <th>状态</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {pipelines.length ? (
                pipelines.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.candidate_name}</strong>
                    </td>
                    <td>{item.position_title}</td>
                    <td>
                      {stageLabel[item.current_stage] || item.current_stage}
                    </td>
                    <td>
                      <State
                        value={
                          item.active
                            ? item.stage_result || "pending"
                            : item.current_stage
                        }
                      />
                    </td>
                    <td className="table-actions">
                      {item.current_stage === "hr_review" ? (
                        <>
                          <button
                            className="table-icon"
                            type="button"
                            title="通过筛选"
                            aria-label={`通过 ${item.candidate_name}`}
                            onClick={() => void review(item, "approve")}
                          >
                            <Check size={15} />
                          </button>
                          <button
                            className="table-icon danger-command"
                            type="button"
                            title="淘汰候选人"
                            aria-label={`淘汰 ${item.candidate_name}`}
                            onClick={() => void review(item, "reject")}
                          >
                            <X size={15} />
                          </button>
                        </>
                      ) : item.active &&
                        !["completed", "rejected"].includes(
                          item.current_stage,
                        ) ? (
                        <button
                          className="text-command"
                          type="button"
                          onClick={() => void advance(item)}
                        >
                          推进
                        </button>
                      ) : (
                        "-"
                      )}
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={5} className="empty-cell">
                    暂无候选人流程
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
      <section className="section-block">
        <SectionHeader
          title="面试通知"
          action={
            <button
              className="text-command"
              type="button"
              onClick={() => setDialog("interview")}
            >
              <Send size={15} />
              安排面试
            </button>
          }
        />
        <div className="data-frame">
          <table>
            <thead>
              <tr>
                <th>候选人</th>
                <th>方式</th>
                <th>时间</th>
                <th>地点 / 链接</th>
                <th>发送状态</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {interviews.length ? (
                interviews.map((item) => (
                  <tr key={item.id}>
                    <td>{item.candidate_name}</td>
                    <td>
                      {item.notification_type} · {item.interview_type}
                    </td>
                    <td>{item.interview_time || "待定"}</td>
                    <td>{item.location || "-"}</td>
                    <td>
                      <State value={item.status} />
                    </td>
                    <td>
                      {item.status === "pending" ? (
                        <button
                          className="table-icon"
                          type="button"
                          title="通过真实通道发送"
                          aria-label={`发送 ${item.candidate_name} 面试通知`}
                          onClick={() => void notify(item)}
                        >
                          <Send size={15} />
                        </button>
                      ) : (
                        item.external_id || "已发送"
                      )}
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={6} className="empty-cell">
                    暂无面试通知
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
      <section className="section-block">
        <SectionHeader
          title="在线考核"
          action={
            <button
              className="text-command"
              type="button"
              onClick={() => setDialog("exam")}
            >
              <GraduationCap size={15} />
              新建考核
            </button>
          }
        />
        <div className="data-frame">
          <table>
            <thead>
              <tr>
                <th>考核</th>
                <th>类型</th>
                <th>难度</th>
                <th>时长</th>
                <th>及格分</th>
                <th>已分配</th>
              </tr>
            </thead>
            <tbody>
              {exams.length ? (
                exams.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.title}</strong>
                    </td>
                    <td>{item.exam_type}</td>
                    <td>{item.difficulty}</td>
                    <td>{item.duration_minutes} 分钟</td>
                    <td>{item.passing_score}</td>
                    <td>{item.candidate_count}</td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={6} className="empty-cell">
                    暂无在线考核
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
      <section className="section-block">
        <SectionHeader
          title="题库与自动组卷"
          action={
            <div className="command-cluster">
              <button
                className="text-command"
                type="button"
                onClick={() => setDialog("bank")}
              >
                <Plus size={15} />
                新建题库
              </button>
              <button
                className="text-command"
                type="button"
                onClick={() => setDialog("rule")}
              >
                <Plus size={15} />
                新建规则
              </button>
            </div>
          }
        />
        <div className="data-frame">
          <table>
            <thead>
              <tr>
                <th>题库分组</th>
                <th>关联岗位</th>
                <th>难度</th>
                <th>题目数</th>
                <th>状态</th>
              </tr>
            </thead>
            <tbody>
              {questionBanks.length ? (
                questionBanks.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.name}</strong>
                    </td>
                    <td>{item.position_title || "通用"}</td>
                    <td>{item.difficulty}</td>
                    <td>{item.question_count}</td>
                    <td>
                      <State
                        value={item.is_active === false ? "disabled" : "active"}
                      />
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={5} className="empty-cell">
                    暂无题库分组
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="data-frame">
          <table>
            <thead>
              <tr>
                <th>组卷规则</th>
                <th>目标题数</th>
                <th>状态</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {autoRules.length ? (
                autoRules.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.name}</strong>
                    </td>
                    <td>{item.total_questions}</td>
                    <td>
                      <State value={item.status} />
                    </td>
                    <td className="table-actions">
                      <button
                        className="text-command"
                        type="button"
                        onClick={() => void previewRule(item)}
                      >
                        预览
                      </button>
                      <button
                        className="text-command"
                        type="button"
                        onClick={() => void executeRule(item)}
                      >
                        生成试卷
                      </button>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={4} className="empty-cell">
                    暂无自动组卷规则
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
      <section className="section-block">
        <SectionHeader
          title="入职办理"
          action={
            <button
              className="text-command"
              type="button"
              onClick={() => setDialog("onboarding")}
            >
              <ClipboardCheck size={15} />
              办理入职
            </button>
          }
        />
        <div className="data-frame">
          <table>
            <thead>
              <tr>
                <th>候选人</th>
                <th>岗位</th>
                <th>预计入职</th>
                <th>实际入职</th>
                <th>状态</th>
              </tr>
            </thead>
            <tbody>
              {onboarding.length ? (
                onboarding.map((item) => (
                  <tr key={item.id}>
                    <td>{item.candidate_name}</td>
                    <td>{item.position_title}</td>
                    <td>{item.expected_date || "-"}</td>
                    <td>{item.actual_date || "-"}</td>
                    <td>
                      <State value={item.status} />
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={5} className="empty-cell">
                    暂无入职记录
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
      {dialog ? (
        <RecruitmentDialog
          type={dialog}
          positions={positions}
          pipelines={pipelines}
          close={() => setDialog("")}
          saved={async (path, body, message) => {
            try {
              await post(path, body);
              setNotice(message);
              setDialog("");
              await load();
            } catch (cause) {
              setError(cause instanceof Error ? cause.message : "保存失败");
            }
          }}
          uploaded={async (positionID, values, files) => {
            try {
              await uploadResumes(positionID, values, files);
              setNotice(`简历上传成功，已登记 ${files.length} 份候选人简历`);
              setDialog("");
              await load();
            } catch (cause) {
              setError(cause instanceof Error ? cause.message : "简历上传失败");
            }
          }}
        />
      ) : null}
    </div>
  );
}
function Metric({ label, value }: { label: string; value: number }) {
  return (
    <div>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}
function SectionHeader({
  title,
  action,
}: {
  title: string;
  action: React.ReactNode;
}) {
  return (
    <header className="resource-heading">
      <h2>{title}</h2>
      {action}
    </header>
  );
}
function State({ value }: { value: string }) {
  return (
    <span className={`status-tag status-${value}`}>
      {stageLabel[value] ||
        {
          pending: "待处理",
          passed: "已通过",
          rejected: "已淘汰",
          sent: "已发送",
          completed: "已完成",
          active: "已启用",
          disabled: "已停用",
          draft: "草稿",
          archived: "已归档",
        }[value] ||
        value}
    </span>
  );
}
function splitTags(value: FormDataEntryValue | undefined) {
  return String(value || "")
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}
function jsonObject(value: FormDataEntryValue | undefined) {
  try {
    const parsed = JSON.parse(String(value || "{}"));
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}
function RecruitmentDialog({
  type,
  positions,
  pipelines,
  close,
  saved,
  uploaded,
}: {
  type:
    | "position"
    | "candidate"
    | "interview"
    | "exam"
    | "onboarding"
    | "bank"
    | "rule";
  positions: Position[];
  pipelines: Pipeline[];
  close: () => void;
  saved: (
    path: string,
    body: Record<string, unknown>,
    message: string,
  ) => Promise<void>;
  uploaded: (
    positionID: number,
    values: Record<string, FormDataEntryValue>,
    files: File[],
  ) => Promise<void>;
}) {
  const [resumeFiles, setResumeFiles] = useState<File[]>([]);
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget));
    if (type === "position")
      return void saved(
        "/hrbp/api/positions/",
        {
          ...values,
          department_id: Number(values.department_id),
          headcount: Number(values.headcount || 1),
        },
        "岗位已创建",
      );
    if (type === "candidate" && resumeFiles.length)
      return void uploaded(Number(values.position_id), values, resumeFiles);
    if (type === "candidate")
      return void saved(
        "/hrbp/api/candidates/",
        { ...values, position_id: Number(values.position_id) },
        "候选人已登记，等待 HR 筛选",
      );
    if (type === "interview")
      return void saved(
        "/hrbp/api/interviews/",
        { ...values, pipeline_id: Number(values.pipeline_id) },
        "面试通知已创建，等待真实通道发送",
      );
    if (type === "exam")
      return void saved(
        "/hrbp/api/exams/",
        {
          ...values,
          duration_minutes: Number(values.duration_minutes),
          passing_score: values.passing_score || "60",
        },
        "在线考核已创建",
      );
    if (type === "bank")
      return void saved(
        "/hrbp/api/question-banks/",
        {
          ...values,
          position_id: Number(values.position_id || 0),
          function_tags: splitTags(values.function_tags),
          tags: splitTags(values.tags),
        },
        "题库分组已创建",
      );
    if (type === "rule")
      return void saved(
        "/hrbp/api/auto-rules/",
        {
          ...values,
          total_questions: Number(values.total_questions || 20),
          bank_group_ids: splitTags(values.bank_group_ids)
            .map(Number)
            .filter(Boolean),
          difficulty_distribution: jsonObject(values.difficulty_distribution),
          question_type_distribution: jsonObject(
            values.question_type_distribution,
          ),
          tag_requirements: jsonObject(values.tag_requirements),
        },
        "自动组卷规则已创建",
      );
    return void saved(
      "/hrbp/api/onboarding/",
      {
        ...values,
        pipeline_id: Number(values.pipeline_id),
        complete: values.complete === "on",
      },
      "入职信息已保存",
    );
  };
  const title = {
    position: "新建岗位",
    candidate: "登记候选人",
    interview: "安排面试",
    exam: "新建在线考核",
    onboarding: "办理入职",
    bank: "新建题库分组",
    rule: "新建自动组卷规则",
  }[type];
  return (
    <div className="modal-backdrop">
      <form className="form-dialog" onSubmit={submit}>
        <header>
          <h2>{title}</h2>
        </header>
        <div className="form-grid">
          {type === "position" ? (
            <>
              <Field name="title" label="岗位名称" required />
              <Field
                name="department_id"
                label="部门 ID"
                type="number"
                required
              />
              <Field name="location" label="工作地点" required />
              <Field
                name="headcount"
                label="招聘人数"
                type="number"
                value="1"
              />
              <Field name="description" label="岗位描述" multiline required />
              <Field name="requirements" label="任职要求" multiline required />
            </>
          ) : null}
          {type === "candidate" ? (
            <>
              <Select
                name="position_id"
                label="应聘岗位"
                items={positions.map((x) => [String(x.id), x.title])}
              />
              <Field name="candidate_name" label="候选人姓名" required />
              <Field name="phone" label="联系电话" />
              <Field name="email" label="邮箱" type="email" />
              <label className="form-field">
                <span>选择简历附件</span>
                <input
                  aria-label="选择简历附件"
                  type="file"
                  accept=".pdf,.doc,.docx,.jpg,.jpeg,.png"
                  multiple
                  onChange={(event) =>
                    setResumeFiles(Array.from(event.currentTarget.files || []))
                  }
                />
              </label>
              <Field
                name="file_name"
                label="简历文件名"
                required={resumeFiles.length === 0}
              />
              <Field name="file_path" label="文件路径" />
            </>
          ) : null}
          {type === "interview" ? (
            <>
              <Select
                name="pipeline_id"
                label="候选人"
                items={pipelines.map((x) => [
                  String(x.id),
                  `${x.candidate_name} · ${x.position_title}`,
                ])}
              />
              <Select
                name="notification_type"
                label="通知方式"
                items={[
                  ["email", "邮件"],
                  ["sms", "短信"],
                  ["sip", "SIP 电话"],
                ]}
              />
              <Select
                name="interview_type"
                label="面试类型"
                items={[
                  ["online", "线上面试"],
                  ["offline", "线下面试"],
                ]}
              />
              <Field
                name="interview_time"
                label="面试时间"
                type="datetime-local"
              />
              <Field name="location" label="地点或会议链接" />
              <Field name="message" label="通知内容" multiline required />
            </>
          ) : null}
          {type === "exam" ? (
            <>
              <Field name="title" label="考核名称" required />
              <Select
                name="exam_type"
                label="考核类型"
                items={[
                  ["technical", "技术考核"],
                  ["professional", "专业知识"],
                  ["comprehensive", "综合能力"],
                ]}
              />
              <Select
                name="difficulty"
                label="难度"
                items={[
                  ["easy", "简单"],
                  ["medium", "中等"],
                  ["hard", "困难"],
                ]}
              />
              <Field
                name="duration_minutes"
                label="考试时长（分钟）"
                type="number"
                value="60"
                required
              />
              <Field
                name="passing_score"
                label="及格分"
                type="number"
                value="60"
              />
              <Field name="description" label="考核说明" multiline />
            </>
          ) : null}
          {type === "onboarding" ? (
            <>
              <Select
                name="pipeline_id"
                label="候选人"
                items={pipelines
                  .filter((x) =>
                    ["offer", "onboarding"].includes(x.current_stage),
                  )
                  .map((x) => [
                    String(x.id),
                    `${x.candidate_name} · ${x.position_title}`,
                  ])}
              />
              <Select
                name="status"
                label="办理状态"
                items={[
                  ["pending", "待办理"],
                  ["processing", "办理中"],
                  ["completed", "已完成"],
                ]}
              />
              <Field name="expected_date" label="预计入职日期" type="date" />
              <Field name="actual_date" label="实际入职日期" type="date" />
              <Field name="salary_offered" label="Offer 薪资" type="number" />
              <Field name="remarks" label="备注" multiline />
              <label className="form-field">
                <span>完成入职</span>
                <input name="complete" type="checkbox" />
              </label>
            </>
          ) : null}
          {type === "bank" ? (
            <>
              <Field name="name" label="题库分组名称" required />
              <Field
                name="position_id"
                label="关联岗位 ID（留空为通用）"
                type="number"
              />
              <Select
                name="difficulty"
                label="难度"
                items={[
                  ["easy", "简单"],
                  ["medium", "中等"],
                  ["hard", "困难"],
                ]}
              />
              <Field name="function_tags" label="职能标签（逗号分隔）" />
              <Field name="tags" label="通用标签（逗号分隔）" />
              <Field name="description" label="题库说明" multiline />
            </>
          ) : null}
          {type === "rule" ? (
            <>
              <Field name="name" label="规则名称" required />
              <Field
                name="bank_group_ids"
                label="题库分组 ID（逗号分隔）"
                required
              />
              <Field
                name="total_questions"
                label="目标题数"
                type="number"
                value="20"
                required
              />
              <Field
                name="total_score"
                label="总分"
                type="number"
                value="100"
              />
              <Select
                name="status"
                label="规则状态"
                items={[
                  ["draft", "草稿"],
                  ["active", "启用"],
                  ["archived", "归档"],
                ]}
              />
              <Field
                name="difficulty_distribution"
                label="难度分布 JSON"
                value="{}"
                multiline
              />
              <Field
                name="question_type_distribution"
                label="题型分布 JSON"
                value="{}"
                multiline
              />
              <Field
                name="tag_requirements"
                label="标签要求 JSON"
                value="{}"
                multiline
              />
            </>
          ) : null}
        </div>
        <footer>
          <button type="button" className="secondary-command" onClick={close}>
            取消
          </button>
          <button type="submit" className="primary-command">
            保存
          </button>
        </footer>
      </form>
    </div>
  );
}
function Field({
  name,
  label,
  type = "text",
  value,
  multiline,
  required,
}: {
  name: string;
  label: string;
  type?: string;
  value?: string;
  multiline?: boolean;
  required?: boolean;
}) {
  return (
    <label className="form-field">
      <span>{label}</span>
      {multiline ? (
        <textarea
          name={name}
          aria-label={label}
          required={required}
          defaultValue={value}
        />
      ) : (
        <input
          name={name}
          aria-label={label}
          type={type}
          required={required}
          defaultValue={value}
        />
      )}
    </label>
  );
}
function Select({
  name,
  label,
  items,
}: {
  name: string;
  label: string;
  items: string[][];
}) {
  return (
    <label className="form-field">
      <span>{label}</span>
      <select name={name} aria-label={label} required>
        <option value="">请选择</option>
        {items.map(([value, text]) => (
          <option key={value} value={value}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}
