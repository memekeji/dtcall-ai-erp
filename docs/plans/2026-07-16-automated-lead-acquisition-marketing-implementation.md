# Automated Lead Acquisition And Marketing Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a production-oriented, evidence-backed public lead acquisition pipeline and replace simulated marketing robots with configurable, verifiable channel automation.

**Architecture:** Keep Django as the domain and API layer, run acquisition and marketing work in dedicated management-command workers, and use PostgreSQL-backed leases plus Redis-backed cache/coordination where available. Normalize all source output into evidence records before updating enterprise profiles or the customer pool; normalize all channel output into delivery attempts before updating campaign metrics.

**Tech Stack:** Django 5.2, Django ORM, PostgreSQL/SQLite test database, Redis, requests/httpx, BeautifulSoup, cryptography, LayUI, Docker Compose, Django TestCase.

---

## Execution Rules

- Execute in a dedicated `codex/automated-lead-marketing` worktree created from commit `487dda9` or a later commit containing it.
- Preserve the existing uncommitted `apps/ai` and `templates/ai/chat.html` changes in the original worktree.
- Follow @test-driven-development for every production behavior: write one failing test, run it, implement the minimum behavior, run it again, then refactor.
- Run `python manage.py check` and the focused test module before every commit.
- Use Chinese commit messages as required by `AGENTS.md`.
- Never make an external send in automated tests. Use local HTTP/SMTP test doubles and assert that production status remains pending until a real provider identifier or verified callback exists.
- Do not enable a connector that requires bypassing a login, CAPTCHA, paywall, robots policy, or source terms.

## Milestone A: Evidence-Backed Acquisition

### Task 1: Add acquisition task and enterprise dossier models

**Files:**

- Modify: `apps/spider/models.py`
- Create: `apps/spider/tests/__init__.py`
- Create: `apps/spider/tests/test_models.py`
- Create: `apps/spider/migrations/0002_acquisition_platform.py`

**Step 1: Write failing model tests**

Cover these behaviors:

```python
class AcquisitionModelTests(TestCase):
    def test_run_has_lease_and_cancellable_state(self): ...
    def test_credit_code_is_unique_when_present(self): ...
    def test_field_evidence_keeps_source_url_and_observed_time(self): ...
    def test_contact_requires_public_source_and_purpose(self): ...
    def test_task_status_rejects_invalid_transition(self): ...
```

Assert models and fields for `AcquisitionTask`, `AcquisitionRun`, `AcquisitionStep`, `SourceDocument`, `EnterpriseProfile`, `FieldEvidence`, `EnterpriseContact`, `EnterpriseShareholder`, `EnterpriseKeyPerson`, `EnterpriseTender`, `EnterpriseJobPosting`, `EnterpriseNews`, `EnterpriseIPAsset`, `EnterpriseFiling`, `EnterpriseFinancing`, `EnterpriseCertificate`, and `EnterpriseDigitalProduct`.

**Step 2: Verify RED**

Run: `python manage.py test apps.spider.tests.test_models -v 2`

Expected: FAIL because the acquisition models do not exist.

**Step 3: Implement the minimum schema**

Use `TextChoices` for stable states, conditional unique constraints for non-empty credit codes, indexes on state/lease/next-run/profile identity fields, and JSON only for source-specific metadata. Repeated business records must use relational child models. Add a `transition_to()` method that validates an explicit state-transition map.

Keep legacy `Company` temporarily for migration compatibility; do not write new acquisition results to it.

**Step 4: Create and inspect migration**

Run: `python manage.py makemigrations spider --name acquisition_platform`

Expected: one migration containing only the new acquisition schema and indexes.

**Step 5: Verify GREEN**

Run: `python manage.py test apps.spider.tests.test_models -v 2`

Expected: PASS.

**Step 6: Commit**

```powershell
git add apps/spider/models.py apps/spider/tests apps/spider/migrations/0002_acquisition_platform.py
git commit -m "建立客户采集任务与企业档案数据模型"
```

### Task 2: Parse one natural-language target into a validated acquisition spec

