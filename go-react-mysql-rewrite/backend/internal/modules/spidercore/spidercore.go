package spidercore

import (
	"context"
	"crypto/sha256"
	"errors"
	"fmt"
	"net/url"
	"strings"
	"unicode"
)

const (
	StatusDraft      = "draft"
	StatusQueued     = "queued"
	StatusPlanning   = "planning"
	StatusRunning    = "running"
	StatusEnriching  = "enriching"
	StatusQualifying = "qualifying"
	StatusCompleted  = "completed"
	StatusPartial    = "partial"
	StatusFailed     = "failed"
	StatusCancelled  = "cancelled"
)

type Task struct {
	ID                int64  `json:"id"`
	Name              string `json:"name"`
	TargetDescription string `json:"target_description"`
	TargetCount       int64  `json:"target_count"`
	Status            string `json:"status"`
	Priority          int64  `json:"priority"`
	CreatedByID       int64  `json:"created_by_id,omitempty"`
	CreatedAt         string `json:"created_at,omitempty"`
	UpdatedAt         string `json:"updated_at,omitempty"`
}

type TaskInput struct {
	Name              string         `json:"name"`
	TargetDescription string         `json:"target_description"`
	TargetCount       int64          `json:"target_count"`
	TargetSpec        map[string]any `json:"target_spec"`
	SourceConfig      map[string]any `json:"source_config"`
	Priority          int64          `json:"priority"`
}

const (
	ResolutionMatched     = "matched"
	ResolutionNeedsReview = "review"
	ResolutionNew         = "new"
)

type EnterpriseProfile struct {
	ID                int64   `json:"id"`
	CustomerID        int64   `json:"customer_id,omitempty"`
	Name              string  `json:"name"`
	NormalizedName    string  `json:"normalized_name,omitempty"`
	UnifiedCreditCode string  `json:"unified_credit_code,omitempty"`
	LegalPerson       string  `json:"legal_person,omitempty"`
	RegisteredAddress string  `json:"registered_address,omitempty"`
	Website           string  `json:"website,omitempty"`
	FilingDomain      string  `json:"filing_domain,omitempty"`
	Completeness      float64 `json:"completeness"`
	Confidence        float64 `json:"confidence"`
	MarketingEligible bool    `json:"marketing_eligible"`
	UpdatedAt         string  `json:"updated_at,omitempty"`
}
type EnterpriseProfileInput struct {
	CustomerID        int64  `json:"customer_id"`
	Name              string `json:"name"`
	UnifiedCreditCode string `json:"unified_credit_code"`
	LegalPerson       string `json:"legal_person"`
	RegisteredAddress string `json:"registered_address"`
	Website           string `json:"website"`
	FilingDomain      string `json:"filing_domain"`
	MarketingEligible bool   `json:"marketing_eligible"`
}
type SourceDocument struct {
	ID              int64  `json:"id"`
	SourceKey       string `json:"source_key"`
	SourceURL       string `json:"source_url"`
	SourceRecordKey string `json:"source_record_key,omitempty"`
	IdentityHash    string `json:"identity_hash"`
	ContentHash     string `json:"content_hash"`
	Status          string `json:"status"`
	ContentText     string `json:"content_text,omitempty"`
	ObservedAt      string `json:"observed_at,omitempty"`
	CreatedAt       string `json:"created_at,omitempty"`
}
type SourceDocumentInput struct {
	SourceKey       string `json:"source_key"`
	SourceURL       string `json:"source_url"`
	SourceRecordKey string `json:"source_record_key"`
	ContentText     string `json:"content_text"`
	ContentHash     string `json:"content_hash"`
}
type PublicRecord struct {
	ID               int64          `json:"id"`
	ProfileID        int64          `json:"profile_id"`
	Category         string         `json:"category"`
	Title            string         `json:"title"`
	RecordDate       string         `json:"record_date,omitempty"`
	SourceDocumentID int64          `json:"source_document_id,omitempty"`
	Counterparty     string         `json:"counterparty,omitempty"`
	Content          string         `json:"content,omitempty"`
	ExtraFields      map[string]any `json:"extra_fields,omitempty"`
	CreatedAt        string         `json:"created_at,omitempty"`
}
type PublicRecordInput struct {
	ProfileID        int64          `json:"profile_id"`
	Category         string         `json:"category"`
	Title            string         `json:"title"`
	RecordDate       string         `json:"record_date"`
	SourceDocumentID int64          `json:"source_document_id"`
	Counterparty     string         `json:"counterparty"`
	Content          string         `json:"content"`
	ExtraFields      map[string]any `json:"extra_fields"`
}

