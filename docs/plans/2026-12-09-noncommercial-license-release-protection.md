# Noncommercial License and Release Protection Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add an internal development/evaluation/testing license and commercial deployment authorization while keeping local source and local development plaintext, and protecting both the final Docker image and offline update ZIP.

**Architecture:** Keep the current Django source and Ed25519 deployment authorization as the development and compatibility layer. During release, copy the repository to a temporary staging tree, protect selected authorization, deployment identity, telemetry, and acquisition entry modules, and sign a normalized protection manifest. Docker and ZIP consume the same staging builder. Final artifacts contain no protected plaintext source, bytecode backup, staging tree, or signing private key.

**Tech Stack:** Python 3.11, Django 5.2, Docker multi-stage build, a release-only protection tool after platform/license validation, Ed25519, SHA-256, existing release scripts, and Django tests.

---

## Constraints

- Existing uncommitted business changes are unrelated and must not be reset, overwritten, or staged.
- Protection tooling is release-build-only and must not become a local runtime dependency.
- Missing tooling, signing key, compatible runtime, or import self-check must fail the release build. Never silently fall back to plaintext output.
- AI modification and reverse engineering restrictions belong in the license/contract. Runtime protection raises cost but cannot absolutely prevent changes by a server administrator.
- Never place signing private keys, website credentials, or one-time release authorization codes in source, images, packages, logs, or persistent environment configuration.

### Task 1: Define the license and commercial boundary

Files: LICENSE, README.md, docs/legal/DTCall-internal-development-license.md, scripts/test_license_metadata.py.

1. Write a failing metadata test requiring a root license, no MIT claim in the current license section, and explicit permission for internal development/evaluation/testing plus authorization requirements for production, external service, paid delivery, and customer deployment.
2. Run python -m unittest scripts.test_license_metadata -v; expect failure because the root LICENSE is absent and README still says MIT.
3. Add a custom source-available internal development license. Preserve copyright and third-party notices. Prohibit unlicensed production, external service, paid delivery, customer deployment, removal of protection/authorization notices, and circumvention. State that prior MIT releases are not retroactively revoked and commercial rights require a separate agreement.
4. Update README to say source available/internal development license. Keep optional telemetry separate from commercial authorization.
5. Run the metadata test and expect PASS.
6. Commit with the Chinese message: 明确内部开发许可与商业授权边界.

### Task 2: Create one release-protection staging contract

Files: scripts/release_protection.py, scripts/build_release_zip.py, scripts/test_release_protection.py.

1. Write failing tests for a protected-module manifest, tracked-file-only copying, exclusion of .merge-backup, dist, runtime data and local secrets, and hard failure when the protection tool is unavailable.
2. Run python -m unittest scripts.test_release_protection -v; expect failure because no shared staging builder exists.
3. Define one explicit protected list covering apps/system/deployment.py, the deployment middleware/views, telemetry command, deployment statistics, and acquisition-worker authorization entry.
4. Implement build_protected_tree(source_root, staging_root, ...), cleanup of protected source/bytecode/__pycache__, staging backup removal, normalized manifest generation, and no-plaintext assertions.
5. Change the ZIP builder to copy tracked files to staging and call this function before adding VERSION, BUILD, manifests, scripts, voice models, and checksums.
6. Run the focused tests and expect PASS.
7. Commit with: 增加统一发行保护构建流程.

### Task 3: Build protected modules and sign the manifest

Files: scripts/release_protection.py, requirements-release.txt, scripts/test_release_protection_runtime.py.

1. Validate the selected protection tool on Python 3.11/Linux x86_64, including runtime loader, output layout, commercial use, and redistribution terms.
2. Write failing runtime tests requiring protected imports, no protected plaintext source/bytecode, a clear missing-runtime error, and rejection after a protected file changes.
3. Integrate the tool only against staging. Record tool version, Python ABI, platform, source revision, build, protected paths, output paths, and SHA-256 values.
4. Sign the normalized manifest with a release key read only from a controlled local environment or hidden input. Fail if absent; never log or package it.
5. Add import self-checks for deployment authorization, middleware, views, statistics, and acquisition authorization. Delete staging on failure.
6. Run the runtime tests and commit with: 实现发行模块保护与清单签名.

### Task 4: Add internal/commercial authorization claims

Files: apps/system/deployment.py, apps/system/middleware/deployment_license.py, apps/system/deployment_license_views.py, apps/system/tests_deployment.py.