**Files:**

- Create: `apps/spider/services/__init__.py`
- Create: `apps/spider/services/spec_parser.py`
- Create: `apps/spider/tests/test_spec_parser.py`
- Modify: `apps/spider/models.py`

**Step 1: Write failing parser tests**

```python
def test_parses_region_industry_scale_and_signal(): ...
def test_rejects_empty_target(): ...
def test_falls_back_to_rules_when_ai_is_unavailable(): ...
def test_persists_versioned_spec_without_secret_values(): ...
```

Use the input `采集上海近三年有招标记录、员工50人以上的自动化设备企业` and require a deterministic dictionary containing `regions`, `industry_terms`, `employee_min`, `signals`, `contact_requirement`, and `version`.

**Step 2: Verify RED**

Run: `python manage.py test apps.spider.tests.test_spec_parser -v 2`

Expected: FAIL because `AcquisitionSpecParser` does not exist.

**Step 3: Implement rules-first parsing**

Implement a pure parser with region and numeric extraction. Add an optional AI enricher through the existing configured AI client, require JSON Schema-compatible output, and merge only validated values. AI failure must return the rule result and an `ai_enriched=False` marker.

**Step 4: Verify GREEN and regression**

Run: `python manage.py test apps.spider.tests.test_spec_parser apps.ai.tests -v 1`

Expected: PASS with no change to existing AI intent behavior.

**Step 5: Commit**

```powershell
git add apps/spider/models.py apps/spider/services apps/spider/tests/test_spec_parser.py
git commit -m "实现单目标客户采集条件解析"
```

### Task 3: Define and register legal source connectors

**Files:**

- Create: `apps/spider/connectors/__init__.py`
- Create: `apps/spider/connectors/base.py`
- Create: `apps/spider/connectors/registry.py`
- Create: `apps/spider/connectors/http.py`
- Create: `apps/spider/tests/test_connector_contract.py`

**Step 1: Write failing contract tests**

```python
def test_registry_returns_only_enabled_compliant_connectors(): ...
def test_connector_result_requires_source_url_and_observed_at(): ...
def test_http_client_applies_timeout_rate_limit_and_user_agent(): ...
def test_access_restriction_is_permanent_not_retried(): ...
```

**Step 2: Verify RED**

Run: `python manage.py test apps.spider.tests.test_connector_contract -v 2`

Expected: FAIL because connector abstractions do not exist.

**Step 3: Implement connector contracts**

Define immutable result types for `DiscoveredCandidate`, `FetchedDocument`, and `FieldCandidate`. Define `discover`, `fetch`, `extract`, `health_check`, and `capabilities`. Add standard exceptions: `RetryableSourceError`, `SourceRateLimited`, `SourceAccessRestricted`, `InvalidSourceData`, and `ConnectorDisabled`.

The shared HTTP client must enforce HTTPS by default, configured allowlists, connect/read timeouts, response-size limits, source-specific rate limits, and a descriptive user agent.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.spider.tests.test_connector_contract -v 2`

Expected: PASS.

**Step 5: Commit**

```powershell
git add apps/spider/connectors apps/spider/tests/test_connector_contract.py
git commit -m "建立合法公开数据源连接器契约"
```

### Task 4: Implement website discovery and public-contact extraction

**Files:**

- Create: `apps/spider/connectors/website.py`
- Create: `apps/spider/services/contact_validation.py`
- Create: `apps/spider/tests/fixtures/website/company_home.html`
- Create: `apps/spider/tests/fixtures/website/contact.html`
- Create: `apps/spider/tests/fixtures/website/team.html`
- Create: `apps/spider/tests/test_website_connector.py`

**Step 1: Write failing fixture-based tests**

Cover homepage canonical domain discovery, same-domain link limits, contact/team/news page prioritization, `mailto:`/`tel:` extraction, visible contact extraction, role association, duplicate removal, script/style exclusion, and rejection of unrelated third-party phone numbers.

**Step 2: Verify RED**

Run: `python manage.py test apps.spider.tests.test_website_connector -v 2`

Expected: FAIL because `WebsiteConnector` does not exist.

**Step 3: Implement bounded website traversal**

Allow only same-registrable-domain pages, a maximum page count, a maximum depth, HTML content types, and robots-compliant fetches. Prioritize links whose text or path indicates contact, about, team, management, news, qualification, product, or recruitment pages.

Create contact candidates only when a source URL, public-business purpose, and evidence snippet exist. Validate email syntax/domain relationship and Chinese phone formats; mark uncertain values as `unverified` rather than dropping them.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.spider.tests.test_website_connector -v 2`

