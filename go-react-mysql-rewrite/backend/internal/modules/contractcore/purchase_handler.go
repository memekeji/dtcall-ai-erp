package contractcore

import (
	"encoding/csv"
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func (h Handler) registerPurchases(m *http.ServeMux) {
	m.HandleFunc("GET /contract/purchase/export/", h.purchaseExport)
	m.HandleFunc("GET /contract/purchase/", h.purchaseList)
	m.HandleFunc("GET /contract/purchase/datalist/", h.purchaseList)
	m.HandleFunc("POST /contract/purchase/add/", h.purchaseCreate)
	m.HandleFunc("GET /contract/purchase/view/{id}/", h.purchaseDetail)
	m.HandleFunc("GET /contract/purchase/edit/{id}/", h.purchaseDetail)
	m.HandleFunc("POST /contract/purchase/update/{id}/", h.purchaseUpdate)
	m.HandleFunc("POST /contract/purchase/del/", h.purchaseDelete)
	m.HandleFunc("POST /contract/purchase/approval/action/", h.purchaseApprovalAction)
}

func (h Handler) purchaseExport(w http.ResponseWriter, r *http.Request) {
	items, _, err := h.purchases.ListPurchases(r.Context(), PurchaseFilter{Search: strings.TrimSpace(r.URL.Query().Get("search")), Page: 1, Limit: contractPositive(r.URL.Query().Get("limit"), 10000)})
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "采购合同导出失败"})
		return
	}
	w.Header().Set("Content-Type", "text/csv; charset=utf-8")
	w.Header().Set("Content-Disposition", `attachment; filename="purchase-contracts.csv"`)
	_, _ = w.Write([]byte{0xEF, 0xBB, 0xBF})
	writer := csv.NewWriter(w)
	_ = writer.Write([]string{"ID", "采购编号", "采购名称", "采购分类", "采购金额", "审核状态", "签订日期", "开始日期", "结束日期", "创建时间"})
	for _, item := range items {
		_ = writer.Write([]string{strconv.FormatInt(item.ID, 10), item.Code, item.Name, item.Category, item.Amount, contractStatusLabel(item.CheckStatus), item.SignTime, item.StartTime, item.EndTime, item.CreateTime})
	}
	writer.Flush()
}

func (h Handler) purchaseList(w http.ResponseWriter, r *http.Request) {
	status := int64(-1)
	if raw := strings.TrimSpace(r.URL.Query().Get("status")); raw != "" {
		parsed, err := strconv.ParseInt(raw, 10, 64)
		if err != nil || parsed < 0 || parsed > 4 {
			out(w, map[string]any{"code": 1, "msg": "审核状态参数错误", "data": []Purchase{}})
			return
		}
		status = parsed
	}
	items, count, err := h.purchases.ListPurchases(r.Context(), PurchaseFilter{Search: strings.TrimSpace(r.URL.Query().Get("search")), Status: status, Page: contractPositive(r.URL.Query().Get("page"), 1), Limit: contractPositive(r.URL.Query().Get("limit"), 20)})
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "采购合同加载失败", "data": []Purchase{}})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}

func (h Handler) purchaseDetail(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if err != nil || id < 1 {
		out(w, map[string]any{"code": 1, "msg": "采购合同不存在"})
		return
	}
	item, err := h.purchases.GetPurchase(r.Context(), id)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "采购合同不存在"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": item})
}

func (h Handler) purchaseCreate(w http.ResponseWriter, r *http.Request) {
	input, message := purchaseInput(r)
	if message != "" {
		out(w, map[string]any{"code": 1, "msg": message})
		return
	}
	if h.currentUser != nil {
		if userID, ok := h.currentUser(r); ok && userID > 0 {
			input.AdminID = userID
			if input.PreparedUID < 1 {
				input.PreparedUID = userID
			}
			if input.SignUID < 1 {
				input.SignUID = userID
			}
			if input.KeeperUID < 1 {
				input.KeeperUID = userID
			}
		}
	}
	item, err := h.purchases.CreatePurchase(r.Context(), input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "添加失败，请检查采购合同信息后重试"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "添加成功", "data": map[string]int64{"id": item.ID}})
}

