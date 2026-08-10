package spidercore

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"net/url"
	"strconv"
	"strings"
)

type dossierDefinition struct {
	table    string
	fields   []string
	required []string
	orderBy  string
}

var dossierDefinitions = map[string]dossierDefinition{
	"contacts":         {"spider_enterprise_contact", []string{"name", "position", "phone", "email", "type", "public_purpose", "verification_status", "confidence"}, nil, "COALESCE(r.observed_at,r.created_at) DESC,r.id DESC"},
	"people":           {"spider_enterprise_key_person", []string{"name", "position"}, []string{"name"}, "COALESCE(r.observed_at,r.created_at) DESC,r.id DESC"},
	"shareholders":     {"spider_enterprise_shareholder", []string{"name", "ownership_ratio", "subscribed_capital"}, []string{"name"}, "COALESCE(r.observed_at,r.created_at) DESC,r.id DESC"},
	"tenders":          {"spider_enterprise_tender", []string{"project_name", "tender_date", "purchaser", "winning_bidder", "amount", "contact_name", "contact_phone"}, []string{"project_name"}, "r.tender_date DESC,r.id DESC"},
	"jobs":             {"spider_enterprise_job_posting", []string{"title", "salary", "education", "experience", "location", "status"}, []string{"title"}, "COALESCE(r.observed_at,r.created_at) DESC,r.id DESC"},
	"news":             {"spider_enterprise_news", []string{"title", "published_at", "sentiment", "risk_tag"}, []string{"title"}, "r.published_at DESC,r.id DESC"},
	"ip_assets":        {"spider_enterprise_ip_asset", []string{"asset_type", "name", "registration_number", "status"}, []string{"asset_type", "name"}, "COALESCE(r.observed_at,r.created_at) DESC,r.id DESC"},
	"filings":          {"spider_enterprise_filing", []string{"website_name", "domain", "filing_number", "status", "filing_subject", "subject_type", "responsible_person", "responsible_phone", "responsible_email", "first_filed_date", "review_date", "change_date", "expiry_date", "is_current", "change_type"}, []string{"domain"}, "COALESCE(r.observed_at,r.created_at) DESC,r.id DESC"},
	"financing":        {"spider_enterprise_financing", []string{"round", "financing_date", "amount", "investor_name"}, nil, "r.financing_date DESC,r.id DESC"},
	"certificates":     {"spider_enterprise_certificate", []string{"name", "certificate_number", "valid_from", "valid_until", "status"}, []string{"name"}, "r.valid_until DESC,r.id DESC"},
	"digital_products": {"spider_enterprise_digital_product", []string{"product_type", "name", "public_url", "public_account", "status"}, []string{"product_type", "name"}, "COALESCE(r.observed_at,r.created_at) DESC,r.id DESC"},
}

func (s MySQLStore) ListDossierRecords(ctx context.Context, profileID int64, section string) (DossierRecords, error) {
	if section != "" {
		if _, ok := dossierDefinitions[section]; !ok {
			return nil, errors.New("未知的企业档案明细分组")
		}
	}
	result := DossierRecords{}
	for name, definition := range dossierDefinitions {
		if section != "" && section != name {
			continue
		}
		items, err := s.listDossierSection(ctx, profileID, name, definition)
		if err != nil {
			return nil, err
		}
		result[name] = items
	}
	if section == "" {
		evidence, err := s.listEvidence(ctx, profileID)
		if err != nil {
			return nil, err
		}
		result["evidence"] = evidence
	}
	return result, nil
}

func (s MySQLStore) listDossierSection(ctx context.Context, profileID int64, section string, definition dossierDefinition) ([]DossierRecord, error) {
	selectors := []string{"r.id", "r.profile_id", "COALESCE(r.source_document_id,0)", "COALESCE(d.source_key,'')", "COALESCE(r.source_record_key,'')", "COALESCE(r.source_url,'')", "COALESCE(DATE_FORMAT(r.observed_at,'%Y-%m-%dT%H:%i:%s'),'')"}
	for _, field := range definition.fields {
		selectors = append(selectors, "CAST(r."+field+" AS CHAR)")
	}
	query := "SELECT " + strings.Join(selectors, ",") + " FROM " + definition.table + " r LEFT JOIN spider_source_document d ON d.id=r.source_document_id"
	args := []any{}
	if profileID > 0 {
		query += " WHERE r.profile_id=?"
		args = append(args, profileID)
	}
	query += " ORDER BY " + definition.orderBy
	rows, err := s.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []DossierRecord{}
	for rows.Next() {
		value, err := scanDossierRecord(rows, section, definition.fields)
		if err != nil {
			return nil, err
		}
		items = append(items, value)
	}
	return items, rows.Err()
}