Expected: PASS without network access.

**Step 5: Commit**

```powershell
git add apps/spider/connectors/website.py apps/spider/services/contact_validation.py apps/spider/tests
git commit -m "实现企业官网与公开联系人采集"
```

### Task 5: Implement official filing, tender and recruitment connectors

**Files:**

- Create: `apps/spider/connectors/registry_public.py`
- Create: `apps/spider/connectors/icp_public.py`
- Create: `apps/spider/connectors/tender_public.py`
- Create: `apps/spider/connectors/recruitment_public.py`
- Create: `apps/spider/tests/fixtures/public_sources/`
- Create: `apps/spider/tests/test_public_source_connectors.py`

**Step 1: Add failing tests using saved lawful public samples**

Test extraction for enterprise identity, credit code, legal representative, capital, establishment date, address, business scope, ICP subject/domain, tender parties/amount/date/contact, and job title/salary/education/experience/region/contact.

Also test that CAPTCHA/login/access-restriction pages raise `SourceAccessRestricted` and are never interpreted as empty successful results.

**Step 2: Verify RED**

Run: `python manage.py test apps.spider.tests.test_public_source_connectors -v 2`

Expected: FAIL because the connectors do not exist.

**Step 3: Implement source-specific parsers and guarded fetchers**

Separate parsing from network access. Each connector declares its allowed hostnames, capability fields, minimum interval, source terms note, and enabled state. Default-disable any live connector whose production URL or access permission is not configured; fixture parsing remains fully testable.

Use tender and recruitment records both as business signals and as enterprise discovery candidates. Do not claim national full coverage when a source is disabled or restricted.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.spider.tests.test_public_source_connectors -v 2`

Expected: PASS.

**Step 5: Commit**

```powershell
git add apps/spider/connectors apps/spider/tests
git commit -m "接入备案招投标招聘等公开数据解析"
```

### Task 6: Store evidence, resolve entities and fuse fields

**Files:**

- Create: `apps/spider/services/evidence.py`
- Create: `apps/spider/services/entity_resolution.py`
- Create: `apps/spider/services/field_fusion.py`
- Create: `apps/spider/tests/test_evidence_pipeline.py`

**Step 1: Write failing behavior tests**

```python
def test_credit_code_match_has_priority(): ...
def test_name_address_legal_person_score_requires_threshold(): ...
def test_low_score_creates_review_candidate_instead_of_merge(): ...
def test_conflicting_values_keep_both_evidences(): ...
def test_newer_authoritative_value_becomes_current(): ...
def test_same_document_hash_is_idempotent(): ...
```

**Step 2: Verify RED**

Run: `python manage.py test apps.spider.tests.test_evidence_pipeline -v 2`

Expected: FAIL because pipeline services do not exist.

**Step 3: Implement transactional evidence ingestion**

Normalize names, credit codes, domains, phone numbers and dates before matching. Persist `SourceDocument` first, then field candidates and evidence, then update profile fields inside one transaction. Store conflict state and a merge reason. Use content hash and source record key for idempotency.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.spider.tests.test_evidence_pipeline -v 2`

Expected: PASS.

**Step 5: Commit**

```powershell
git add apps/spider/services apps/spider/tests/test_evidence_pipeline.py
git commit -m "实现企业实体消歧与多源字段融合"
```

### Task 7: Apply completeness gates and import qualified profiles into the public pool

**Files:**

