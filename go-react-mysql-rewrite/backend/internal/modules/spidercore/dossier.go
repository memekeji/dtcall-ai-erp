package spidercore

var dossierSections = []string{
	"contacts", "people", "shareholders", "tenders", "jobs", "news",
	"ip_assets", "filings", "financing", "certificates", "digital_products", "evidence",
}

var dossierSectionFields = map[string][]string{
	"contacts":         {"name", "position", "phone", "email", "type", "public_purpose", "verification_status", "confidence"},
	"people":           {"name", "position"},
	"shareholders":     {"name", "ownership_ratio", "subscribed_capital"},
	"tenders":          {"project_name", "tender_date", "purchaser", "winning_bidder", "amount", "contact_name", "contact_phone"},
	"jobs":             {"title", "salary", "education", "experience", "location", "status"},
	"news":             {"title", "published_at", "sentiment", "risk_tag"},
	"ip_assets":        {"asset_type", "name", "registration_number", "status"},
	"filings":          {"website_name", "domain", "filing_number", "status"},
	"financing":        {"round", "financing_date", "amount", "investor_name"},
	"certificates":     {"name", "certificate_number", "valid_from", "valid_until", "status"},
	"digital_products": {"product_type", "name", "public_url", "public_account", "status"},
	"evidence":         {"field_name", "field_value", "evidence_snippet", "confidence", "is_current", "is_conflicting"},
}

func dossierSection(value string) bool {
	for _, section := range dossierSections {
		if value == section {
			return true
		}
	}
	return false
}

func dossierData(profile EnterpriseProfile, records []PublicRecord, section string, page, limit int) map[string]any {
	identity := map[string]any{
		"id": profile.ID, "customer_id": profile.CustomerID, "name": profile.Name,
		"unified_credit_code": profile.UnifiedCreditCode, "legal_person": profile.LegalPerson,
		"registered_address": profile.RegisteredAddress, "website": profile.Website,
		"filing_domain": profile.FilingDomain, "completeness": profile.Completeness,
		"confidence": profile.Confidence, "marketing_eligible": profile.MarketingEligible,
	}
	data := map[string]any{"identity": identity}
	for _, name := range dossierSections {
		if section != "" && section != name {
			continue
		}
		data[name] = dossierPage(sectionRecords(records, name), pageForSection(section, name, page), limitForSection(section, name, limit))
	}
	return data
}

func pageForSection(selected, section string, page int) int {
	if selected == section {
		return page
	}
	return 1
}

func limitForSection(selected, section string, limit int) int {
	if selected == section {
		return limit
	}
	return 20
}

func sectionRecords(records []PublicRecord, section string) []map[string]any {
	fields := dossierSectionFields[section]
	items := make([]map[string]any, 0)
	for _, record := range records {
		if record.Category != section {
			continue
		}
		item := map[string]any{
			"source_key":        fieldValue(record.ExtraFields, "source_key"),
			"source_record_key": fieldValue(record.ExtraFields, "source_record_key"),
			"source_url":        fieldValue(record.ExtraFields, "source_url"),
			"observed_at":       record.CreatedAt,
		}
		for _, field := range fields {
			item[field] = fieldValue(record.ExtraFields, field)
		}
		applyRecordTitleFallback(item, section, record)
		items = append(items, item)
	}
	return items
}

func fieldValue(fields map[string]any, name string) any {
	if fields == nil {
		return ""
	}
	if value, ok := fields[name]; ok {
		return value
	}
	return ""
}

func applyRecordTitleFallback(item map[string]any, section string, record PublicRecord) {
	if record.Title == "" {
		return
	}
	field := "title"
	switch section {
	case "contacts", "people", "shareholders", "certificates", "digital_products":
		field = "name"
	case "tenders":
		field = "project_name"
	case "ip_assets":
		field = "name"
	case "evidence":
		field = "field_value"
	}
	if value, ok := item[field].(string); !ok || value == "" {
		item[field] = record.Title
	}
}

func dossierPage(records []map[string]any, page, limit int) map[string]any {
	if page < 1 {
		page = 1
	}
	if limit < 1 {
		limit = 20
	}
	start := (page - 1) * limit
	if start > len(records) {
		start = len(records)
	}
	end := start + limit
	if end > len(records) {
		end = len(records)
	}
	items := make([]map[string]any, end-start)
	copy(items, records[start:end])
	return map[string]any{"items": items, "page": page, "limit": limit, "count": len(records), "has_next": end < len(records)}
}
