# Official Site Admin Redesign Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Rebuild the official-site administrative console into a compact, responsive operating workspace while retaining every existing API-backed management capability.

**Architecture:** Keep `AdminApp.tsx` as the authenticated application boundary, but move deterministic dashboard calculations and navigation metadata into a small view-model module. Replace the ungrouped navigation and repeated card/form treatment with semantically grouped workspace components and focused CSS. The Go API, storage model, authorization and save endpoints remain unchanged.

**Tech Stack:** React 18, TypeScript, Vite, CSS, Go HTTP API, Playwright.

---

### Task 1: Establish an executable admin visual regression check

**Files:**
- Create: `官网-独立项目/frontend/playwright.config.ts`
- Create: `官网-独立项目/frontend/e2e/admin-console.spec.ts`
- Modify: `官网-独立项目/frontend/package.json`

**Step 1: Write the failing test**

Create a Playwright spec that opens `/admin`, signs in with the local administrator credentials, and expects the post-login workspace to expose `官网经营总览`, `待处理事项`, grouped navigation headings, and a visible primary action.

**Step 2: Run test to verify it fails**

Run: `npm --prefix 官网-独立项目/frontend run test:e2e -- --project=chromium`

Expected: failure because the existing dashboard has no grouped navigation or operations queue.

**Step 3: Add only the runner configuration**

Add the `test:e2e` script and a Playwright web server configuration that starts the Go server against a temporary local JSON data file.

**Step 4: Run test to verify the runner reaches the current UI**

Run the same command. Expected: the assertion fails against current UI content, not a server/startup error.

**Step 5: Commit**

```powershell
git add -- 官网-独立项目/frontend/package.json 官网-独立项目/frontend/playwright.config.ts 官网-独立项目/frontend/e2e/admin-console.spec.ts
git commit -m "补充官网后台视觉回归基线"
```

### Task 2: Add testable admin workspace view models

**Files:**
- Create: `官网-独立项目/frontend/src/adminWorkspace.ts`
- Create: `官网-独立项目/frontend/src/adminWorkspace.test.ts`
- Modify: `官网-独立项目/frontend/package.json`

**Step 1: Write the failing test**

Write Node test cases for `buildWorkspaceSummary` with mixed `published`, `draft`, `hidden`, `open`, `closed`, and `lost` records. Assert that hidden items are excluded, unresolved leads are counted, and missing SEO fields become named action items.

**Step 2: Run test to verify it fails**

Run: `npm --prefix 官网-独立项目/frontend run test:unit`

Expected: failure because `adminWorkspace.ts` does not export the required view-model helpers.

**Step 3: Write minimal implementation**

Implement typed helpers that build grouped navigation and calculate content, lead and SEO summaries only from `AdminData` collections already returned by the backend.

**Step 4: Run test to verify it passes**

Run: `npm --prefix 官网-独立项目/frontend run test:unit`

Expected: all workspace view-model tests pass.

**Step 5: Commit**

```powershell
git add -- 官网-独立项目/frontend/src/adminWorkspace.ts 官网-独立项目/frontend/src/adminWorkspace.test.ts 官网-独立项目/frontend/package.json
git commit -m "新增官网后台运营数据聚合"
```

### Task 3: Rebuild authenticated shell and dashboard

**Files:**
- Modify: `官网-独立项目/frontend/src/AdminApp.tsx`
- Modify: `官网-独立项目/frontend/src/styles.css`
- Modify: `官网-独立项目/frontend/e2e/admin-console.spec.ts`

**Step 1: Extend the failing test**

Expect grouped sidebar headings `总览`、`内容管理`、`获客增长`、`系统设置`; an overview heading `官网经营总览`; KPI labels for published content, drafts, unresolved leads and SEO health; and a queue with actionable empty states.

**Step 2: Run test to verify it fails**

Run: `npm --prefix 官网-独立项目/frontend run test:e2e -- --project=chromium`