- Create: `apps/spider/services/qualification.py`
- Create: `apps/spider/services/public_pool.py`
- Create: `apps/spider/tests/test_qualification.py`
- Modify: `apps/customer/models.py`

**Step 1: Write failing gate tests**

Test core-field ratio, two-independent-source requirement, verified public-business contact requirement, named-contact metric, enrichment retry decision, and idempotent `Customer`/`Contact` creation. Test that unqualified profiles never receive `belong_uid=0` customer records.

**Step 2: Verify RED**

Run: `python manage.py test apps.spider.tests.test_qualification -v 2`

Expected: FAIL because qualification services do not exist.

**Step 3: Implement qualification policy**

Return a structured decision containing `qualified`, `core_completeness`, `independent_source_count`, `verified_contact_count`, `missing_groups`, `next_connectors`, and `reason_codes`. Import only qualified profiles and link the profile one-to-one to the customer. Create contacts with position/email/phone/source status; never use `未公开` as a fake phone number.

**Step 4: Verify GREEN and customer regression**

Run: `python manage.py test apps.spider.tests.test_qualification apps.customer.tests -v 1`

Expected: PASS.

**Step 5: Commit**

```powershell
git add apps/spider/services apps/spider/tests/test_qualification.py apps/customer/models.py apps/customer/migrations
git commit -m "实现企业完整度准入与客户公海导入"
```

### Task 8: Add resumable acquisition orchestration and worker

**Files:**

- Create: `apps/spider/services/orchestrator.py`
- Create: `apps/spider/services/leases.py`
- Create: `apps/spider/management/__init__.py`
- Create: `apps/spider/management/commands/__init__.py`
- Create: `apps/spider/management/commands/run_acquisition_worker.py`
- Create: `apps/spider/tests/test_orchestrator.py`
- Modify: `docker-compose.yml`

**Step 1: Write failing orchestration tests**

Cover atomic task claiming, lease expiry recovery, heartbeat renewal, cursor persistence, retry backoff, connector circuit state, cancellation at safe boundaries, partial completion, and duplicate worker exclusion.

**Step 2: Verify RED**

Run: `python manage.py test apps.spider.tests.test_orchestrator -v 2`

Expected: FAIL because orchestration services do not exist.

**Step 3: Implement database-leased worker**

Use `select_for_update(skip_locked=True)` on PostgreSQL and a test-compatible fallback on SQLite. Claim one run with a lease owner/expiry, process bounded batches, renew heartbeats, persist cursor after each batch, and release or reschedule in `finally`. Add `--once`, `--poll-seconds`, and `--worker-id` options.

