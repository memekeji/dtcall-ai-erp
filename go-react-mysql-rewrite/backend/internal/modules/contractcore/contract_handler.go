package contractcore

import (
	"encoding/csv"
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func (h Handler) registerContracts(m *http.ServeMux) {
	m.HandleFunc("GET /contract/sales/export/", h.contractExport("sales"))
	m.HandleFunc("GET /contract/archive/export/", h.contractExport("archive"))
	m.HandleFunc("GET /contract/terminate/export/", h.contractExport("terminate"))
	m.HandleFunc("GET /contract/cancel/export/", h.contractExport("cancel"))
	m.HandleFunc("GET /contract/sales/", h.contractList)
	m.HandleFunc("GET /contract/sales/datalist/", h.contractList)
	m.HandleFunc("GET /contract/datalist/", h.contractList)
	m.HandleFunc("POST /contract/sales/add/", h.contractCreate)
	m.HandleFunc("POST /contract/sales/update/{id}/", h.contractUpdate)
	m.HandleFunc("POST /contract/update/{id}/", h.contractUpdate)
	m.HandleFunc("POST /contract/sales/del/", h.contractDelete)
	m.HandleFunc("POST /contract/del/", h.contractDelete)
	if h.details != nil {
		m.HandleFunc("GET /contract/sales/view/{id}/", h.contractDetail)
		m.HandleFunc("GET /contract/view/{id}/", h.contractDetail)
	}
}

func (h Handler) contractExport(lifecycle string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		filter := ContractFilter{Search: strings.TrimSpace(r.URL.Query().Get("search")), Page: 1, Limit: contractPositive(r.URL.Query().Get("limit"), 10000)}
		if lifecycle != "sales" {
			filter.Lifecycle = lifecycle
		}
		items, _, err := h.contracts.ListContracts(r.Context(), filter)
		if err != nil {
			out(w, map[string]any{"code": 1, "msg": "合同导出失败"})
			return
		}
		w.Header().Set("Content-Type", "text/csv; charset=utf-8")
		w.Header().Set("Content-Disposition", `attachment; filename="contracts.csv"`)
		_, _ = w.Write([]byte{0xEF, 0xBB, 0xBF})
		writer := csv.NewWriter(w)
		_ = writer.Write([]string{"ID", "合同编号", "合同名称", "客户", "合同金额", "审核状态", "签订日期", "开始日期", "结束日期", "创建时间"})
		for _, item := range items {
			_ = writer.Write([]string{strconv.FormatInt(item.ID, 10), item.Code, item.Name, item.Customer, item.Cost, contractStatusLabel(item.CheckStatus), item.SignTime, item.StartTime, item.EndTime, item.CreateTime})
		}
		writer.Flush()
	}
}

func contractStatusLabel(status int64) string {
	return map[int64]string{0: "待审核", 1: "审核中", 2: "审核通过", 3: "审核不通过", 4: "撤销审核"}[status]
}

func (h Handler) contractList(w http.ResponseWriter, r *http.Request) {
	status := int64(-1)
	if raw := strings.TrimSpace(r.URL.Query().Get("status")); raw != "" {
		parsed, err := strconv.ParseInt(raw, 10, 64)
		if err != nil || parsed < 0 || parsed > 4 {
			out(w, map[string]any{"code": 1, "msg": "审核状态参数错误", "data": []Contract{}})
			return
		}
		status = parsed
	}
	items, count, err := h.contracts.ListContracts(r.Context(), ContractFilter{Search: strings.TrimSpace(r.URL.Query().Get("search")), Status: status, Lifecycle: strings.TrimSpace(r.URL.Query().Get("lifecycle")), Page: contractPositive(r.URL.Query().Get("page"), 1), Limit: contractPositive(r.URL.Query().Get("limit"), 20)})
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "合同加载失败", "data": []Contract{}})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}

func (h Handler) contractDetail(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if err != nil || id < 1 {
		out(w, map[string]any{"code": 1, "msg": "合同不存在"})
		return
	}
	item, err := h.details.GetContract(r.Context(), id)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "合同不存在"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": item})
}

