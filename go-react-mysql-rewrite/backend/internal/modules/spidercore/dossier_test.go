package spidercore

import "testing"

func TestDossierDataKeepsDjangoSectionEnvelope(t *testing.T) {
	data := dossierData(
		EnterpriseProfile{ID: 7, CustomerID: 12, Name: "华东制造", MarketingEligible: true},
		DossierRecords{"contacts": {{ID: 3, ProfileID: 7, Section: "contacts", Fields: map[string]any{"phone": "13800000000"}}}},
		"contacts", 2, 1,
	)
	identity, ok := data["identity"].(map[string]any)
	if !ok || identity["customer_id"] != int64(12) || identity["name"] != "华东制造" {
		t.Fatalf("unexpected identity: %#v", data["identity"])
	}
	contacts, ok := data["contacts"].(map[string]any)
	if !ok || contacts["page"] != 2 || contacts["limit"] != 1 || contacts["count"] != 1 {
		t.Fatalf("unexpected selected section: %#v", data["contacts"])
	}
	items, ok := contacts["items"].([]map[string]any)
	if !ok || len(items) != 0 {
		t.Fatalf("second page must be empty: %#v", contacts)
	}
	if _, exists := data["people"]; exists {
		t.Fatalf("unselected section should not be returned: %#v", data)
	}
	if _, exists := data["public_records"]; exists {
		t.Fatalf("non-Django public_records extension must not be returned: %#v", data)
	}
}

func TestDossierDataMapsPersistedFieldsToDjangoSection(t *testing.T) {
	data := dossierData(
		EnterpriseProfile{ID: 7, Name: "华东制造"},
		DossierRecords{"contacts": {{ID: 3, ProfileID: 7, Section: "contacts", Fields: map[string]any{"name": "王工", "phone": "13800000000", "verification_status": "verified"}}}},
		"contacts", 1, 20,
	)
	contacts := data["contacts"].(map[string]any)
	items := contacts["items"].([]map[string]any)
	if len(items) != 1 || items[0]["name"] != "王工" || items[0]["phone"] != "13800000000" || items[0]["verification_status"] != "verified" {
		t.Fatalf("persisted record must retain section fields: %#v", contacts)
	}
}

func TestDossierDataUsesPersistedDetailRecords(t *testing.T) {
	data := dossierData(
		EnterpriseProfile{ID: 7, Name: "华东制造"},
		DossierRecords{
			"tenders": {{
				ID: 11, ProfileID: 7, Section: "tenders", SourceKey: "tender_public",
				SourceURL: "https://example.com/tender/11", ObservedAt: "2026-08-10 09:00:00",
				Fields: map[string]any{"project_name": "数字化升级项目", "amount": "1200000.25"},
			}},
		},
		"tenders", 1, 20,
	)
	tenders := data["tenders"].(map[string]any)
	items := tenders["items"].([]map[string]any)
	if len(items) != 1 || items[0]["project_name"] != "数字化升级项目" || items[0]["amount"] != "1200000.25" {
		t.Fatalf("persisted tender must retain dossier fields: %#v", tenders)
	}
	if items[0]["source_key"] != "tender_public" || items[0]["source_url"] != "https://example.com/tender/11" {
		t.Fatalf("persisted tender must retain safe provenance: %#v", items[0])
	}
}

func TestDossierSectionValidation(t *testing.T) {
	if !dossierSection("contacts") || !dossierSection("evidence") || dossierSection("public_records") {
		t.Fatal("dossier sections differ from the Python serializer contract")
	}
}