Add an `acquisition-worker` Docker Compose service using the same image and environment as `web`.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.spider.tests.test_orchestrator -v 2`

Expected: PASS.

Run: `python manage.py run_acquisition_worker --once`

Expected: clean exit when no task exists.

**Step 5: Commit**

```powershell
git add apps/spider docker-compose.yml
git commit -m "实现可恢复客户采集编排与后台任务"
```

### Task 9: Replace spider task APIs and UI with the single-target workflow

**Files:**

- Create: `apps/spider/forms.py`
- Create: `apps/spider/urls.py`
- Modify: `apps/spider/views.py`
- Modify: `dtcall/urls.py`
- Modify: `apps/customer/urls.py`
- Modify: `apps/customer/views.py`
- Modify: `templates/customer/spider_task_list.html`
- Modify: `templates/customer/spider_task_form.html`
- Create: `templates/customer/spider_task_detail.html`
- Create: `apps/spider/tests/test_views.py`

**Step 1: Write failing view tests**

Test one-target creation, previewed parsed spec, asynchronous queue response, list progress metrics, detail steps/errors/coverage, cancel flag, retry from resumable state, ownership/permission checks, and no synchronous `TianyanchaSpider` call.

**Step 2: Verify RED**

Run: `python manage.py test apps.spider.tests.test_views -v 2`

Expected: FAIL against current synchronous views.

**Step 3: Implement API and compatibility redirects**

Move acquisition views into `apps/spider`, keep existing customer URL names as redirects or aliases, and return immediately after queueing. Remove live execution from `SpiderTaskActionView`. Preserve legacy rows as read-only history until a later migration.

**Step 4: Implement the UI**

Use a compact target input and quantity control. Add status, progress, qualified count, enrichment count, contact coverage, source health and last error columns. Detail view must poll status without changing layout and expose cancel/retry only when valid.

**Step 5: Verify GREEN**

Run: `python manage.py test apps.spider.tests.test_views apps.customer.tests -v 1`

Expected: PASS.

**Step 6: Commit**

```powershell
git add apps/spider apps/customer/urls.py apps/customer/views.py dtcall/urls.py templates/customer/spider_task_*.html
git commit -m "升级爬虫任务为单目标自动采集工作台"
```

### Task 10: Add enterprise dossier APIs and public-pool presentation

**Files:**

- Create: `apps/spider/serializers.py`
- Modify: `apps/spider/views.py`
- Modify: `apps/spider/urls.py`
- Modify: `apps/customer/views.py`
- Modify: `templates/customer/public_customer_list.html`
- Modify: `templates/customer/customer_detail.html`
- Create: `apps/spider/tests/test_dossier_views.py`

**Step 1: Write failing API and template tests**

Assert grouped dossier data, paginated child records, source evidence links, conflict markers, contact validation state, profile completeness columns, and permission-safe responses.

**Step 2: Verify RED**

Run: `python manage.py test apps.spider.tests.test_dossier_views -v 2`

Expected: FAIL because dossier endpoints and sections do not exist.

**Step 3: Implement dossier serializers and views**

Return stable grouped JSON for identity, contacts, people, tenders, jobs, news, IP, filings, financing, certificates and digital products. Include source metadata but omit stored raw content and sensitive configuration.

**Step 4: Implement list/detail UI**

Add completeness, confidence, verified contact count, business signals and last refresh to the pool list. Add unframed detail sections with source drawers and conflict badges.

**Step 5: Verify GREEN**

Run: `python manage.py test apps.spider.tests.test_dossier_views apps.customer.tests -v 1`

Expected: PASS.

**Step 6: Commit**

```powershell
git add apps/spider templates/customer apps/customer/views.py
git commit -m "增加客户公海企业全景档案与来源追溯"
```

## Milestone B: Real Marketing Automation

### Task 11: Create the marketing domain and state machines

**Files:**

- Create: `apps/marketing/__init__.py`
- Create: `apps/marketing/apps.py`
- Create: `apps/marketing/models.py`
- Create: `apps/marketing/tests/__init__.py`
- Create: `apps/marketing/tests/test_models.py`
- Create: `apps/marketing/migrations/0001_initial.py`
- Modify: `dtcall/settings.py`

**Step 1: Write failing model tests**

Cover `MarketingCampaign`, `AudienceSnapshot`, `AudienceMember`, `MarketingJourneyStep`, `OutreachTask`, `DeliveryAttempt`, `ChannelCredential`, `ChannelWebhookEvent`, `SuppressionEntry`, and `ConversationThread`. Test state transitions, idempotency uniqueness, suppression precedence, frozen audience membership and provider-message-ID requirements.

**Step 2: Verify RED**

Run: `python manage.py test apps.marketing.tests.test_models -v 2`

Expected: FAIL because the app does not exist.

**Step 3: Implement schema and migration**

Use explicit campaign and outreach state maps. A transition to `accepted` or later must require a non-empty provider message ID; manual/imported outcomes require a separately audited source type.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.marketing.tests.test_models -v 2`

Expected: PASS.

**Step 5: Commit**

```powershell
git add apps/marketing dtcall/settings.py
git commit -m "建立真实营销活动与渠道执行数据模型"
```

### Task 12: Encrypt credentials and define channel adapter contracts

**Files:**

- Create: `apps/marketing/channels/__init__.py`
- Create: `apps/marketing/channels/base.py`
- Create: `apps/marketing/channels/registry.py`
- Create: `apps/marketing/services/credentials.py`
- Create: `apps/marketing/tests/test_credentials.py`
- Modify: `.env.example`
- Modify: `docker-compose.yml`

