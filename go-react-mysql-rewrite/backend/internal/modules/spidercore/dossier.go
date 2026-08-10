package spidercore

var dossierSections = []string{
	"contacts", "people", "shareholders", "tenders", "jobs", "news",
	"ip_assets", "filings", "financing", "certificates", "digital_products", "evidence",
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
		data[name] = dossierPage(nil, pageForSection(section, name, page), limitForSection(section, name, limit))
	}
	// Go 的当前迁移已具备企业公开情报表。该字段是额外兼容信息，不替代
	// Django 的标准分组字段，便于新版工作台展示实际已采集记录。
	data["public_records"] = dossierPage(records, page, limit)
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

func dossierPage(records []PublicRecord, page, limit int) map[string]any {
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
	items := make([]PublicRecord, end-start)
	copy(items, records[start:end])
	return map[string]any{"items": items, "page": page, "limit": limit, "count": len(records), "has_next": end < len(records)}
}