// DossierRecord is the common API representation of a persisted enterprise
// detail row. Each section keeps its own SQL table, while the API retains the
// Django serializer's grouped response contract.
type DossierRecord struct {
	ID               int64          `json:"id"`
	ProfileID        int64          `json:"profile_id"`
	Section          string         `json:"section"`
	SourceDocumentID int64          `json:"source_document_id,omitempty"`
	SourceKey        string         `json:"source_key,omitempty"`
	SourceRecordKey  string         `json:"source_record_key,omitempty"`
	SourceURL        string         `json:"source_url,omitempty"`
	ObservedAt       string         `json:"observed_at,omitempty"`
	Fields           map[string]any `json:"fields"`
}

type DossierRecordInput struct {
	ProfileID        int64          `json:"profile_id"`
	Section          string         `json:"section"`
	SourceDocumentID int64          `json:"source_document_id"`
	SourceRecordKey  string         `json:"source_record_key"`
	SourceURL        string         `json:"source_url"`
	ObservedAt       string         `json:"observed_at"`
	Fields           map[string]any `json:"fields"`
}

type DossierRecords map[string][]DossierRecord
type ResolutionInput struct {
	CustomerID        int64  `json:"customer_id"`
	Name              string `json:"name"`
	UnifiedCreditCode string `json:"unified_credit_code"`
	LegalPerson       string `json:"legal_person"`
	RegisteredAddress string `json:"registered_address"`
	FilingDomain      string `json:"filing_domain"`
	SourceDocumentID  int64  `json:"source_document_id"`
}

type DossierStore interface {
	DossierByCustomer(context.Context, int64) (EnterpriseProfile, DossierRecords, error)
}
type ResolutionResult struct {
	Status       string             `json:"status"`
	Profile      *EnterpriseProfile `json:"profile,omitempty"`
	Score        float64            `json:"score"`
	Reason       string             `json:"reason"`
	HardConflict bool               `json:"hard_conflict"`
	ReviewID     int64              `json:"review_id,omitempty"`
}
type ResolutionReview struct {
	ID                 int64           `json:"id"`
	Status             string          `json:"status"`
	Reason             string          `json:"reason"`
	Score              float64         `json:"score"`
	HardConflict       bool            `json:"hard_conflict"`
	CandidateProfileID int64           `json:"candidate_profile_id,omitempty"`
	ResolvedProfileID  int64           `json:"resolved_profile_id,omitempty"`
	Identity           ResolutionInput `json:"identity"`
	CreatedAt          string          `json:"created_at,omitempty"`
	ResolvedAt         string          `json:"resolved_at,omitempty"`
}
type ReviewActionInput struct {
	Action    string `json:"action"`
	ProfileID int64  `json:"profile_id"`
}

type Store interface {
	List(context.Context) ([]Task, error)
	Get(context.Context, int64) (Task, error)
	Create(context.Context, TaskInput, int64) (Task, error)
	Action(context.Context, int64, string, int64) (Task, error)
	ListProfiles(context.Context) ([]EnterpriseProfile, error)
	CreateProfile(context.Context, EnterpriseProfileInput) (EnterpriseProfile, error)
	ListDocuments(context.Context) ([]SourceDocument, error)
	CreateDocument(context.Context, SourceDocumentInput) (SourceDocument, error)
	Resolve(context.Context, ResolutionInput, int64) (ResolutionResult, error)
	ListReviews(context.Context) ([]ResolutionReview, error)
	ReviewAction(context.Context, int64, ReviewActionInput, int64) (ResolutionReview, error)
	ListPublicRecords(context.Context, int64) ([]PublicRecord, error)
	CreatePublicRecord(context.Context, PublicRecordInput) (PublicRecord, error)
	ListDossierRecords(context.Context, int64, string) (DossierRecords, error)
	CreateDossierRecord(context.Context, DossierRecordInput) (DossierRecord, error)
	UpdateDossierRecord(context.Context, string, int64, DossierRecordInput) (DossierRecord, error)
	DeleteDossierRecord(context.Context, string, int64) error
}