**Step 1: Write failing security tests**

Test authenticated encryption/decryption, random nonce behavior, masked serialization, key rotation error handling, no secret in `repr`/logs, disabled channel without credentials, and normalized provider results.

**Step 2: Verify RED**

Run: `python manage.py test apps.marketing.tests.test_credentials -v 2`

Expected: FAIL because credential services do not exist.

**Step 3: Implement credential vault and contracts**

Use `cryptography` with an environment-provided `MARKETING_CREDENTIAL_KEY`. Store only encrypted JSON. Define `health_check`, `send`, `parse_webhook`, `capabilities`, typed provider IDs and retryable/permanent error classes. Never reuse plaintext `SystemConfiguration` for channel secrets.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.marketing.tests.test_credentials -v 2`

Expected: PASS.

**Step 5: Commit**

```powershell
git add apps/marketing .env.example docker-compose.yml
git commit -m "实现营销渠道凭证加密与适配器契约"
```

### Task 13: Implement real SMTP sending and delivery recording

**Files:**

- Create: `apps/marketing/channels/smtp.py`
- Create: `apps/marketing/services/rendering.py`
- Create: `apps/marketing/tests/test_smtp_channel.py`

**Step 1: Write failing tests against a local SMTP double**

Test connection validation, TLS mode, sender/header construction, text and HTML alternatives, deterministic message ID, unsubscribe headers, timeout classification, authentication failure, and accepted-result persistence.

**Step 2: Verify RED**

Run: `python manage.py test apps.marketing.tests.test_smtp_channel -v 2`

Expected: FAIL because `SMTPChannel` does not exist.

**Step 3: Implement SMTP adapter**

Use Python `smtplib` with explicit timeout and TLS settings. Return `accepted` only after the SMTP server accepts the recipient and return a provider/message ID. Redact recipient and server credentials in logs. Generate signed unsubscribe URLs tied to campaign and audience member.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.marketing.tests.test_smtp_channel -v 2`

Expected: PASS.

**Step 5: Commit**

```powershell
git add apps/marketing/channels/smtp.py apps/marketing/services/rendering.py apps/marketing/tests/test_smtp_channel.py
git commit -m "接入真实SMTP邮件发送与退订标识"
```

### Task 14: Add configurable SMS, SIP and WeCom HTTP adapters

**Files:**

- Create: `apps/marketing/channels/http_provider.py`
- Create: `apps/marketing/channels/sms.py`
- Create: `apps/marketing/channels/sip.py`
- Create: `apps/marketing/channels/wecom.py`
- Create: `apps/marketing/tests/test_http_channels.py`

**Step 1: Write failing local-provider tests**

Test request templates, HMAC/header authentication, provider-message-ID extraction, callback signature verification, replay rejection, status mapping, timeout/rate-limit retry behavior and permanent template/recipient errors.

**Step 2: Verify RED**

Run: `python manage.py test apps.marketing.tests.test_http_channels -v 2`

Expected: FAIL because adapters do not exist.

**Step 3: Implement provider-configurable adapters**

Support administrator-configured endpoint, method, headers, authentication mode, request template, response ID path, callback secret and status mapping. Add named presets only when official request signing is fully implemented and fixture-tested. A health check must perform a non-billable provider operation where available; otherwise mark the channel `configuration_valid` but `live_unverified` until a test send succeeds.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.marketing.tests.test_http_channels -v 2`

Expected: PASS against local doubles. Production live verification remains pending until real credentials are configured.

**Step 5: Commit**

```powershell
git add apps/marketing/channels apps/marketing/tests/test_http_channels.py
git commit -m "接入短信SIP与企微可配置真实渠道"
```

### Task 15: Build audience selection, journeys and the marketing worker

**Files:**

- Create: `apps/marketing/services/audience.py`
- Create: `apps/marketing/services/journey.py`
- Create: `apps/marketing/services/policy.py`
- Create: `apps/marketing/services/worker.py`
- Create: `apps/marketing/management/commands/run_marketing_worker.py`
- Create: `apps/marketing/tests/test_journey.py`
- Modify: `docker-compose.yml`

**Step 1: Write failing end-to-end domain tests**

Test qualified-pool-only audience selection, frozen audience, suppression/quiet hours/frequency limits, approved campaign requirement, idempotent task creation, send retry, positive reply cancellation, unsubscribe suppression, budget/complaint pause, lease recovery and truthful metrics.

**Step 2: Verify RED**

Run: `python manage.py test apps.marketing.tests.test_journey -v 2`

Expected: FAIL because journey services do not exist.

**Step 3: Implement policy-first orchestration**

Evaluate suppression and policy immediately before every send. Claim outreach tasks with leases, call one channel adapter, persist every attempt, and transition state only from normalized results. Add `--once` and polling options. Add a `marketing-worker` Compose service.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.marketing.tests.test_journey -v 2`

