# Enterprise Intellectual Property Expansion Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add structured software copyright, patent, trademark, and global/domestic App marketplace data to automatic customer acquisition and customer detail search.

**Architecture:** Keep the existing generic IP and digital-product records for compatibility, while introducing four specialized `EnterpriseRecord` child models. The website connector emits four new record collections, customer ingestion upserts them by stable public identifiers, and a data migration copies classifiable historical records without deleting source rows.

**Tech Stack:** Django 5.2 models and migrations, BeautifulSoup website connector, Django TestCase, server-rendered Layui templates, Playwright browser verification.

---

### Task 1: Parse Four Specialized Public Record Types

**Files:**
- Modify: `apps/spider/tests/test_website_connector.py`
- Modify: `apps/spider/connectors/website.py`

**Step 1: Write the failing parser test**

Extend the comprehensive public HTML fixture with `software-copyright`, `patent`, `trademark`, `app-store`, and `mobile-app` blocks. Assert the connector returns:

- `software_copyrights` with registration number, version, owner, dates, status, and extra fields.
- `patents` with application/publication numbers, type, dates, applicant, inventor, legal status, IPC, and extra fields.
- `trademarks` with application/registration numbers, class, dates, applicant, status, image URL, and extra fields.
- `app_store_listings` with package ID, platform, marketplace, developer, category, version, dates, downloads, rating, status, URL, and extra fields.

**Step 2: Run the parser test and verify RED**

Run:

```powershell
python manage.py test apps.spider.tests.test_website_connector.WebsiteConnectorTests.test_extracts_comprehensive_enterprise_profile_from_public_html --verbosity 1 --keepdb
```

Expected: FAIL because the four record collections do not exist.

**Step 3: Implement minimal parsing**

Add explicit record type maps and four parser methods. Use `_record_value`, `_record_heading`, and `_enterprise_labeled_pairs`; preserve labels not consumed by the normalized schema in `extra_fields`.

**Step 4: Run the parser test and verify GREEN**

Run the command from Step 2. Expected: PASS.

### Task 2: Persist Specialized Records

**Files:**
- Modify: `apps/customer/tests.py`
- Modify: `apps/spider/models.py`
- Create: `apps/spider/migrations/0008_enterprise_specialized_assets.py`
- Modify: `apps/customer/views.py`

**Step 1: Write the failing ingestion test**

Extend `test_public_website_import_persists_comprehensive_enterprise_profile` with all four collections. Assert each specialized model is created once with parsed dates and identifiers; run the same import twice and assert counts remain one.

**Step 2: Run the ingestion test and verify RED**

Run:

```powershell
python manage.py test apps.customer.tests.SpiderTaskActionDataCollectionTests.test_public_website_import_persists_comprehensive_enterprise_profile --verbosity 1 --keepdb
```

Expected: FAIL because the specialized models do not exist.

**Step 3: Add models and schema migration**

Create:

- `EnterpriseSoftwareCopyright`
- `EnterprisePatent`
- `EnterpriseTrademark`
- `EnterpriseAppStoreListing`

Each model inherits `EnterpriseRecord`, includes `extra_fields`, and defines an index matching its dominant query key.

**Step 4: Add ingestion upserts**

Import the four models in `_save_public_website_records`, parse dates through the existing helper, normalize dictionaries and strings, and upsert using:

- Software copyright: registration number, otherwise name and version.
- Patent: application number, otherwise name and publication number.
- Trademark: application or registration number, otherwise name and international class.
- App listing: marketplace and package ID, otherwise marketplace and application name.

**Step 5: Generate/check migration and verify GREEN**

Run:

```powershell
python manage.py makemigrations spider
python manage.py test apps.customer.tests.SpiderTaskActionDataCollectionTests.test_public_website_import_persists_comprehensive_enterprise_profile --verbosity 1 --keepdb
```

Expected: migration created and test PASS.

### Task 3: Migrate Historical Generic Records

**Files:**
- Modify: `apps/customer/tests.py`
- Create: `apps/spider/migrations/0009_migrate_specialized_assets.py`

**Step 1: Write the failing migration test**

Create generic IP rows for software copyright, patent, trademark, an unknown IP type, an App digital product, and a small-program digital product. Invoke the migration function twice and assert:

- Three IP rows and one App row are copied once.
- Unknown IP and small program rows are not guessed into specialized tables.
- Generic source rows remain untouched.

**Step 2: Run the migration test and verify RED**

Run:

```powershell
python manage.py test apps.customer.tests.SpecializedEnterpriseAssetMigrationTests --verbosity 1 --keepdb
```

Expected: FAIL because migration `0009` does not exist.

**Step 3: Implement idempotent data migration**

Use historical models through `apps.get_model`. Classify by normalized `asset_type` and `product_type`; use `get_or_create` identities and copy source URL, observed time, name, registration number, status, and available generic fields. Do not delete or mutate source records.

**Step 4: Run migration test and verify GREEN**

Run the command from Step 2. Expected: PASS.

### Task 4: Show Searchable Specialized Tables

**Files:**
- Modify: `apps/customer/tests.py`
- Modify: `apps/customer/views.py`
- Modify: `templates/customer/customer_detail.html`

**Step 1: Write the failing detail-page test**

Create one record of each specialized model. Assert context querysets and rendered text include dedicated section titles, identifiers, dates, marketplace/platform, ratings, source links, and table headers. Assert classified generic rows are absent from generic sections while unknown rows remain visible.

**Step 2: Run detail test and verify RED**