func (h Handler) purchaseUpdate(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	patch, message := purchasePatchInput(r)
	if err != nil || id < 1 || message != "" {
		out(w, map[string]any{"code": 1, "msg": messageOr(message, "采购合同ID错误")})
		return
	}
	if h.currentUser != nil {
		if userID, ok := h.currentUser(r); ok && userID > 0 {
			patch.Fields["admin_id"] = userID
		}
	}
	if h.purchasePatch == nil || h.purchasePatch.PatchPurchase(r.Context(), id, patch) != nil {
		out(w, map[string]any{"code": 1, "msg": "更新失败，请检查采购合同信息后重试"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "更新成功"})
}

func (h Handler) purchaseDelete(w http.ResponseWriter, r *http.Request) {
	ids, message := contractDeleteIDs(r, "采购")
	if message != "" {
		out(w, map[string]any{"code": 1, "msg": message})
		return
	}
	if err := h.purchases.DeletePurchase(r.Context(), ids); err != nil {
		out(w, map[string]any{"code": 1, "msg": "未找到可删除的采购记录"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "删除成功"})
}

func (h Handler) purchaseApprovalAction(w http.ResponseWriter, r *http.Request) {
	actorID, ok := h.authenticatedActor(w, r)
	if !ok {
		return
	}
	action, message := approvalActionInput(r)
	if message != "" {
		out(w, map[string]any{"code": 1, "msg": message})
		return
	}
	action.ActorID = actorID
	if err := h.purchases.TransitionPurchase(r.Context(), action); err != nil {
		out(w, map[string]any{"code": 1, "msg": "审批操作失败，请确认采购合同状态后重试"})
		return
	}
	status := map[string]int64{"approval_submit": 1, "approval_approve": 2, "approval_reject": 3, "approval_revoke": 4}[action.Kind]
	out(w, map[string]any{"code": 0, "msg": contractApprovalMessage(action.Kind), "approval_status": status})
}

func purchaseInput(r *http.Request) (PurchaseInput, string) {
	_ = r.ParseForm()
	input := PurchaseInput{
		Name: strings.TrimSpace(r.FormValue("name")), Code: strings.TrimSpace(r.FormValue("code")), Amount: strings.TrimSpace(r.FormValue("amount")), Remark: strings.TrimSpace(r.FormValue("remark")),
		ShareIDs: strings.TrimSpace(r.FormValue("share_ids")), CheckUIDs: strings.TrimSpace(r.FormValue("check_uids")), CheckHistoryUIDs: strings.TrimSpace(r.FormValue("check_history_uids")), FileIDs: strings.TrimSpace(r.FormValue("file_ids")),
	}
	var ok bool
	if input.CategoryID, ok = contractInt(r.FormValue("cate_id")); !ok {
		return PurchaseInput{}, "请完整填写采购合同必填信息"
	}
	input.ProjectID, _ = contractOptionalInt(r.FormValue("project_id"))
	input.Types, _ = contractOptionalInt(r.FormValue("types"))
	input.CheckStatus, _ = contractOptionalInt(r.FormValue("check_status"))
	input.PreparedUID, _ = contractOptionalInt(r.FormValue("prepared_uid"))
	input.SignUID, _ = contractOptionalInt(r.FormValue("sign_uid"))
	input.KeeperUID, _ = contractOptionalInt(r.FormValue("keeper_uid"))
	if input.Name == "" || input.Code == "" || input.Amount == "" {
		return PurchaseInput{}, "请完整填写采购合同必填信息"
	}
	amount, err := strconv.ParseFloat(input.Amount, 64)
	if err != nil || amount <= 0 {
		return PurchaseInput{}, "采购金额必须大于0"
	}
	for field, target := range map[string]*time.Time{"sign_time": &input.SignTime, "start_time": &input.StartTime, "end_time": &input.EndTime} {
		value, err := time.Parse("2006-01-02", strings.TrimSpace(r.FormValue(field)))
		if err != nil {
			return PurchaseInput{}, "请选择有效的日期"
		}
		*target = value
	}
	if !input.EndTime.After(input.StartTime) {
		return PurchaseInput{}, "结束时间必须大于开始时间"
	}
	return input, ""
}

func purchasePatchInput(r *http.Request) (PurchasePatch, string) {
	values, err := contractRequestFields(r)
	if err != nil {
		return PurchasePatch{}, "采购合同更新数据格式错误"
	}
	fields := map[string]any{}
	for _, key := range []string{"name", "code", "remark", "share_ids", "check_uids", "check_history_uids", "file_ids"} {
		if value, ok := values[key]; ok {
			fields[key] = value
		}
	}
	for _, key := range []string{"cate_id", "types", "check_status"} {
		if value, ok := values[key]; ok {
			fields[key] = contractLooseInt(value)
		}
	}
	if value, ok := values["project_id"]; ok {
		fields["project_id"] = nullableID(contractLooseInt(value))
	}
	for _, key := range []string{"prepared_uid", "sign_uid", "keeper_uid"} {
		if value, ok := values[key]; ok {
			fields[key] = nullableID(contractLooseInt(value))
		}
	}
	if value, ok := values["amount"]; ok {
		amount, err := strconv.ParseFloat(strings.TrimSpace(value), 64)
		if err != nil || amount < 0 {
			return PurchasePatch{}, "采购金额不能小于0"
		}
		fields["amount"] = strings.TrimSpace(value)
	}
	for _, key := range []string{"sign_time", "start_time", "end_time"} {
		if value, ok := values[key]; ok {
			if date, err := time.Parse("2006-01-02", strings.TrimSpace(value)); err == nil {
				fields[key] = date
			}
		}
	}
	if start, ok := fields["start_time"].(time.Time); ok {
		if end, ok := fields["end_time"].(time.Time); ok && !end.After(start) {
			return PurchasePatch{}, "结束时间必须大于开始时间"
		}
	}
	if len(fields) == 0 {
		return PurchasePatch{}, "没有可更新的采购合同信息"
	}
	return PurchasePatch{Fields: fields}, ""
}

func contractOptionalInt(raw string) (int64, bool) {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return 0, true
	}
	value, err := strconv.ParseInt(raw, 10, 64)
	return value, err == nil && value >= 0
}

func contractDeleteIDs(r *http.Request, label string) ([]int64, string) {
	var payload struct {
		ID  int64   `json:"id"`
		IDs []int64 `json:"ids"`
	}
	if json.NewDecoder(r.Body).Decode(&payload) != nil {
		return nil, "缺少" + label + "ID"
	}
	if payload.ID > 0 {
		payload.IDs = append(payload.IDs, payload.ID)
	}
	if len(payload.IDs) == 0 {
		return nil, "缺少" + label + "ID"
	}
	for _, id := range payload.IDs {
		if id < 1 {
			return nil, "缺少" + label + "ID"
		}
	}
	return payload.IDs, ""
}

func approvalActionInput(r *http.Request) (ContractAction, string) {
	var payload struct {
		ID       int64  `json:"id"`
		RecordID int64  `json:"record_id"`
		Action   string `json:"action"`
		Comment  string `json:"comment"`
		Notes    string `json:"notes"`
	}
	if json.NewDecoder(r.Body).Decode(&payload) != nil {
		return ContractAction{}, "缺少合同ID"
	}
	if payload.ID < 1 {
		payload.ID = payload.RecordID
	}
	kind, _ := contractApprovalKind(payload.Action)
	if payload.ID < 1 || kind == "" {
		return ContractAction{}, "审批操作参数错误"
	}
	remark := strings.TrimSpace(payload.Comment)
	if remark == "" {
		remark = strings.TrimSpace(payload.Notes)
	}
	return ContractAction{ID: payload.ID, Kind: kind, Remark: remark}, ""
}

func contractApprovalMessage(kind string) string {
	return map[string]string{"approval_submit": "已提交审批", "approval_approve": "审批已通过", "approval_reject": "审批已驳回", "approval_revoke": "已撤销审批"}[kind]
}

func messageOr(message, fallback string) string {
	if message == "" {
		return fallback
	}
	return message
}
