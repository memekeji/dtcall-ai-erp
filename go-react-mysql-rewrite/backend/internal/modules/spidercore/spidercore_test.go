package spidercore

import "testing"

func TestTransitionAllowsQueueCancelAndRetry(t *testing.T) {
	if !CanTransition(StatusDraft, StatusQueued) {
		t.Fatal("draft task must be queueable")
	}
	if !CanTransition(StatusRunning, StatusCancelled) {
		t.Fatal("running task must be cancellable")
	}
	if !CanRetry(StatusFailed) || !CanRetry(StatusCancelled) {
		t.Fatal("failed and cancelled tasks must be retryable")
	}
	if CanRetry(StatusCompleted) {
		t.Fatal("completed task must not be retryable")
	}
}

func TestValidTaskInputRequiresTarget(t *testing.T) {
	if ValidTaskInput(TaskInput{Name: "采集制造企业", TargetDescription: "华东地区制造企业", TargetCount: 50}) != nil {
		t.Fatal("expected valid task input")
	}
	if ValidTaskInput(TaskInput{Name: "", TargetDescription: "", TargetCount: 0}) == nil {
		t.Fatal("expected invalid empty task input")
	}
}

func TestResolveEnterprisePrefersExactCreditCode(t *testing.T) {
	result := ResolveEnterprise([]EnterpriseProfile{{ID: 7, Name: "华东制造有限公司", UnifiedCreditCode: "91310000 ABCD"}}, ResolutionInput{Name: "华东制造", UnifiedCreditCode: "91310000-abcd"})
	if result.Status != ResolutionMatched || result.Profile == nil || result.Profile.ID != 7 || result.Score != 1 {
		t.Fatalf("expected exact credit-code match, got %#v", result)
	}
}

func TestResolveEnterpriseRequiresReviewForConflictingCreditCode(t *testing.T) {
	result := ResolveEnterprise([]EnterpriseProfile{{ID: 7, Name: "华东制造有限公司", UnifiedCreditCode: "91310000AAAA", RegisteredAddress: "上海市浦东新区", LegalPerson: "张三"}}, ResolutionInput{Name: "华东制造有限公司", UnifiedCreditCode: "91310000BBBB", RegisteredAddress: "上海市浦东新区", LegalPerson: "张三"})
	if result.Status != ResolutionNeedsReview || !result.HardConflict || result.Reason != "credit_code_conflict" {
		t.Fatalf("expected hard conflict review, got %#v", result)
	}
}

func TestSourceDocumentIdentityIsStableAcrossURLFragments(t *testing.T) {
	first := BuildDocumentIdentity("registry", "HTTPS://Example.com/company?a=1#section", "", "content")
	second := BuildDocumentIdentity("REGISTRY", "https://example.com/company?a=1#other", "", "content")
	if first != second {
		t.Fatalf("document identity must ignore source URL fragment: %q != %q", first, second)
	}
}

func TestValidPublicRecordInput(t *testing.T) {
	if err := ValidPublicRecordInput(PublicRecordInput{ProfileID: 2, Category: "patent", Title: "智能检测装置"}); err != nil {
		t.Fatalf("expected valid public record: %v", err)
	}
	if ValidPublicRecordInput(PublicRecordInput{ProfileID: 2, Category: "patent"}) == nil {
		t.Fatal("expected title validation error")
	}
}

func TestValidDossierRecordInputRequiresSectionFields(t *testing.T) {
	if err := ValidDossierRecordInput(DossierRecordInput{ProfileID: 2, Section: "tenders", Fields: map[string]any{}}); err == nil {
		t.Fatal("tender must require project_name")
	}
	if err := ValidDossierRecordInput(DossierRecordInput{ProfileID: 2, Section: "contacts", SourceURL: "https://example.com/contact", Fields: map[string]any{"phone": "13800000000", "public_purpose": "公开商务联系"}}); err != nil {
		t.Fatalf("valid public contact rejected: %v", err)
	}
	if err := ValidDossierRecordInput(DossierRecordInput{ProfileID: 2, Section: "tenders", Fields: map[string]any{"project_name": "升级项目", "unknown": "discard"}}); err == nil {
		t.Fatal("unknown dossier field must be rejected")
	}
}
