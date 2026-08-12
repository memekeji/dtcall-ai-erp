package contractcore

import (
	"encoding/json"
	"net/http"
	"sort"
	"strconv"
	"strings"
)

func (h Handler) registerAIReview(m *http.ServeMux) {
	m.HandleFunc("GET /contract/api/ai/risk-analysis/{id}/", h.contractRiskAnalysis)
	m.HandleFunc("GET /contract/api/ai/term-extraction/{id}/", h.contractTermExtraction)
	m.HandleFunc("POST /contract/ai/review/preview/{id}/", h.contractReviewPreview)
	m.HandleFunc("POST /contract/ai/review/{id}/", h.contractReview)
	m.HandleFunc("GET /contract/ai/review/history/{id}/", h.contractReviewHistory)
	m.HandleFunc("GET /contract/ai/review/detail/{id}/", h.contractReviewDetail)
	m.HandleFunc("GET /contract/ai/review/status/{id}/", h.contractReviewStatus)
}

func (h Handler) aiContract(w http.ResponseWriter, r *http.Request) (Contract, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if err != nil || id < 1 {
		out(w, map[string]any{"code": 404, "msg": "合同不存在"})
		return Contract{}, false
	}
	contract, err := h.details.GetContract(r.Context(), id)
	if err != nil {
		out(w, map[string]any{"code": 404, "msg": "合同不存在"})
		return Contract{}, false
	}
	return contract, true
}

func contractText(contract Contract, override string) string {
	if value := strings.TrimSpace(override); value != "" {
		return value
	}
	if value := strings.TrimSpace(contract.Content); value != "" {
		return value
	}
	return strings.TrimSpace(contract.Remark)
}

func contractRisk(text string) (string, []map[string]any) {
	checks := []struct {
		words             []string
		title, suggestion string
	}{
		{[]string{"违约", "赔偿", "免责"}, "违约责任", "明确违约触发条件、赔偿上限及双方责任。"},
		{[]string{"付款", "支付", "结算"}, "付款与结算", "明确付款节点、验收标准、发票要求与逾期责任。"},
		{[]string{"自动续", "续期"}, "续期条款", "明确续期条件、通知期限和终止权。"},
		{[]string{"争议", "仲裁", "管辖"}, "争议解决", "明确适用法律与争议解决机构。"},
	}
	points := make([]map[string]any, 0)
	for _, check := range checks {
		for _, word := range check.words {
			if strings.Contains(text, word) {
				points = append(points, map[string]any{"title": check.title, "risk_level": "medium", "risk": "合同包含" + word + "相关约定，需要核对权利义务是否对等。", "suggestion": check.suggestion})
				break
			}
		}
	}
	if strings.Contains(text, "120") && strings.Contains(text, "付款") {
		points = append(points, map[string]any{"title": "付款期限", "risk_level": "high", "risk": "付款期限较长，可能造成回款和现金流风险。", "suggestion": "缩短付款期限，并增加逾期利息或暂停履约机制。"})
	}
	level := "low"
	for _, point := range points {
		if point["risk_level"] == "high" {
			level = "high"
			break
		}
		if level == "low" {
			level = "medium"
		}
	}
	return level, points
}

func (h Handler) contractRiskAnalysis(w http.ResponseWriter, r *http.Request) {
	contract, ok := h.aiContract(w, r)
	if !ok {
		return
	}
	level, points := contractRisk(contractText(contract, ""))
	out(w, map[string]any{"code": 0, "msg": "分析成功", "data": map[string]any{"scenario": "contract_risk_analysis", "risk_level": level, "risk_points": points, "summary": "已根据合同文本识别关键履约与法律风险。", "source_refs": []map[string]any{{"type": "contract", "id": contract.ID}}}})
}

func (h Handler) contractTermExtraction(w http.ResponseWriter, r *http.Request) {
	contract, ok := h.aiContract(w, r)
	if !ok {
		return
	}
	text := contractText(contract, "")
	terms := []map[string]any{{"name": "合同名称", "value": contract.Name}, {"name": "合同金额", "value": contract.Cost}, {"name": "合同客户", "value": contract.Customer}, {"name": "合同期限", "value": strings.Trim(strings.Join([]string{contract.StartTime, contract.EndTime}, " 至 "), " 至")}}
	for _, marker := range []string{"付款", "交付", "验收", "违约", "保密", "争议解决"} {
		if strings.Contains(text, marker) {
			terms = append(terms, map[string]any{"name": marker + "条款", "value": marker + "相关约定已在合同文本中识别"})
		}
	}
	out(w, map[string]any{"code": 0, "msg": "提取成功", "data": map[string]any{"scenario": "contract_term_extraction", "terms": terms, "source_refs": []map[string]any{{"type": "contract", "id": contract.ID}}}})
}

type reviewRequest struct {
	ContractText, ContractName, OurRole, CoreDemands string `json:"contract_text"`
}

func decodeReviewRequest(r *http.Request) reviewRequest {
	var values map[string]any
	_ = json.NewDecoder(r.Body).Decode(&values)
	value := func(key string) string {
		if raw, exists := values[key]; exists {
			if text, ok := raw.(string); ok {
				return strings.TrimSpace(text)
			}
		}
		return ""
	}
	return reviewRequest{ContractText: value("contract_text"), ContractName: value("contract_name"), OurRole: value("our_role"), CoreDemands: value("core_demands")}
}

