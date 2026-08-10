package spidercore

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
)

func (s MySQLStore) ListExtendedAssetRecords(ctx context.Context, profileID int64, kind string) (map[string][]ExtendedAssetRecord, error) {
	if profileID < 1 {
		return nil, errors.New("企业档案参数无效")
	}
	if kind != "" && !validExtendedAssetKind(kind) {
		return nil, errors.New("未知的企业扩展档案类型")
	}
	result := map[string][]ExtendedAssetRecord{}
	for name, definition := range extendedAssetDefinitions {
		if kind != "" && name != kind {
			continue
		}
		items, err := s.listExtendedAssetSection(ctx, profileID, name, definition)
		if err != nil {
			return nil, err
		}
		result[name] = items
	}
	return result, nil
}

func (s MySQLStore) listExtendedAssetSection(ctx context.Context, profileID int64, kind string, definition extendedAssetDefinition) ([]ExtendedAssetRecord, error) {
	selectors := extendedAssetSelectors(definition)
	query := "SELECT " + strings.Join(selectors, ",") + " FROM " + definition.table + " r LEFT JOIN spider_source_document d ON d.id=r.source_document_id WHERE r.profile_id=? ORDER BY " + definition.orderBy
	rows, err := s.db.QueryContext(ctx, query, profileID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []ExtendedAssetRecord{}
	for rows.Next() {
		value, err := scanExtendedAssetRecord(rows, kind, definition.fields)
		if err != nil {
			return nil, err
		}
		items = append(items, value)
	}
	return items, rows.Err()
}

func (s MySQLStore) CreateExtendedAssetRecord(ctx context.Context, input ExtendedAssetRecordInput) (ExtendedAssetRecord, error) {
	if err := ValidExtendedAssetRecordInput(input); err != nil {
		return ExtendedAssetRecord{}, err
	}
	definition := extendedAssetDefinitions[input.Kind]
	columns := []string{"profile_id", "source_document_id", "source_record_key", "source_url", "observed_at"}
	args := []any{input.ProfileID, nullID(input.SourceDocumentID), nullString(input.SourceRecordKey), strings.TrimSpace(input.SourceURL), nullString(input.ObservedAt)}
	for _, field := range definition.fields {
		columns = append(columns, field)
		args = append(args, extendedAssetInputField(input.Kind, input.Fields, field))
	}
	placeholders := strings.TrimRight(strings.Repeat("?,", len(columns)), ",")
	result, err := s.db.ExecContext(ctx, "INSERT INTO "+definition.table+"("+strings.Join(columns, ",")+") VALUES("+placeholders+")", args...)
	if err != nil {
		return ExtendedAssetRecord{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return ExtendedAssetRecord{}, err
	}
	return s.getExtendedAssetRecord(ctx, input.Kind, id)
}

func (s MySQLStore) UpdateExtendedAssetRecord(ctx context.Context, kind string, id int64, input ExtendedAssetRecordInput) (ExtendedAssetRecord, error) {
	input.Kind = kind
	if id < 1 {
		return ExtendedAssetRecord{}, errors.New("企业扩展档案参数无效")
	}
	if err := ValidExtendedAssetRecordInput(input); err != nil {
		return ExtendedAssetRecord{}, err
	}
	definition := extendedAssetDefinitions[kind]
	sets := []string{"profile_id=?", "source_document_id=?", "source_record_key=?", "source_url=?", "observed_at=?"}
	args := []any{input.ProfileID, nullID(input.SourceDocumentID), nullString(input.SourceRecordKey), strings.TrimSpace(input.SourceURL), nullString(input.ObservedAt)}
	for _, field := range definition.fields {
		sets = append(sets, field+"=?")
		args = append(args, extendedAssetInputField(kind, input.Fields, field))
	}
	args = append(args, id)
	result, err := s.db.ExecContext(ctx, "UPDATE "+definition.table+" SET "+strings.Join(sets, ",")+" WHERE id=?", args...)
	if err != nil {
		return ExtendedAssetRecord{}, err
	}
	affected, err := result.RowsAffected()
	if err != nil || affected != 1 {
		return ExtendedAssetRecord{}, errors.New("企业扩展档案不存在")
	}
	return s.getExtendedAssetRecord(ctx, kind, id)
}

func (s MySQLStore) DeleteExtendedAssetRecord(ctx context.Context, kind string, id int64) error {
	definition, ok := extendedAssetDefinitions[kind]
	if !ok || id < 1 {
		return errors.New("企业扩展档案参数无效")
	}
	result, err := s.db.ExecContext(ctx, "DELETE FROM "+definition.table+" WHERE id=?", id)
	if err != nil {
		return err
	}
	affected, err := result.RowsAffected()
	if err != nil || affected != 1 {
		return errors.New("企业扩展档案不存在")
	}
	return nil
}

func (s MySQLStore) getExtendedAssetRecord(ctx context.Context, kind string, id int64) (ExtendedAssetRecord, error) {
	definition, ok := extendedAssetDefinitions[kind]
	if !ok {
		return ExtendedAssetRecord{}, errors.New("未知的企业扩展档案类型")
	}
	query := "SELECT " + strings.Join(extendedAssetSelectors(definition), ",") + " FROM " + definition.table + " r LEFT JOIN spider_source_document d ON d.id=r.source_document_id WHERE r.id=?"
	return scanExtendedAssetRecord(s.db.QueryRowContext(ctx, query, id), kind, definition.fields)
}

func extendedAssetSelectors(definition extendedAssetDefinition) []string {
	selectors := []string{"r.id", "r.profile_id", "COALESCE(r.source_document_id,0)", "COALESCE(d.source_key,'')", "COALESCE(r.source_record_key,'')", "COALESCE(r.source_url,'')", "COALESCE(DATE_FORMAT(r.observed_at,'%Y-%m-%dT%H:%i:%s'),'')"}
	for _, field := range definition.fields {
		selectors = append(selectors, "CAST(r."+field+" AS CHAR)")
	}
	return selectors
}

func scanExtendedAssetRecord(row interface{ Scan(...any) error }, kind string, fields []string) (ExtendedAssetRecord, error) {
	value := ExtendedAssetRecord{Kind: kind, Fields: map[string]any{}}
	raw := make([]sql.NullString, len(fields))
	dest := []any{&value.ID, &value.ProfileID, &value.SourceDocumentID, &value.SourceKey, &value.SourceRecordKey, &value.SourceURL, &value.ObservedAt}
	for i := range raw {
		dest = append(dest, &raw[i])
	}
	if err := row.Scan(dest...); err != nil {
		return ExtendedAssetRecord{}, err
	}
	for i, field := range fields {
		if raw[i].Valid {
			value.Fields[field] = extendedAssetFieldValue(field, raw[i].String)
		} else {
			value.Fields[field] = nil
		}
	}
	value.SourceURL = safeDossierURL(value.SourceURL)
	for _, field := range []string{"image_url", "detail_url", "url"} {
		if publicURL, ok := value.Fields[field].(string); ok {
			value.Fields[field] = safeDossierURL(publicURL)
		}
	}
	return value, nil
}

func extendedAssetFieldValue(field, raw string) any {
	switch field {
	case "verified":
		return raw == "1"
	case "extra_fields", "websites":
		var value any
		if json.Unmarshal([]byte(raw), &value) == nil {
			return value
		}
	}
	return raw
}

func extendedAssetInputField(kind string, fields map[string]any, field string) any {
	value, ok := fields[field]
	if ok && value != nil && strings.TrimSpace(fmt.Sprint(value)) != "" {
		if field == "extra_fields" || field == "websites" {
			encoded, _ := json.Marshal(value)
			return encoded
		}
		return value
	}
	if field == "extra_fields" {
		return []byte("{}")
	}
	if field == "websites" {
		return []byte("[]")
	}
	switch field {
	case "relationship_type", "asset_type":
		return "other"
	case "verified":
		return nil
	case "ownership_ratio", "development_date", "first_publication_date", "approval_date", "application_date", "publication_date", "grant_date", "preliminary_announcement_date", "registration_announcement_date", "release_date", "updated_date", "report_date", "filing_date", "decision_date", "valid_from", "valid_until":
		return nil
	case "employee_count", "social_security_count":
		return nil
	}
	return ""
}