Expected: failure on the old single-list sidebar and simple count-only dashboard.

**Step 3: Write minimal implementation**

Render grouped navigation from the view model, replace the dashboard with a metric strip, action queue, lead queue and activity stream, and retain current `tab`, refresh, logout, load and save behavior.

**Step 4: Implement responsive visual system**

Apply a scoped admin CSS system: 8px maximum operational card radius, high-contrast hierarchy, compact sidebar, stable metric grid, semantic state chips, responsive top action area and single-column mobile flow. Do not alter public-site CSS selectors.

**Step 5: Run test and screenshots**

Run the E2E test and capture desktop `1440x960` plus mobile `390x844` screenshots. Inspect clipping, overlap, label wrapping and navigation usability.

**Step 6: Commit**

```powershell
git add -- 官网-独立项目/frontend/src/AdminApp.tsx 官网-独立项目/frontend/src/styles.css 官网-独立项目/frontend/e2e/admin-console.spec.ts
git commit -m "重构官网后台运营总览与导航"
```

### Task 4: Modernize content and settings editing surfaces

**Files:**
- Modify: `官网-独立项目/frontend/src/AdminApp.tsx`
- Modify: `官网-独立项目/frontend/src/styles.css`
- Modify: `官网-独立项目/frontend/e2e/admin-console.spec.ts`

**Step 1: Extend the failing test**

Verify a content-management tab exposes a search/filter control, state chips, a clearly named new-content command, and a sectioned editor after selecting an item.

**Step 2: Run test to verify it fails**

Run: `npm --prefix 官网-独立项目/frontend run test:e2e -- --project=chromium`

Expected: failure because the legacy continuous editor does not provide these controls.

**Step 3: Write minimal implementation**

Introduce reusable list toolbar, status-chip, and editor-section primitives inside `AdminApp.tsx`; apply them to pages, products, solutions, cases, news, resources, releases, leads and settings without changing request payloads.

**Step 4: Run test to verify it passes**

Run: `npm --prefix 官网-独立项目/frontend run test:e2e -- --project=chromium`

Expected: content tab controls and editor sections are accessible and save action remains available.

**Step 5: Commit**

```powershell
git add -- 官网-独立项目/frontend/src/AdminApp.tsx 官网-独立项目/frontend/src/styles.css 官网-独立项目/frontend/e2e/admin-console.spec.ts
git commit -m "优化官网后台内容管理工作台"
```

### Task 5: Redesign login page and complete full verification

**Files:**
- Modify: `官网-独立项目/frontend/src/AdminApp.tsx`
- Modify: `官网-独立项目/frontend/src/styles.css`
- Modify: `官网-独立项目/frontend/e2e/admin-console.spec.ts`

**Step 1: Extend the failing test**

Assert the logged-out page shows the product identifier, clear sign-in form labels and no authenticated navigation.

**Step 2: Run test to verify it fails**

Run: `npm --prefix 官网-独立项目/frontend run test:e2e -- --project=chromium`

Expected: failure until the redesigned login shell is introduced.

**Step 3: Write minimal implementation**

Build a compact two-panel responsive login page with a visible product identity, operational context and accessible form controls, while retaining the existing authentication request and error notice behavior.

**Step 4: Run complete verification**

Run:

```powershell
npm --prefix 官网-独立项目/frontend run test:unit
npm --prefix 官网-独立项目/frontend run test:e2e -- --project=chromium
npm --prefix 官网-独立项目/frontend run typecheck
npm --prefix 官网-独立项目 run build
```

Inspect fresh desktop and mobile screenshots of `/admin` and a public route. Confirm the public site continues to render and no control text overflows.

**Step 5: Commit**

```powershell
git add -- 官网-独立项目/frontend/src/AdminApp.tsx 官网-独立项目/frontend/src/styles.css 官网-独立项目/frontend/e2e/admin-console.spec.ts
git commit -m "升级官网后台登录与响应式体验"
```