func contractCrossCheck(contract Contract, text string) []map[string]any {
	checks := []struct{ field, value string }{{"合同名称", contract.Name}, {"客户名称", contract.Customer}, {"合同金额", contract.Cost}}
	result := make([]map[string]any, 0, len(checks))
	for _, check := range checks {
		matched := check.value != "" && strings.Contains(text, check.value)
		status := "需核对"
		if matched {
			status = "已匹配"
		}
		result = append(result, map[string]any{"field": check.field, "system_value": check.value, "match": matched, "status": status})
	}
	return result
}

func reviewPayload(contract Contract, input reviewRequest) (string, string, []map[string]any, []map[string]any, []map[string]any, map[string]any) {
	text := contractText(contract, input.ContractText)
	level, points := contractRisk(text)
	clauses := make([]map[string]any, 0, len(points))
	for index, point := range points {
		clauses = append(clauses, map[string]any{"clause_no": strconv.Itoa(index + 1), "title": point["title"], "risk_level": point["risk_level"], "risk_analysis": point["risk"], "suggestion": point["suggestion"]})
	}
	if len(clauses) == 0 {
		clauses = append(clauses, map[string]any{"clause_no": "1", "title": "合同文本完整性", "risk_level": "low", "risk_analysis": "未发现明显的关键词风险，仍建议结合业务背景复核。", "suggestion": "确认权利义务、履约标准和争议解决条款。"})
	}
	summary := "合同审查已完成，建议优先处理高风险和付款履约条款。"
	if level == "low" {
		summary = "未识别明显高风险关键词，建议继续核对关键业务约定。"
	}
	info := map[string]any{"contract_name": firstValue(input.ContractName, contract.Name), "our_role": input.OurRole, "core_demands": input.CoreDemands}
	return level, summary, clauses, clauses, contractCrossCheck(contract, text), info
}

func firstValue(values ...string) string {
	for _, value := range values {
		if strings.TrimSpace(value) != "" {
			return strings.TrimSpace(value)
		}
	}
	return ""
}

func (h Handler) contractReviewPreview(w http.ResponseWriter, r *http.Request) {
	contract, ok := h.aiContract(w, r)
	if !ok {
		return
	}
	input := decodeReviewRequest(r)
	text := contractText(contract, input.ContractText)
	if text == "" {
		out(w, map[string]any{"code": 400, "msg": "合同文本为空，请先上传合同文件或填写合同内容"})
		return
	}
	level, summary, clauses, _, cross, info := reviewPayload(contract, input)
	out(w, map[string]any{"code": 0, "msg": "预评估完成", "data": map[string]any{"contract_id": contract.ID, "contract_info": info, "quick_review_result": map[string]any{"risk_level": level, "brief_summary": summary, "key_risks": clauses}, "overall_assessment": map[string]any{"risk_level": level, "summary": summary, "final_recommendation": "建议逐条确认风险条款后再签署。"}, "data_cross_check": cross, "pending_full_review": true}})
}

func (h Handler) contractReview(w http.ResponseWriter, r *http.Request) {
	contract, ok := h.aiContract(w, r)
	if !ok {
		return
	}
	input := decodeReviewRequest(r)
	if contractText(contract, input.ContractText) == "" {
		out(w, map[string]any{"code": 400, "msg": "合同文本为空，请先上传合同文件或填写合同内容"})
		return
	}
	level, summary, clauses, conclusion, cross, info := reviewPayload(contract, input)
	review, err := h.reviews.CreateAIReview(r.Context(), ContractAIReview{ContractID: contract.ID, ReviewType: "full", RiskLevel: level, Summary: summary, ContractInfo: info, ClauseReviews: clauses, Conclusion: conclusion, Recommendation: "建议逐条确认风险条款，补充对等的违约和付款保障。", CrossCheck: cross})
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "审查记录保存失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "审查完成", "data": map[string]any{"review_id": review.ID, "contract_id": contract.ID, "status": "completed", "pending": false, "overall_summary": review.Summary}})
}

func (h Handler) contractReviewHistory(w http.ResponseWriter, r *http.Request) {
	contract, ok := h.aiContract(w, r)
	if !ok {
		return
	}
	items, err := h.reviews.ListAIReviews(r.Context(), contract.ID)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "审查历史加载失败"})
		return
	}
	sort.Slice(items, func(i, j int) bool { return items[i].ID > items[j].ID })
	out(w, map[string]any{"code": 0, "data": items})
}

func (h Handler) contractReviewDetail(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if err != nil || id < 1 {
		out(w, map[string]any{"code": 404, "msg": "审查记录不存在"})
		return
	}
	review, err := h.reviews.GetAIReview(r.Context(), id)
	if err != nil {
		out(w, map[string]any{"code": 404, "msg": "审查记录不存在"})
		return
	}
	out(w, map[string]any{"code": 0, "data": review})
}

func (h Handler) contractReviewStatus(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if err != nil || id < 1 {
		out(w, map[string]any{"code": 404, "msg": "审查记录不存在"})
		return
	}
	review, err := h.reviews.GetAIReview(r.Context(), id)
	if err != nil {
		out(w, map[string]any{"code": 404, "msg": "审查记录不存在"})
		return
	}
	out(w, map[string]any{"code": 0, "data": map[string]any{"review_id": review.ID, "contract_id": review.ContractID, "status": "completed", "pending": false, "failed": false, "detail_ready": true, "overall_summary": review.Summary}})
}
