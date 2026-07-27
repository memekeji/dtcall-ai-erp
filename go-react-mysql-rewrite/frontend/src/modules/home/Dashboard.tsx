import { useEffect, useState } from "react";
import { getModules, type RewriteModule } from "../../shared/api/client";

export function Dashboard() {
  const [modules, setModules] = useState<RewriteModule[]>([]);
  const [error, setError] = useState<string>("");

  useEffect(() => {
    getModules().then(setModules).catch((err: unknown) => {
      setError(err instanceof Error ? err.message : "模块清单加载失败");
    });
  }, []);

  return (
    <>
      <h1 className="page-title">重构迁移总览</h1>
      <div className="status-grid">
        <article className="status-card">
          <h3>迁移策略</h3>
          <p>新系统与现有 Django 系统并行运行，按模块完成数据、接口、页面、权限和截图等价验证后再切换。</p>
        </article>
        <article className="status-card">
          <h3>当前阶段</h3>
          <p>已创建重构工作区和基础服务骨架；业务模块仍需按清单逐项迁移和回测。</p>
        </article>
        <article className="status-card">
          <h3>验收口径</h3>
          <p>所有路由、模板、模型、权限、文件、AI、审批、消息和回归测试均通过后才可声明全量完成。</p>
        </article>
      </div>

      {error ? <p role="alert">{error}</p> : null}

      <table className="module-table">
        <thead>
          <tr>
            <th>模块</th>
            <th>旧路径</th>
            <th>迁移批次</th>
            <th>状态</th>
          </tr>
        </thead>
        <tbody>
          {modules.map((module) => (
            <tr key={module.key}>
              <td>{module.name}</td>
              <td>{module.legacyPath}</td>
              <td>{module.migrateRank}</td>
              <td>待迁移</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
