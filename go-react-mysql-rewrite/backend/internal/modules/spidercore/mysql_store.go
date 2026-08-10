package spidercore

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context) ([]Task, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT id,name,target_description,target_count,status,priority,COALESCE(created_by_id,0),DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM spider_acquisition_task ORDER BY updated_at DESC,id DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Task{}
	for rows.Next() {
		var item Task
		if err := rows.Scan(&item.ID, &item.Name, &item.TargetDescription, &item.TargetCount, &item.Status, &item.Priority, &item.CreatedByID, &item.CreatedAt, &item.UpdatedAt); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Task, error) {
	var item Task
	err := s.db.QueryRowContext(ctx, `SELECT id,name,target_description,target_count,status,priority,COALESCE(created_by_id,0),DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM spider_acquisition_task WHERE id=?`, id).Scan(&item.ID, &item.Name, &item.TargetDescription, &item.TargetCount, &item.Status, &item.Priority, &item.CreatedByID, &item.CreatedAt, &item.UpdatedAt)
	return item, err
}
func (s MySQLStore) Create(ctx context.Context, input TaskInput, actor int64) (Task, error) {
	if err := ValidTaskInput(input); err != nil {
		return Task{}, err
	}
	if input.Priority == 0 {
		input.Priority = 100
	}
	targetSpec, _ := json.Marshal(input.TargetSpec)
	sourceConfig, _ := json.Marshal(input.SourceConfig)
	result, err := s.db.ExecContext(ctx, `INSERT INTO spider_acquisition_task(name,target_description,target_count,target_spec,source_config,created_by_id,status,priority) VALUES(?,?,?,?,?,?,?,?)`, input.Name, input.TargetDescription, input.TargetCount, targetSpec, sourceConfig, nullID(actor), StatusDraft, input.Priority)
	if err != nil {
		return Task{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Task{}, err
	}
	return s.Get(ctx, id)
}
func (s MySQLStore) Action(ctx context.Context, id int64, action string, actor int64) (Task, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Task{}, err
	}
	defer tx.Rollback()
	var status string
	if err = tx.QueryRowContext(ctx, `SELECT status FROM spider_acquisition_task WHERE id=? FOR UPDATE`, id).Scan(&status); err != nil {
		return Task{}, err
	}
	next, err := actionTarget(status, action)
	if err != nil {
		return Task{}, err
	}
	var result sql.Result
	if action == "retry" {
		result, err = tx.ExecContext(ctx, `UPDATE spider_acquisition_task SET status=?,next_run_at=NOW(6),updated_at=NOW(6) WHERE id=?`, next, id)
	} else {
		result, err = tx.ExecContext(ctx, `UPDATE spider_acquisition_task SET status=?,updated_at=NOW(6) WHERE id=?`, next, id)
	}
	if err != nil {
		return Task{}, err
	}
	affected, err := result.RowsAffected()
	if err != nil || affected != 1 {
		return Task{}, errors.New("采集任务状态更新失败")
	}
	if next == StatusQueued {
		if _, err = tx.ExecContext(ctx, `INSERT INTO spider_acquisition_run(task_id,status,attempt,created_by_id) VALUES(?,?,?,?)`, id, runStatus(next), 1, nullID(actor)); err != nil {
			return Task{}, err
		}
	}
	if err = tx.Commit(); err != nil {
		return Task{}, err
	}
	return s.Get(ctx, id)
}
func nullID(id int64) any {
	if id > 0 {
		return id
	}
	return nil
}
func runStatus(status string) string {
	if status == StatusQueued {
		return "pending"
	}
	return status
}

var _ Store = MySQLStore{}

func scanProfile(row interface{ Scan(...any) error }) (EnterpriseProfile, error) {
	var item EnterpriseProfile
	err := row.Scan(&item.ID, &item.CustomerID, &item.Name, &item.NormalizedName, &item.UnifiedCreditCode, &item.LegalPerson, &item.RegisteredAddress, &item.Website, &item.FilingDomain, &item.Completeness, &item.Confidence, &item.MarketingEligible, &item.UpdatedAt)
	return item, err
}

const profileFields = "id,COALESCE(customer_id,0),name,normalized_name,COALESCE(unified_credit_code,''),legal_person,registered_address,website,filing_domain,completeness,confidence,marketing_eligible,DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s')"

func (s MySQLStore) ListProfiles(ctx context.Context) ([]EnterpriseProfile, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT "+profileFields+" FROM spider_enterprise_profile ORDER BY updated_at DESC,id DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []EnterpriseProfile{}
	for rows.Next() {
		item, err := scanProfile(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) getProfile(ctx context.Context, id int64) (EnterpriseProfile, error) {
	return scanProfile(s.db.QueryRowContext(ctx, "SELECT "+profileFields+" FROM spider_enterprise_profile WHERE id=?", id))
}
func (s MySQLStore) CreateProfile(ctx context.Context, input EnterpriseProfileInput) (EnterpriseProfile, error) {
	if err := ValidProfileInput(input); err != nil {
		return EnterpriseProfile{}, err
	}
	input.Name = strings.TrimSpace(input.Name)
	input.UnifiedCreditCode = NormalizeCreditCode(input.UnifiedCreditCode)
	input.FilingDomain = NormalizeDomain(input.FilingDomain)
	result, err := s.db.ExecContext(ctx, `INSERT INTO spider_enterprise_profile(customer_id,name,normalized_name,unified_credit_code,legal_person,registered_address,website,filing_domain,marketing_eligible,completeness,confidence) VALUES(?,?,?,?,?,?,?,?,?,?,?)`, nullID(input.CustomerID), input.Name, NormalizeCompanyName(input.Name), nullString(input.UnifiedCreditCode), strings.TrimSpace(input.LegalPerson), strings.TrimSpace(input.RegisteredAddress), strings.TrimSpace(input.Website), input.FilingDomain, input.MarketingEligible, 0, 0)
	if err != nil {
		return EnterpriseProfile{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return EnterpriseProfile{}, err
	}
	return s.getProfile(ctx, id)
}
func nullString(value string) any {
	if strings.TrimSpace(value) == "" {
		return nil
	}
	return value
}
func scanDocument(row interface{ Scan(...any) error }) (SourceDocument, error) {
	var item SourceDocument
	err := row.Scan(&item.ID, &item.SourceKey, &item.SourceURL, &item.SourceRecordKey, &item.IdentityHash, &item.ContentHash, &item.Status, &item.ContentText, &item.ObservedAt, &item.CreatedAt)
	return item, err
}

const documentFields = "id,source_key,source_url,source_record_key,identity_hash,content_hash,status,content_text,DATE_FORMAT(observed_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s')"

func (s MySQLStore) ListDocuments(ctx context.Context) ([]SourceDocument, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT "+documentFields+" FROM spider_source_document ORDER BY observed_at DESC,id DESC LIMIT 100")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []SourceDocument{}
	for rows.Next() {
		item, err := scanDocument(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) CreateDocument(ctx context.Context, input SourceDocumentInput) (SourceDocument, error) {
	if err := ValidDocumentInput(input); err != nil {
		return SourceDocument{}, err
	}
	if strings.TrimSpace(input.ContentHash) == "" {
		sum := sha256.Sum256([]byte(input.ContentText))
		input.ContentHash = fmt.Sprintf("%x", sum[:])
	}
	identity := BuildDocumentIdentity(input.SourceKey, input.SourceURL, input.SourceRecordKey, input.ContentHash)
	result, err := s.db.ExecContext(ctx, `INSERT INTO spider_source_document(source_key,source_url,source_record_key,identity_hash,content_hash,status,content_text,observed_at) VALUES(?,?,?,?,?,'fetched',?,NOW(6)) ON DUPLICATE KEY UPDATE content_text=VALUES(content_text),status='fetched',observed_at=NOW(6),updated_at=NOW(6),id=LAST_INSERT_ID(id)`, strings.TrimSpace(input.SourceKey), strings.TrimSpace(input.SourceURL), strings.TrimSpace(input.SourceRecordKey), identity, input.ContentHash, input.ContentText)
	if err != nil {
		return SourceDocument{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return SourceDocument{}, err
	}
	return scanDocument(s.db.QueryRowContext(ctx, "SELECT "+documentFields+" FROM spider_source_document WHERE id=?", id))
}
func (s MySQLStore) ListPublicRecords(ctx context.Context, profileID int64) ([]PublicRecord, error) {
	query := `SELECT id,profile_id,category,title,COALESCE(DATE_FORMAT(record_date,'%Y-%m-%d'),''),COALESCE(source_document_id,0),counterparty,content,extra_fields,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s') FROM spider_enterprise_public_record`
	args := []any{}
	if profileID > 0 {
		query += " WHERE profile_id=?"
		args = append(args, profileID)
	}
	query += " ORDER BY record_date DESC,id DESC LIMIT 500"
	rows, err := s.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []PublicRecord{}
	for rows.Next() {
		var v PublicRecord
		var raw []byte
		if err := rows.Scan(&v.ID, &v.ProfileID, &v.Category, &v.Title, &v.RecordDate, &v.SourceDocumentID, &v.Counterparty, &v.Content, &raw, &v.CreatedAt); err != nil {
			return nil, err
		}
		_ = json.Unmarshal(raw, &v.ExtraFields)
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreatePublicRecord(ctx context.Context, in PublicRecordInput) (PublicRecord, error) {
	if err := ValidPublicRecordInput(in); err != nil {
		return PublicRecord{}, err
	}
	extraFields, err := json.Marshal(in.ExtraFields)
	if err != nil {
		return PublicRecord{}, err
	}
	result, err := s.db.ExecContext(ctx, `INSERT INTO spider_enterprise_public_record(profile_id,category,title,record_date,source_document_id,counterparty,content,extra_fields) VALUES(?,?,?,?,?,?,?,?)`, in.ProfileID, in.Category, in.Title, nullString(in.RecordDate), nullID(in.SourceDocumentID), in.Counterparty, in.Content, extraFields)
	if err != nil {
		return PublicRecord{}, err
	}
	id, _ := result.LastInsertId()
	values, err := s.ListPublicRecords(ctx, in.ProfileID)
	for _, v := range values {
		if v.ID == id {
			return v, err
		}
	}
	return PublicRecord{}, errors.New("公开记录创建失败")
}

func (s MySQLStore) DossierByCustomer(ctx context.Context, customerID int64) (EnterpriseProfile, DossierRecords, error) {
	profile, err := scanProfile(s.db.QueryRowContext(ctx, "SELECT "+profileFields+" FROM spider_enterprise_profile WHERE customer_id=?", customerID))
	if err != nil {
		return EnterpriseProfile{}, nil, err
	}
	records, err := s.ListDossierRecords(ctx, profile.ID, "")
	if err != nil {
		return EnterpriseProfile{}, nil, err
	}
	// Keep generic records collected by pre-detail-table deployments readable.
	legacy, err := s.ListPublicRecords(ctx, profile.ID)
	if err != nil {
		return EnterpriseProfile{}, nil, err
	}
	for _, record := range legacy {
		if !dossierSection(record.Category) || record.Category == "evidence" {
			continue
		}
		fields := map[string]any{}
		for _, field := range dossierSectionFields[record.Category] {
			fields[field] = fieldValue(record.ExtraFields, field)
		}
		if titleField := dossierTitleField(record.Category); titleField != "" && fields[titleField] == nil {
			fields[titleField] = record.Title
		}
		records[record.Category] = append(records[record.Category], DossierRecord{
			ID: record.ID, ProfileID: record.ProfileID, Section: record.Category, SourceDocumentID: record.SourceDocumentID,
			SourceKey: stringField(record.ExtraFields, "source_key"), SourceRecordKey: stringField(record.ExtraFields, "source_record_key"),
			SourceURL: safeDossierURL(stringField(record.ExtraFields, "source_url")), ObservedAt: record.CreatedAt, Fields: fields,
		})
	}
	return profile, records, nil
}

func dossierTitleField(section string) string {
	switch section {
	case "contacts", "people", "shareholders", "certificates", "digital_products", "ip_assets":
		return "name"
	case "tenders":
		return "project_name"
	case "evidence":
		return "field_value"
	}
	return "title"
}
func (s MySQLStore) Resolve(ctx context.Context, input ResolutionInput, actor int64) (ResolutionResult, error) {
	profiles, err := s.ListProfiles(ctx)
	if err != nil {
		return ResolutionResult{}, err
	}
	result := ResolveEnterprise(profiles, input)
	if result.Status == ResolutionNew {
		profile, err := s.CreateProfile(ctx, EnterpriseProfileInput{CustomerID: input.CustomerID, Name: input.Name, UnifiedCreditCode: input.UnifiedCreditCode, LegalPerson: input.LegalPerson, RegisteredAddress: input.RegisteredAddress, FilingDomain: input.FilingDomain})
		if err != nil {
			return ResolutionResult{}, err
		}
		result.Status, result.Profile, result.Score, result.Reason = ResolutionMatched, &profile, 1, "new_profile_created"
		return result, nil
	}
	if result.Status != ResolutionNeedsReview {
		return result, nil
	}
	payload, _ := json.Marshal(input)
	candidateID := int64(0)
	if result.Profile != nil {
		candidateID = result.Profile.ID
	}
	inserted, err := s.db.ExecContext(ctx, `INSERT INTO spider_resolution_review(source_document_id,candidate_profile_id,identity_json,status,reason,score,hard_conflict,created_by_id) VALUES(?,?,?,?,?,?,?,?)`, nullID(input.SourceDocumentID), nullID(candidateID), payload, "pending", result.Reason, result.Score, result.HardConflict, nullID(actor))
	if err != nil {
		return ResolutionResult{}, err
	}
	id, _ := inserted.LastInsertId()
	result.ReviewID = id
	return result, nil
}
func scanReview(row interface{ Scan(...any) error }) (ResolutionReview, error) {
	var item ResolutionReview
	var payload []byte
	err := row.Scan(&item.ID, &item.Status, &item.Reason, &item.Score, &item.HardConflict, &item.CandidateProfileID, &item.ResolvedProfileID, &payload, &item.CreatedAt, &item.ResolvedAt)
	if err == nil {
		_ = json.Unmarshal(payload, &item.Identity)
	}
	return item, err
}

const reviewFields = "id,status,reason,score,hard_conflict,COALESCE(candidate_profile_id,0),COALESCE(resolved_profile_id,0),identity_json,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),COALESCE(DATE_FORMAT(resolved_at,'%Y-%m-%d %H:%i:%s'),'')"

func (s MySQLStore) ListReviews(ctx context.Context) ([]ResolutionReview, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT "+reviewFields+" FROM spider_resolution_review ORDER BY CASE status WHEN 'pending' THEN 0 ELSE 1 END,created_at DESC,id DESC LIMIT 100")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []ResolutionReview{}
	for rows.Next() {
		item, err := scanReview(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) ReviewAction(ctx context.Context, id int64, input ReviewActionInput, actor int64) (ResolutionReview, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return ResolutionReview{}, err
	}
	defer tx.Rollback()
	var review ResolutionReview
	var payload []byte
	err = tx.QueryRowContext(ctx, "SELECT "+reviewFields+" FROM spider_resolution_review WHERE id=? FOR UPDATE", id).Scan(&review.ID, &review.Status, &review.Reason, &review.Score, &review.HardConflict, &review.CandidateProfileID, &review.ResolvedProfileID, &payload, &review.CreatedAt, &review.ResolvedAt)
	if err != nil {
		return ResolutionReview{}, err
	}
	_ = json.Unmarshal(payload, &review.Identity)
	if review.Status != "pending" {
		return ResolutionReview{}, errors.New("复核已处理")
	}
	action := strings.ToLower(strings.TrimSpace(input.Action))
	if action == "reject" {
		_, err = tx.ExecContext(ctx, `UPDATE spider_resolution_review SET status='rejected',resolved_by_id=?,resolved_at=NOW(6) WHERE id=?`, nullID(actor), id)
	} else if action == "approve" {
		profileID := input.ProfileID
		if profileID == 0 {
			profile, err := s.CreateProfile(ctx, EnterpriseProfileInput{CustomerID: review.Identity.CustomerID, Name: review.Identity.Name, UnifiedCreditCode: review.Identity.UnifiedCreditCode, LegalPerson: review.Identity.LegalPerson, RegisteredAddress: review.Identity.RegisteredAddress, FilingDomain: review.Identity.FilingDomain})
			if err != nil {
				return ResolutionReview{}, err
			}
			profileID = profile.ID
		}
		_, err = tx.ExecContext(ctx, `UPDATE spider_resolution_review SET status='approved',resolved_profile_id=?,resolved_by_id=?,resolved_at=NOW(6) WHERE id=?`, profileID, nullID(actor), id)
	} else {
		return ResolutionReview{}, errors.New("复核操作无效")
	}
	if err != nil {
		return ResolutionReview{}, err
	}
	if err = tx.Commit(); err != nil {
		return ResolutionReview{}, err
	}
	return scanReview(s.db.QueryRowContext(ctx, "SELECT "+reviewFields+" FROM spider_resolution_review WHERE id=?", id))
}