Expected: PASS.

Run: `python manage.py run_marketing_worker --once`

Expected: clean exit with no tasks.

**Step 5: Commit**

```powershell
git add apps/marketing docker-compose.yml
git commit -m "实现营销旅程编排与后台触达任务"
```

### Task 16: Connect AI research, scoring, content and reply classification

**Files:**

- Create: `apps/marketing/services/ai_marketing.py`
- Create: `apps/marketing/tests/test_ai_marketing.py`
- Modify: `apps/ai/services/business_scenarios.py`

**Step 1: Write failing structured-output tests**

Test dossier-grounded research, score bounds/reasons, content placeholders, unsupported-claim rejection, deterministic fallback when AI is unavailable, reply classes, and forced suppression for unsubscribe language.

**Step 2: Verify RED**

Run: `python manage.py test apps.marketing.tests.test_ai_marketing -v 2`

Expected: FAIL because the marketing AI service does not exist.

**Step 3: Implement the AI facade**

Use the existing configured AI client and business result conventions. Pass only authorized, minimal dossier fields. Require structured JSON and validate every output. Content claims must cite enterprise evidence or configured product knowledge; unsupported claims are removed. Local rules override AI for unsubscribe, complaints and hard policy outcomes.

**Step 4: Verify GREEN and AI regression**

Run: `python manage.py test apps.marketing.tests.test_ai_marketing apps.ai.tests -v 1`

Expected: PASS.

**Step 5: Commit**

```powershell
git add apps/marketing/services/ai_marketing.py apps/marketing/tests/test_ai_marketing.py apps/ai/services/business_scenarios.py
git commit -m "接入营销画像评分内容与回复识别"
```

### Task 17: Replace the simulated robot APIs and page

**Files:**

- Create: `apps/marketing/forms.py`
- Create: `apps/marketing/urls.py`
- Create: `apps/marketing/views.py`
- Create: `apps/marketing/tests/test_views.py`
- Modify: `dtcall/urls.py`
- Modify: `apps/customer/urls.py`
- Modify: `apps/customer/views.py`
- Modify: `templates/customer/ai_robot.html`

**Step 1: Write failing view tests**

Test channel masked configuration, validation checks, test-send status, campaign create/approve/pause/cancel, live funnel metrics, delivery attempt logs, webhook results, permissions and absence of the old fake follow-record execution.

**Step 2: Verify RED**

Run: `python manage.py test apps.marketing.tests.test_views -v 2`

Expected: FAIL against current `MarketingRobotService` behavior.

**Step 3: Implement marketing APIs**

Expose robot status as role readiness derived from AI configuration, worker heartbeat, qualified audience and channel readiness. Route old customer marketing URLs to compatibility views while removing `run_email_marketing`, `run_sms_marketing`, `run_wechat` and fake SIP task success behavior.

**Step 4: Rebuild the robot workbench**

Show research/scoring/content/channel/follow-up roles, configuration readiness, validation drawer, campaign controls, real delivery funnel, reply classes and errors. Keep compact operational styling and stable table/control dimensions.

**Step 5: Verify GREEN**

Run: `python manage.py test apps.marketing.tests.test_views apps.customer.tests -v 1`