var transitions = map[string]map[string]bool{
	StatusDraft:      {StatusQueued: true, StatusCancelled: true},
	StatusQueued:     {StatusPlanning: true, StatusCancelled: true},
	StatusPlanning:   {StatusRunning: true, StatusFailed: true, StatusCancelled: true},
	StatusRunning:    {StatusEnriching: true, StatusFailed: true, StatusCancelled: true},
	StatusEnriching:  {StatusQualifying: true, StatusFailed: true, StatusCancelled: true},
	StatusQualifying: {StatusCompleted: true, StatusPartial: true, StatusFailed: true, StatusCancelled: true},
}

func CanTransition(from, to string) bool { return transitions[from][to] }
func CanRetry(status string) bool {
	return status == StatusFailed || status == StatusPartial || status == StatusCancelled
}

func ValidTaskInput(input TaskInput) error {
	if strings.TrimSpace(input.Name) == "" {
		return errors.New("任务名称不能为空")
	}
	if strings.TrimSpace(input.TargetDescription) == "" {
		return errors.New("目标客户描述不能为空")
	}
	if input.TargetCount < 1 || input.TargetCount > 1000 {
		return errors.New("目标数量必须在1到1000之间")
	}
	return nil
}

func actionTarget(status, action string) (string, error) {
	action = strings.TrimSpace(strings.ToLower(action))
	if action == "start" {
		action = "queue"
	}
	if action == "stop" {
		action = "cancel"
	}
	if action == "retry" {
		if !CanRetry(status) {
			return "", fmt.Errorf("当前状态不可重试")
		}
		return StatusQueued, nil
	}
	if action == "queue" {
		action = StatusQueued
	}
	if action == "cancel" {
		action = StatusCancelled
	}
	if !CanTransition(status, action) {
		return "", fmt.Errorf("不允许从%s转换为%s", status, action)
	}
	return action, nil
}

func normalizeIdentityText(value string) string {
	var out strings.Builder
	for _, r := range strings.ToLower(strings.TrimSpace(value)) {
		if unicode.IsSpace(r) || strings.ContainsRune("-_.,()[]{}", r) || r == '—' || r == '·' || r == '，' || r == '。' || r == '（' || r == '）' || r == '【' || r == '】' {
			continue
		}
		out.WriteRune(r)
	}
	return out.String()
}
func NormalizeCompanyName(value string) string { return normalizeIdentityText(value) }
func NormalizeText(value string) string        { return normalizeIdentityText(value) }
func NormalizeCreditCode(value string) string {
	var out strings.Builder
	for _, r := range strings.ToUpper(value) {
		if (r >= 'A' && r <= 'Z') || (r >= '0' && r <= '9') {
			out.WriteRune(r)
		}
	}
	return out.String()
}
func NormalizeDomain(value string) string {
	rendered := strings.TrimSpace(value)
	if rendered == "" {
		return ""
	}
	if !strings.Contains(rendered, "://") {
		rendered = "//" + rendered
	}
	parsed, err := url.Parse(rendered)
	if err != nil {
		return ""
	}
	return strings.TrimPrefix(strings.ToLower(strings.TrimSuffix(parsed.Hostname(), ".")), "www.")
}
func profileScore(profile EnterpriseProfile, identity ResolutionInput) float64 {
	score := 0.0
	if name := NormalizeCompanyName(identity.Name); name != "" && name == NormalizeCompanyName(profile.Name) {
		score += .5
	}
	if address := NormalizeText(identity.RegisteredAddress); address != "" && address == NormalizeText(profile.RegisteredAddress) {
		score += .3
	}
	if legal := NormalizeText(identity.LegalPerson); legal != "" && legal == NormalizeText(profile.LegalPerson) {
		score += .2
	}
	if domain := NormalizeDomain(identity.FilingDomain); domain != "" && domain == NormalizeDomain(profile.FilingDomain) {
		score += .1
		if score > 1 {
			score = 1
		}
	}
	return score
}