Run:

```powershell
python manage.py test apps.customer.tests.CustomerListCustomFieldValueTests.test_customer_detail_displays_specialized_intellectual_property --verbosity 1 --keepdb
```

Expected: FAIL because context and tables are missing.

**Step 3: Add context querysets and compatibility filters**

Query the four new models ordered by their relevant dates. Filter clearly classified software copyright, patent, and trademark rows from generic IP; filter clear mobile application rows from generic digital products.

**Step 4: Add responsive tables**

Render four independent tables under enterprise public records. Use source links and the existing `.enterprise-records-scroll` wrapper for wide patent, trademark, and App tables.

**Step 5: Run detail test and verify GREEN**

Run the command from Step 2. Expected: PASS.

### Task 5: Track Website Filing History and DNS/IP Snapshots

**Files:**
- Modify: `apps/spider/tests/test_website_connector.py`
- Modify: `apps/customer/tests.py`
- Modify: `apps/spider/models.py`
- Create: `apps/spider/migrations/0010_enterprise_website_resolution.py`
- Modify: `apps/customer/views.py`
- Modify: `templates/customer/customer_detail.html`

**Step 1: Write failing parser and ingestion tests**

Add current filing, historical filing, and DNS resolution fixtures. Assert extraction of filing subject, public website contact, review/change/expiry dates, current/history flag, IP version, operator, region, and resolved-at timestamp. Assert repeated imports do not duplicate rows.

**Step 2: Run tests to verify RED**

```powershell
python manage.py test apps.spider.tests.test_website_connector.WebsiteConnectorTests.test_extracts_comprehensive_enterprise_profile_from_public_html apps.customer.tests.SpiderTaskActionDataCollectionTests.test_public_website_import_persists_comprehensive_enterprise_profile --verbosity 1 --keepdb
```

Expected: FAIL because filing history fields and resolution collections/models are missing.

**Step 3: Add resolution model and extend filing model**

Extend `EnterpriseFiling` with filing subject, public responsible person/contact, lifecycle dates, current/history marker, change type, and `extra_fields`. Create `EnterpriseWebsiteResolution` with domain, IP, IP version, operator, country/region/province/city, current marker, resolved-at, and `extra_fields`. Generate `0010` after the specialized asset migrations.

**Step 4: Add parser and upsert paths**

Parse the new record types without replacing existing filing parsing. Upsert filing history by domain, filing number, status date, and source; upsert resolution snapshots by domain, IP, resolved-at, and source. Preserve non-empty fields on refresh.

**Step 5: Run tests to verify GREEN**

Run the commands from Step 2. Expected: PASS with one current filing, one historical filing, and at least two IP snapshots.

### Task 6: Show Website Filing and Resolution Tables

**Files:**
- Modify: `apps/customer/tests.py`
- Modify: `apps/customer/views.py`
- Modify: `templates/customer/customer_detail.html`

**Step 1: Write the failing detail assertion**

Assert dedicated table headings for current filings, historical filings, responsible person, IP address, IP version, operator, region, and resolved-at. Assert both current and historical domains are visible.

**Step 2: Implement context and responsive tables**

Expose current filing, historical filing, and resolution querysets separately. Render three tables with the existing local horizontal-scroll wrapper.

**Step 3: Verify the detail page**

Run the focused detail test and confirm all columns render without page-level horizontal overflow at desktop and mobile widths.

### Task 7: End-to-End Acquisition and Browser Verification

**Files:**
- Modify ignored runtime fixture: `runtime/e2e_auto_customer.py`
- Modify ignored browser check: `runtime/e2e_customer_detail_page.mjs`

**Step 1: Extend the public fixture**

Add one software copyright, patent, trademark, Huawei listing, Apple App Store listing, Google Play listing, current filing, historical filing, IPv4 resolution, and IPv6 resolution. Print customer ID and per-model counts.

**Step 2: Apply migrations and execute acquisition**

Run:

```powershell
python manage.py migrate
python runtime/e2e_auto_customer.py
```

Expected: one new customer, one record for each IP category, three App listing records, current and historical filings, two IP snapshots, and no customer remark.

**Step 3: Restart the local server**

Run the project at `http://127.0.0.1:8000` with `--noreload` so model and template changes are loaded.

**Step 4: Verify desktop and mobile**

Run:

```powershell
node runtime/e2e_customer_detail_page.mjs <customer-id>
```

Expected: all intellectual-property, App market, filing-history, and IP-resolution sections are visible; no generated remark, duplicate generic display, or page-level horizontal overflow.

### Task 8: Regression, Migration, and Commit

**Files:**
- Verify all modified project files.

**Step 1: Run focused regression suite**

```powershell
python manage.py test apps.spider.tests.test_website_connector apps.customer.tests.SpiderTaskActionDataCollectionTests apps.customer.tests.CustomerListCustomFieldValueTests apps.customer.tests.PublicProfileCustomerBackfillTests apps.customer.tests.SpecializedEnterpriseAssetMigrationTests --verbosity 0 --keepdb
```

Expected: all tests PASS.

**Step 2: Run project checks**

```powershell
python manage.py check
python manage.py makemigrations spider customer --check --dry-run
git diff --check
```

Expected: no system issues, no missing spider/customer migrations, and no whitespace errors.

**Step 3: Review and commit**

Stage only project source, tests, migrations, templates, and plan documents. Do not stage runtime files, screenshots, or logs.

```powershell
git commit -m "扩展企业知识产权与应用市场数据"
```