func (h Handler) contractCreate(w http.ResponseWriter, r *http.Request) {
	input, message := contractInput(r)
	if message != "" {
		out(w, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.contracts.CreateContract(r.Context(), input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "添加失败，请检查合同编号是否重复"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "添加成功", "data": map[string]int64{"id": item.ID}})
}

func (h Handler) contractUpdate(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	patch, message := contractPatchInput(r)
	if err != nil || id < 1 || message != "" {
		out(w, map[string]any{"code": 1, "msg": messageOr(message, "合同ID错误")})
		return
	}
	if h.currentUser != nil {
		if userID, ok := h.currentUser(r); ok && userID > 0 {
			patch.Fields["admin_id"] = userID
		}
	}
	if h.contractPatch == nil || h.contractPatch.PatchContract(r.Context(), id, patch) != nil {
		out(w, map[string]any{"code": 1, "msg": "合同不存在或无法更新"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "更新成功"})
}

func contractPatchInput(r *http.Request) (ContractPatch, string) {
	values, err := contractRequestFields(r)
	if err != nil {
		return ContractPatch{}, "合同更新数据格式错误"
	}
	if _, ok := values["cate_id"]; !ok {
		if value, exists := values["category_id"]; exists {
			values["cate_id"] = value
		}
	}
	fields := map[string]any{}
	for _, key := range []string{"code", "name", "subject_id", "customer", "contact_name", "contact_mobile", "contact_address", "share_ids", "file_ids", "content", "remark", "check_uids", "check_last_uid", "check_history_uids", "check_copy_uids"} {
		if value, ok := values[key]; ok {
			fields[key] = value
		}
	}
	for _, key := range []string{"pid", "cate_id", "types", "customer_id", "prepared_uid", "sign_uid", "keeper_uid", "did", "is_tax", "check_status", "check_flow_id", "check_step_sort"} {
		if value, ok := values[key]; ok {
			fields[key] = contractLooseInt(value)
		}
	}
	for _, key := range []string{"cost", "tax"} {
		if value, ok := values[key]; ok {
			amount, err := strconv.ParseFloat(strings.TrimSpace(value), 64)
			if err != nil || amount < 0 {
				return ContractPatch{}, "金额不能小于0"
			}
			fields[key] = strings.TrimSpace(value)
		}
	}
	for _, key := range []string{"sign_time", "start_time", "end_time"} {
		if value, ok := values[key]; ok {
			if timestamp, err := contractDate(value); err == nil {
				fields[key] = timestamp
			}
		}
	}
	if start, ok := fields["start_time"].(int64); ok {
		if end, ok := fields["end_time"].(int64); ok && end <= start {
			return ContractPatch{}, "结束时间必须大于开始时间"
		}
	}
	if taxIncluded, ok := fields["is_tax"].(int64); ok && taxIncluded != 1 {
		fields["tax"] = "0"
	}
	if len(fields) == 0 {
		return ContractPatch{}, "没有可更新的合同信息"
	}
	return ContractPatch{Fields: fields}, ""
}

func (h Handler) contractDelete(w http.ResponseWriter, r *http.Request) {
	var payload struct {
		ID  int64   `json:"id"`
		IDs []int64 `json:"ids"`
	}
	if json.NewDecoder(r.Body).Decode(&payload) != nil {
		out(w, map[string]any{"code": 1, "msg": "缺少合同ID"})
		return
	}
	if payload.ID > 0 {
		payload.IDs = append(payload.IDs, payload.ID)
	}
	if len(payload.IDs) == 0 {
		out(w, map[string]any{"code": 1, "msg": "缺少合同ID"})
		return
	}
	for _, id := range payload.IDs {
		if id < 1 {
			out(w, map[string]any{"code": 1, "msg": "缺少合同ID"})
			return
		}
	}
	if err := h.contracts.DeleteContract(r.Context(), payload.IDs); err != nil {
		out(w, map[string]any{"code": 1, "msg": "未找到可删除的合同记录"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "删除成功"})
}

func contractInput(r *http.Request) (ContractInput, string) {
	value := contractRequestValue(r)
	input := ContractInput{Code: strings.TrimSpace(value("code")), Name: strings.TrimSpace(value("name")), Customer: strings.TrimSpace(value("customer")), Cost: strings.TrimSpace(value("cost")), Content: strings.TrimSpace(value("content")), Remark: strings.TrimSpace(value("remark")), Tax: strings.TrimSpace(value("tax")), TaxIncluded: value("is_tax") == "true" || value("is_tax") == "1"}
	var ok bool
	if input.CustomerID, ok = contractInt(value("customer_id")); !ok {
		return ContractInput{}, "请填写合同必填信息"
	}
	if input.CategoryID, ok = contractInt(value("category_id")); !ok {
		return ContractInput{}, "请填写合同必填信息"
	}
	if input.Types, ok = contractInt(value("types")); !ok || input.Types < 1 || input.Types > 3 {
		return ContractInput{}, "请填写合同必填信息"
	}
	var err error
	if input.SignTime, err = contractDate(value("sign_time")); err != nil {
		return ContractInput{}, "请填写合同必填信息"
	}
	if input.StartTime, err = contractDate(value("start_time")); err != nil {
		return ContractInput{}, "请填写合同必填信息"
	}
	if input.EndTime, err = contractDate(value("end_time")); err != nil || input.EndTime < input.StartTime {
		return ContractInput{}, "请填写合同必填信息"
	}
	if input.Code == "" || input.Name == "" || input.Customer == "" || input.Cost == "" {
		return ContractInput{}, "请填写合同必填信息"
	}
	if _, err := strconv.ParseFloat(input.Cost, 64); err != nil {
		return ContractInput{}, "请填写合同必填信息"
	}
	if input.Tax == "" {
		input.Tax = "0"
	}
	if _, err := strconv.ParseFloat(input.Tax, 64); err != nil {
		return ContractInput{}, "请填写合同必填信息"
	}
	return input, ""
}

func contractRequestValue(r *http.Request) func(string) string {
	if !strings.Contains(r.Header.Get("Content-Type"), "application/json") {
		_ = r.ParseForm()
		return r.FormValue
	}
	values := map[string]any{}
	decoder := json.NewDecoder(r.Body)
	decoder.UseNumber()
	if decoder.Decode(&values) != nil {
		return func(string) string { return "" }
	}
	return func(key string) string {
		value, ok := values[key]
		if !ok || value == nil {
			return ""
		}
		switch typed := value.(type) {
		case string:
			return typed
		case json.Number:
			return typed.String()
		case bool:
			return strconv.FormatBool(typed)
		default:
			return ""
		}
	}
}

func contractRequestFields(r *http.Request) (map[string]string, error) {
	if !strings.Contains(r.Header.Get("Content-Type"), "application/json") {
		if err := r.ParseForm(); err != nil {
			return nil, err
		}
		values := make(map[string]string, len(r.PostForm))
		for key, raw := range r.PostForm {
			if len(raw) > 0 {
				values[key] = raw[0]
			}
		}
		return values, nil
	}
	decoded := map[string]any{}
	decoder := json.NewDecoder(r.Body)
	decoder.UseNumber()
	if err := decoder.Decode(&decoded); err != nil {
		return nil, err
	}
	values := make(map[string]string, len(decoded))
	for key, value := range decoded {
		switch typed := value.(type) {
		case string:
			values[key] = typed
		case json.Number:
			values[key] = typed.String()
		case bool:
			values[key] = strconv.FormatBool(typed)
		}
	}
	return values, nil
}

func contractLooseInt(raw string) int64 {
	value, err := strconv.ParseInt(strings.TrimSpace(raw), 10, 64)
	if err != nil {
		return 0
	}
	return value
}

func contractInt(raw string) (int64, bool) {
	value, err := strconv.ParseInt(strings.TrimSpace(raw), 10, 64)
	return value, err == nil && value > 0
}

func contractDate(raw string) (int64, error) {
	raw = strings.TrimSpace(raw)
	if value, err := strconv.ParseInt(raw, 10, 64); err == nil && value > 0 {
		return value, nil
	}
	value, err := time.ParseInLocation("2006-01-02", raw, time.Local)
	if err != nil {
		return 0, err
	}
	return value.Unix(), nil
}

func contractPositive(raw string, fallback int) int {
	value, err := strconv.Atoi(raw)
	if err != nil || value < 1 {
		return fallback
	}
	return value
}