func ResolveEnterprise(profiles []EnterpriseProfile, identity ResolutionInput) ResolutionResult {
	code := NormalizeCreditCode(identity.UnifiedCreditCode)
	for i := range profiles {
		if code != "" && code == NormalizeCreditCode(profiles[i].UnifiedCreditCode) {
			return ResolutionResult{Status: ResolutionMatched, Profile: &profiles[i], Score: 1, Reason: "credit_code_exact"}
		}
	}
	var best *EnterpriseProfile
	bestScore := 0.0
	for i := range profiles {
		score := profileScore(profiles[i], identity)
		if score > bestScore {
			bestScore, best = score, &profiles[i]
		}
		if score > 0 && code != "" && NormalizeCreditCode(profiles[i].UnifiedCreditCode) != "" && NormalizeCreditCode(profiles[i].UnifiedCreditCode) != code {
			return ResolutionResult{Status: ResolutionNeedsReview, Score: score, Reason: "credit_code_conflict", HardConflict: true}
		}
	}
	if best != nil && bestScore >= .85 {
		return ResolutionResult{Status: ResolutionMatched, Profile: best, Score: bestScore, Reason: "identity_score_threshold"}
	}
	if bestScore > 0 {
		return ResolutionResult{Status: ResolutionNeedsReview, Score: bestScore, Reason: "score_below_threshold"}
	}
	return ResolutionResult{Status: ResolutionNew, Reason: "no_existing_identity"}
}
func BuildDocumentIdentity(sourceKey, sourceURL, sourceRecordKey, contentHash string) string {
	parsed, _ := url.Parse(strings.TrimSpace(sourceURL))
	if parsed != nil {
		parsed.Fragment = ""
		parsed.Scheme = strings.ToLower(parsed.Scheme)
		parsed.Host = strings.ToLower(parsed.Host)
		sourceURL = parsed.String()
	}
	identity := "url:" + sourceURL
	if key := strings.ToLower(strings.TrimSpace(sourceRecordKey)); key != "" {
		identity = "record:" + key
	}
	sum := sha256.Sum256([]byte(strings.ToLower(strings.TrimSpace(sourceKey)) + "\x1f" + identity + "\x1f" + strings.ToLower(strings.TrimSpace(contentHash))))
	return fmt.Sprintf("%x", sum[:])
}
func ValidProfileInput(input EnterpriseProfileInput) error {
	if strings.TrimSpace(input.Name) == "" {
		return errors.New("企业名称不能为空")
	}
	return nil
}
func ValidDocumentInput(input SourceDocumentInput) error {
	if strings.TrimSpace(input.SourceKey) == "" || strings.TrimSpace(input.SourceURL) == "" {
		return errors.New("来源标识和来源链接不能为空")
	}
	parsed, err := url.Parse(input.SourceURL)
	if err != nil || (parsed.Scheme != "http" && parsed.Scheme != "https") || parsed.Host == "" {
		return errors.New("来源链接必须使用http或https协议")
	}
	return nil
}
func ValidPublicRecordInput(input PublicRecordInput) error {
	if input.ProfileID < 1 || strings.TrimSpace(input.Category) == "" || strings.TrimSpace(input.Title) == "" {
		return errors.New("企业公开记录参数不完整")
	}
	return nil
}

func ValidDossierRecordInput(input DossierRecordInput) error {
	if input.ProfileID < 1 || !dossierSection(input.Section) || input.Section == "evidence" {
		return errors.New("企业档案明细参数不完整")
	}
	definition, ok := dossierDefinitions[input.Section]
	if !ok {
		return errors.New("未知的企业档案明细分组")
	}
	if input.Fields == nil {
		return errors.New("企业档案明细字段不能为空")
	}
	allowed := make(map[string]bool, len(definition.fields))
	for _, field := range definition.fields {
		allowed[field] = true
	}
	for field := range input.Fields {
		if !allowed[field] {
			return fmt.Errorf("未知的企业档案字段：%s", field)
		}
	}
	if err := validRequiredDossierFields(input.Fields, definition.required); err != nil {
		return err
	}
	if input.SourceDocumentID > 0 != (strings.TrimSpace(input.SourceRecordKey) != "") {
		return errors.New("来源文档和来源记录标识必须同时提供")
	}
	if strings.TrimSpace(input.SourceURL) != "" {
		parsed, err := url.Parse(input.SourceURL)
		if err != nil || (parsed.Scheme != "http" && parsed.Scheme != "https") || parsed.Host == "" {
			return errors.New("来源链接必须使用http或https协议")
		}
	}
	if input.Section == "contacts" {
		if strings.TrimSpace(input.SourceURL) == "" || strings.TrimSpace(stringField(input.Fields, "public_purpose")) == "" {
			return errors.New("联系人必须提供公开来源和用途")
		}
		if strings.TrimSpace(stringField(input.Fields, "name")) == "" && strings.TrimSpace(stringField(input.Fields, "phone")) == "" && strings.TrimSpace(stringField(input.Fields, "email")) == "" {
			return errors.New("联系人必须提供姓名、电话或邮箱")
		}
	}
	return nil
}

func stringField(fields map[string]any, name string) string {
	value, ok := fields[name]
	if !ok || value == nil {
		return ""
	}
	return fmt.Sprint(value)
}
