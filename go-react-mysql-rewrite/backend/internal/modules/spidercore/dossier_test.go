package spidercore

import "testing"

func TestDossierDataKeepsDjangoSectionEnvelope(t *testing.T) {
	data := dossierData(
		EnterpriseProfile{ID: 7, CustomerID: 12, Name: "华东制造", MarketingEligible: true},
		[]PublicRecord{{ID: 3, ProfileID: 7, Title: "专利"}, {ID: 4, ProfileID: 7, Title: "商标"}},
		"contacts", 2, 1,
	)
	identity, ok := data["identity"].(map[string]any)
	if !ok || identity["customer_id"] != int64(12) || identity["name"] != "华东制造" {
		t.Fatalf("unexpected identity: %#v", data["identity"])
	}
	contacts, ok := data["contacts"].(map[string]any)
	if !ok || contacts["page"] != 2 || contacts["limit"] != 1 {
		t.Fatalf("unexpected selected section: %#v", data["contacts"])
	}
	if _, exists := data["people"]; exists {
		t.Fatalf("unselected section should not be returned: %#v", data)
	}
	publicRecords, ok := data["public_records"].(map[string]any)
	if !ok || publicRecords["count"] != 2 || publicRecords["has_next"] != false {
		t.Fatalf("unexpected public records: %#v", data["public_records"])
	}
}

func TestDossierSectionValidation(t *testing.T) {
	if !dossierSection("contacts") || !dossierSection("evidence") || dossierSection("public_records") {
		t.Fatal("dossier sections differ from the Python serializer contract")
	}
}