Expected: PASS.

**Step 6: Commit**

```powershell
git add apps/marketing apps/customer/urls.py apps/customer/views.py dtcall/urls.py templates/customer/ai_robot.html
git commit -m "将AI营销机器人升级为真实活动工作台"
```

## Milestone C: Production Readiness

### Task 18: Add health, metrics, retention and operational commands

**Files:**

- Create: `apps/spider/management/commands/check_acquisition_readiness.py`
- Create: `apps/marketing/management/commands/check_marketing_readiness.py`
- Create: `apps/spider/management/commands/purge_source_documents.py`
- Create: `apps/marketing/management/commands/purge_marketing_payloads.py`
- Create: `apps/spider/tests/test_operations.py`
- Create: `apps/marketing/tests/test_operations.py`
- Modify: `README.md`
- Modify: `.env.example`

**Step 1: Write failing operations tests**

Test source/channel/worker readiness reports, nonzero exit on required failures, secret redaction, evidence retention, webhook payload retention and preservation of audit summaries.

**Step 2: Verify RED**

Run: `python manage.py test apps.spider.tests.test_operations apps.marketing.tests.test_operations -v 2`

Expected: FAIL because commands do not exist.

**Step 3: Implement commands and deployment documentation**

Document Worker services, credential key generation, connector allowlists, channel callbacks, data retention, first campaign approval, live test procedure and rollback. Readiness output must distinguish `ready`, `degraded`, `disabled`, and `blocked`.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.spider.tests.test_operations apps.marketing.tests.test_operations -v 2`

Expected: PASS.

**Step 5: Commit**

```powershell
git add apps/spider apps/marketing README.md .env.example
git commit -m "补充采集营销生产检查与数据保留机制"
```

### Task 19: Run full regression and browser acceptance

**Files:**

- Modify only files required by failures found during this task.
- Create regression tests before every bug fix.

**Step 1: Run static and migration checks**

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --plan
```

Expected: no system errors, no missing migrations, valid plan.

**Step 2: Run focused suites**

```powershell
python manage.py test apps.spider apps.marketing apps.customer apps.ai -v 1
```

Expected: PASS.

**Step 3: Run full suite**

Run: `python manage.py test -v 1`

Expected: PASS with no unexpected warnings.

**Step 4: Run browser acceptance with @playwright**

Start the local server on a free port and verify desktop and mobile layouts for:

- create target -> parsed preview -> queue -> progress -> cancel/retry;
- public pool completeness and enterprise dossier source drawer;
- channel configuration masking and validation;
- campaign creation, approval, pause and real funnel rendering;
- no overlapping controls, clipped labels or fake success messages.

Capture screenshots and inspect browser console/network errors.

**Step 5: Validate truthful external readiness**

Run:

```powershell
python manage.py check_acquisition_readiness
python manage.py check_marketing_readiness
```

Expected without external credentials: internal workers and fixture-tested parsers may be ready; SMS/SIP/WeCom and restricted live sources must report `disabled` or `live_unverified`, never successful.

Expected after administrator supplies real credentials and permitted endpoints: health checks and controlled test sends return provider identifiers/callbacks, then channels become `ready`.

**Step 6: Commit regression fixes**

```powershell
git add <only-files-changed-by-regression-fixes>
git commit -m "完成客户采集与营销自动化上线回归"
```

## Commercial Release Gate

Do not claim commercial production readiness until all conditions hold:

- Full automated test suite passes.
- Acquisition and marketing workers run independently with heartbeat and lease recovery.
- Every enabled source has documented permitted access, source health and rate limit.
- Reported 90%/70%/35% coverage metrics are calculated from real accepted records with visible denominators.
- At least one real channel passes configuration, controlled send and callback verification.
- Each additionally enabled SMS/SIP/WeCom provider has its own live credential test evidence.
- Suppression, unsubscribe, quiet hours, duplicate prevention and campaign pause thresholds pass acceptance tests.
- Production credential encryption key, callback URLs, retention policy, backups, monitoring and rollback procedure are configured.
