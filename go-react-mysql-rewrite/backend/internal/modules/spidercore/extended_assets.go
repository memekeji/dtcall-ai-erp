package spidercore

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"strconv"
	"strings"
)

// ExtendedAssetRecord preserves the models intentionally kept outside the
// legacy dossier serializer's fixed twelve sections.
type ExtendedAssetRecord struct {
	ID               int64          `json:"id"`
	ProfileID        int64          `json:"profile_id"`
	Kind             string         `json:"kind"`
	SourceDocumentID int64          `json:"source_document_id,omitempty"`
	SourceKey        string         `json:"source_key,omitempty"`
	SourceRecordKey  string         `json:"source_record_key,omitempty"`
	SourceURL        string         `json:"source_url,omitempty"`
	ObservedAt       string         `json:"observed_at,omitempty"`
	Fields           map[string]any `json:"fields"`
}

type ExtendedAssetRecordInput struct {
	ProfileID        int64          `json:"profile_id"`
	Kind             string         `json:"kind"`
	SourceDocumentID int64          `json:"source_document_id"`
	SourceRecordKey  string         `json:"source_record_key"`
	SourceURL        string         `json:"source_url"`
	ObservedAt       string         `json:"observed_at"`
	Fields           map[string]any `json:"fields"`
}

type ExtendedAssetStore interface {
	ListExtendedAssetRecords(context.Context, int64, string) (map[string][]ExtendedAssetRecord, error)
	CreateExtendedAssetRecord(context.Context, ExtendedAssetRecordInput) (ExtendedAssetRecord, error)
	UpdateExtendedAssetRecord(context.Context, string, int64, ExtendedAssetRecordInput) (ExtendedAssetRecord, error)
	DeleteExtendedAssetRecord(context.Context, string, int64) error
}

type extendedAssetDefinition struct {
	table    string
	fields   []string
	required []string
	orderBy  string
}

var extendedAssetDefinitions = map[string]extendedAssetDefinition{
	"software_copyrights": {"spider_enterprise_software_copyright", []string{"name", "short_name", "version", "registration_number", "classification_number", "development_date", "first_publication_date", "approval_date", "copyright_owner", "status", "extra_fields"}, []string{"name"}, "COALESCE(r.observed_at,r.created_at) DESC,r.id DESC"},
	"patents":             {"spider_enterprise_patent", []string{"name", "patent_type", "application_number", "publication_number", "application_date", "publication_date", "grant_date", "applicant", "inventor", "legal_status", "ipc_classification", "extra_fields"}, []string{"name"}, "COALESCE(r.observed_at,r.created_at) DESC,r.id DESC"},
	"trademarks":          {"spider_enterprise_trademark", []string{"name", "application_number", "registration_number", "international_class", "application_date", "preliminary_announcement_date", "registration_announcement_date", "exclusive_right_period", "applicant", "status", "image_url", "extra_fields"}, []string{"name"}, "COALESCE(r.observed_at,r.created_at) DESC,r.id DESC"},
	"app_store_listings":  {"spider_enterprise_app_store_listing", []string{"name", "package_id", "platform", "marketplace", "developer", "category", "version", "release_date", "updated_date", "download_count", "rating", "status", "detail_url", "extra_fields"}, []string{"name"}, "COALESCE(r.observed_at,r.created_at) DESC,r.id DESC"},
	"relationships":       {"spider_enterprise_relationship", []string{"relationship_type", "name", "unified_credit_code", "legal_person", "ownership_ratio", "subscribed_capital", "invested_amount", "status", "address", "extra_fields"}, []string{"name"}, "COALESCE(r.observed_at,r.created_at) DESC,r.id DESC"},
	"annual_reports":      {"spider_enterprise_annual_report", []string{"report_year", "report_date", "assets", "liabilities", "revenue", "profit", "tax", "employee_count", "social_security_count", "websites", "status", "extra_fields"}, []string{"report_year"}, "r.report_year DESC,r.id DESC"},
	"legal_risks":         {"spider_enterprise_legal_risk", []string{"risk_type", "title", "case_number", "court", "filing_date", "decision_date", "amount", "subject", "status", "content", "extra_fields"}, []string{"risk_type", "title"}, "r.decision_date DESC,r.id DESC"},
	"web_assets":          {"spider_enterprise_web_asset", []string{"asset_type", "name", "domain", "url", "endpoint", "provider", "operator", "asn", "certificate_issuer", "valid_from", "valid_until", "technology", "status", "extra_fields"}, []string{"name"}, "COALESCE(r.observed_at,r.created_at) DESC,r.id DESC"},
	"public_channels":     {"spider_enterprise_public_channel", []string{"channel_type", "platform", "name", "account_id", "url", "followers", "verified", "status", "extra_fields"}, []string{"channel_type", "name"}, "COALESCE(r.observed_at,r.created_at) DESC,r.id DESC"},
}

func validExtendedAssetKind(kind string) bool {
	_, ok := extendedAssetDefinitions[kind]
	return ok
}

func ValidExtendedAssetRecordInput(input ExtendedAssetRecordInput) error {
	definition, ok := extendedAssetDefinitions[input.Kind]
	if input.ProfileID < 1 || !ok || input.Fields == nil {
		return errors.New("企业扩展档案参数不完整")
	}
	allowed := make(map[string]bool, len(definition.fields))
	for _, field := range definition.fields {
		allowed[field] = true
	}
	for field := range input.Fields {
		if !allowed[field] {
			return fmt.Errorf("未知的企业扩展档案字段：%s", field)
		}
	}
	if err := validRequiredDossierFields(input.Fields, definition.required); err != nil {
		return err
	}
	if input.SourceDocumentID > 0 != (strings.TrimSpace(input.SourceRecordKey) != "") {
		return errors.New("来源文档和来源记录标识必须同时提供")
	}
	if strings.TrimSpace(input.SourceURL) != "" && !validExtendedURL(input.SourceURL) {
		return errors.New("来源链接必须使用http或https协议")
	}
	for _, field := range []string{"image_url", "detail_url", "url"} {
		if value := strings.TrimSpace(stringField(input.Fields, field)); value != "" && !validExtendedURL(value) {
			return fmt.Errorf("%s必须使用http或https协议", field)
		}
	}
	for _, field := range []string{"extra_fields", "websites"} {
		if value, exists := input.Fields[field]; exists && value != nil {
			if _, err := json.Marshal(value); err != nil {
				return fmt.Errorf("%s必须是可序列化JSON", field)
			}
		}
	}
	if input.Kind == "annual_reports" {
		year, err := strconv.ParseInt(strings.TrimSpace(stringField(input.Fields, "report_year")), 10, 64)
		if err != nil || year < 1 || year > 65535 {
			return errors.New("报告年度无效")
		}
	}
	if input.Kind == "relationships" {
		if ratio := strings.TrimSpace(stringField(input.Fields, "ownership_ratio")); ratio != "" {
			value, err := strconv.ParseFloat(ratio, 64)
			if err != nil || value < 0 || value > 100 {
				return errors.New("持股比例必须在0到100之间")
			}
		}
	}
	return nil
}

func validExtendedURL(value string) bool {
	parsed, err := url.Parse(strings.TrimSpace(value))
	return err == nil && (parsed.Scheme == "http" || parsed.Scheme == "https") && parsed.Host != ""
}