1. Write failing tests for internal licenses in development/evaluation/test mode, commercial licenses in production, invalid purpose/binding, expiration, revocation, clock rollback, signature tampering, and telemetry independence.
2. Run python manage.py test apps.system.tests_deployment -v 2; expect failure because current claims have no purpose and production distinction.
3. Extend signed claims with purpose/version/features while keeping strict field and signature validation. Centralize decisions in license_status()/writes_allowed().
4. Make direct licensing and browser relay verify the same claims. Do not accept production authorization from DEBUG, an environment flag, request data, or a local database edit.
5. Keep read-only query/export and renewal paths. Reuse writes_allowed() for HTTP, WebSocket, scheduled, and worker writes.
6. Run system, messaging, and workforce tests and commit with: 接入内部与商业授权状态校验.

### Task 5: Protect telemetry and acquisition entry points

Files: deployment statistics/telemetry and acquisition worker entry files plus their existing tests.

1. Write tests for valid internal/test and commercial paths, invalid/expired authorization before acquisition, telemetry opt-out/deletion retry, and separation of telemetry consent from business authorization.
2. Run targeted tests and expect failure because acquisition has no shared commercial guard.
3. Add one shared capability check to the existing deployment authorization module; do not duplicate signature parsing.
4. Check authorization before an acquisition worker claims a task. On failure, safely stop/skip and log only a reason category.
5. Keep statistics conditional on explicit consent; protection must not make telemetry mandatory.
6. Run targeted tests and commit with: 保护部署统计与采集任务入口.

### Task 6: Build a protected final Docker image

Files: Dockerfile, Dockerfile.release, docker-compose.yml, .dockerignore, scripts/test_release_image.py.

1. Write image checks for absence of protected source/bytecode, .git, staging backups, and signing key; presence of protected runtime, public key, manifest, VERSION/BUILD, and successful Django checks.
2. Run python scripts/test_release_image.py --image dtcall-protected:test; expect failure because the current Dockerfile copies the repository as plaintext.
3. Add a release builder stage that installs release-only tooling, copies source to temporary staging, calls the shared protection builder, runs self-checks, and signs the manifest.
4. Add a final stage that copies only protected staging output, runtime dependencies, public verification material, and required assets. Never copy source, keys, or staging directories.
5. Keep local development plaintext. Point every official Compose application service to the release target.
6. Run the Docker build and image check, then commit with: 保护正式Docker镜像构建结果.

### Task 7: Make the offline ZIP use the same protected tree

Files: scripts/build_release_zip.py, scripts/bootstrap_update_agent.sh, package tests, scripts/test_release_package_protection.py.

1. Write tests requiring manifest.json, VERSION, BUILD, signed protection manifest, checksums, no protected plaintext/bytecode backup, and refusal on tampering or version mismatch.
2. Run the package tests and expect failure because the current builder copies tracked source directly.
3. Integrate the shared staging builder before package metadata and checksums. Include protection tool/runtime metadata and protected paths in manifest.json.
4. Make bootstrap verify the signed manifest, protected output, no-plaintext rules, checksums, VERSION, and BUILD before replacement. Never fall back to plaintext.
5. Preserve voice-model verification, database backup, abort-before-replacement behavior, and rollback semantics.
6. Run package and update-agent tests and commit with: 让离线更新包使用受保护发行树.

### Task 8: Add CI-safe validation and complete acceptance

Files: README.md, .github/workflows/ci.yml, docs/release-protection.md.

1. Add CI checks for license metadata, protected-module list, Docker release target, plaintext rejection rules, and package manifest structure. CI must not upload to the official site or receive release keys.
2. Document platform/Python compatibility, local plaintext development, protected Docker/ZIP delivery, key handling, update/rollback behavior, and known limits.
3. Run the unit tests, focused Django tests, python manage.py check --deploy, docker compose config --quiet, the release Docker build, and the final image check. Expect no protected plaintext, no private-key leak, and no old plaintext fallback.
4. Generate Chinese release notes and the update package under dist/releases/ only after validation. Ask for the current one-time official publishing authorization code before any website release attempt.
5. Commit with: 补充发行保护验收与交付说明.

## Completion criteria

- Local source and development remain plaintext, editable, testable, and debuggable.
- Official Docker and offline ZIP use the same protection list and staging result.
- Final artifacts contain no protected plaintext source, bytecode backup, staging backup, or private key.
- Internal development/evaluation/testing and commercial production boundaries are signed, tested, and auditable.
- Expiration, revocation, binding mismatch, clock rollback, tampering, offline degradation, update failure, and rollback have regression coverage.
- Telemetry remains optional, revocable, and deletable and is not silently enabled by commercial licensing.
- Existing unrelated worktree changes are preserved and excluded from commits.
- Build, package validation, and official website publishing remain separate; no official publishing occurs without the current one-time authorization code.