func scanDossierRecord(row interface{ Scan(...any) error }, section string, fields []string) (DossierRecord, error) {
	value := DossierRecord{Section: section, Fields: map[string]any{}}
	raw := make([]sql.NullString, len(fields))
	dest := []any{&value.ID, &value.ProfileID, &value.SourceDocumentID, &value.SourceKey, &value.SourceRecordKey, &value.SourceURL, &value.ObservedAt}
	for i := range raw {
		dest = append(dest, &raw[i])
	}
	if err := row.Scan(dest...); err != nil {
		return DossierRecord{}, err
	}
	for i, field := range fields {
		if raw[i].Valid {
			value.Fields[field] = dossierFieldValue(field, raw[i].String)
		} else {
			value.Fields[field] = nil
		}
	}
	value.SourceURL = safeDossierURL(value.SourceURL)
	if publicURL, ok := value.Fields["public_url"].(string); ok {
		value.Fields["public_url"] = safeDossierURL(publicURL)
	}
	return value, nil
}

func dossierFieldValue(field, raw string) any {
	switch field {
	case "confidence":
		value, err := strconv.ParseFloat(raw, 64)
		if err == nil {
			return value
		}
	case "is_current", "is_conflicting":
		return raw == "1"
	}
	return raw
}

func (s MySQLStore) CreateDossierRecord(ctx context.Context, input DossierRecordInput) (DossierRecord, error) {
	if err := ValidDossierRecordInput(input); err != nil {
		return DossierRecord{}, err
	}
	definition := dossierDefinitions[input.Section]
	if err := validRequiredDossierFields(input.Fields, definition.required); err != nil {
		return DossierRecord{}, err
	}
	columns := []string{"profile_id", "source_document_id", "source_record_key", "source_url", "observed_at"}
	args := []any{input.ProfileID, nullID(input.SourceDocumentID), nullString(input.SourceRecordKey), strings.TrimSpace(input.SourceURL), nullString(input.ObservedAt)}
	for _, field := range definition.fields {
		columns = append(columns, field)
		args = append(args, dossierInputField(input.Fields, field))
	}
	placeholders := strings.TrimRight(strings.Repeat("?,", len(columns)), ",")
	result, err := s.db.ExecContext(ctx, "INSERT INTO "+definition.table+"("+strings.Join(columns, ",")+") VALUES("+placeholders+")", args...)
	if err != nil {
		return DossierRecord{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return DossierRecord{}, err
	}
	return s.getDossierRecord(ctx, input.Section, id)
}

func (s MySQLStore) UpdateDossierRecord(ctx context.Context, section string, id int64, input DossierRecordInput) (DossierRecord, error) {
	input.Section = section
	if id < 1 || ValidDossierRecordInput(input) != nil {
		return DossierRecord{}, errors.New("企业档案明细参数不完整")
	}
	definition, ok := dossierDefinitions[section]
	if !ok {
		return DossierRecord{}, errors.New("未知的企业档案明细分组")
	}
	if err := validRequiredDossierFields(input.Fields, definition.required); err != nil {
		return DossierRecord{}, err
	}
	sets := []string{"profile_id=?", "source_document_id=?", "source_record_key=?", "source_url=?", "observed_at=?"}
	args := []any{input.ProfileID, nullID(input.SourceDocumentID), nullString(input.SourceRecordKey), strings.TrimSpace(input.SourceURL), nullString(input.ObservedAt)}
	for _, field := range definition.fields {
		sets = append(sets, field+"=?")
		args = append(args, dossierInputField(input.Fields, field))
	}
	args = append(args, id)
	result, err := s.db.ExecContext(ctx, "UPDATE "+definition.table+" SET "+strings.Join(sets, ",")+" WHERE id=?", args...)
	if err != nil {
		return DossierRecord{}, err
	}
	affected, err := result.RowsAffected()
	if err != nil || affected != 1 {
		return DossierRecord{}, errors.New("企业档案明细不存在")
	}
	return s.getDossierRecord(ctx, section, id)
}

func (s MySQLStore) DeleteDossierRecord(ctx context.Context, section string, id int64) error {
	definition, ok := dossierDefinitions[section]
	if !ok || id < 1 {
		return errors.New("企业档案明细参数无效")
	}
	result, err := s.db.ExecContext(ctx, "DELETE FROM "+definition.table+" WHERE id=?", id)
	if err != nil {
		return err
	}
	affected, err := result.RowsAffected()
	if err != nil || affected != 1 {
		return errors.New("企业档案明细不存在")
	}
	return nil
}

func (s MySQLStore) getDossierRecord(ctx context.Context, section string, id int64) (DossierRecord, error) {
	definition, ok := dossierDefinitions[section]
	if !ok {
		return DossierRecord{}, errors.New("未知的企业档案明细分组")
	}
	selectors := []string{"r.id", "r.profile_id", "COALESCE(r.source_document_id,0)", "COALESCE(d.source_key,'')", "COALESCE(r.source_record_key,'')", "COALESCE(r.source_url,'')", "COALESCE(DATE_FORMAT(r.observed_at,'%Y-%m-%dT%H:%i:%s'),'')"}
	for _, field := range definition.fields {
		selectors = append(selectors, "CAST(r."+field+" AS CHAR)")
	}
	query := "SELECT " + strings.Join(selectors, ",") + " FROM " + definition.table + " r LEFT JOIN spider_source_document d ON d.id=r.source_document_id WHERE r.id=?"
	return scanDossierRecord(s.db.QueryRowContext(ctx, query, id), section, definition.fields)
}

func validRequiredDossierFields(fields map[string]any, required []string) error {
	for _, field := range required {
		if strings.TrimSpace(stringField(fields, field)) == "" {
			return fmt.Errorf("企业档案明细缺少%s", field)
		}
	}
	return nil
}

func dossierInputField(fields map[string]any, field string) any {
	value, ok := fields[field]
	if ok && value != nil && strings.TrimSpace(fmt.Sprint(value)) != "" {
		return value
	}
	switch field {
	case "ownership_ratio", "tender_date", "amount", "published_at", "first_filed_date", "review_date", "change_date", "expiry_date", "financing_date", "valid_from", "valid_until":
		return nil
	case "confidence":
		return 0
	case "type":
		return "business"
	case "verification_status":
		return "unverified"
	case "is_current":
		return true
	}
	return ""
}

func (s MySQLStore) listEvidence(ctx context.Context, profileID int64) ([]DossierRecord, error) {
	query := `SELECT e.id,e.profile_id,e.document_id,d.source_key,COALESCE(d.source_record_key,''),d.source_url,DATE_FORMAT(e.observed_at,'%Y-%m-%dT%H:%i:%s'),e.field_name,e.field_value,e.evidence_snippet,CAST(e.confidence AS CHAR),CAST(e.is_current AS CHAR),CAST(e.is_conflicting AS CHAR) FROM spider_field_evidence e JOIN spider_source_document d ON d.id=e.document_id`
	args := []any{}
	if profileID > 0 {
		query += " WHERE e.profile_id=?"
		args = append(args, profileID)
	}
	query += " ORDER BY e.observed_at DESC,e.id DESC"
	rows, err := s.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []DossierRecord{}
	for rows.Next() {
		item, err := scanDossierRecord(rows, "evidence", dossierSectionFields["evidence"])
		if err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

func safeDossierURL(value string) string {
	value = strings.TrimSpace(value)
	if value == "" {
		return ""
	}
	parsed, err := url.Parse(value)
	if err != nil || (parsed.Scheme != "http" && parsed.Scheme != "https") || parsed.Hostname() == "" {
		return ""
	}
	parsed.User = nil
	parsed.Fragment = ""
	query := parsed.Query()
	for key := range query {
		lower := strings.ToLower(key)
		if strings.Contains(lower, "key") || strings.Contains(lower, "token") || strings.Contains(lower, "secret") || strings.Contains(lower, "password") || strings.Contains(lower, "signature") || strings.Contains(lower, "auth") {
			query.Del(key)
		}
	}
	parsed.RawQuery = query.Encode()
	return parsed.String()
}
