package spidercore

import "testing"

func TestExtendedAssetInputAcceptsDjangoSpecializedModels(t *testing.T) {
	input := ExtendedAssetRecordInput{
		ProfileID: 7,
		Kind:      "software_copyrights",
		Fields: map[string]any{
			"name":                "智能调度平台",
			"registration_number": "2026SR0001",
			"extra_fields":        map[string]any{"source": "official"},
		},
	}
	if err := ValidExtendedAssetRecordInput(input); err != nil {
		t.Fatalf("software copyright should satisfy the Django model contract: %v", err)
	}
}

func TestExtendedAssetInputRejectsUnknownFields(t *testing.T) {
	err := ValidExtendedAssetRecordInput(ExtendedAssetRecordInput{
		ProfileID: 7,
		Kind:      "annual_reports",
		Fields:    map[string]any{"report_year": 2025, "unknown": "value"},
	})
	if err == nil {
		t.Fatal("unknown specialized-model field must be rejected")
	}
}

func TestExtendedAssetFieldDefinitionsKeepDjangoModelFields(t *testing.T) {
	checks := map[string][]string{
		"patents":            {"application_number", "publication_number", "ipc_classification"},
		"trademarks":         {"international_class", "image_url"},
		"app_store_listings": {"package_id", "marketplace", "detail_url"},
		"relationships":      {"relationship_type", "ownership_ratio"},
		"annual_reports":     {"report_year", "websites", "social_security_count"},
		"legal_risks":        {"risk_type", "case_number", "decision_date"},
		"web_assets":         {"asset_type", "certificate_issuer", "technology"},
		"public_channels":    {"channel_type", "account_id", "verified"},
	}
	for kind, fields := range checks {
		definition, ok := extendedAssetDefinitions[kind]
		if !ok {
			t.Fatalf("missing specialized asset definition %q", kind)
		}
		available := map[string]bool{}
		for _, field := range definition.fields {
			available[field] = true
		}
		for _, field := range fields {
			if !available[field] {
				t.Errorf("%s is missing Django field %s", kind, field)
			}
		}
	}
}
