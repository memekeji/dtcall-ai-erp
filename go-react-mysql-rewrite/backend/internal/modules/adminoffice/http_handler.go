package adminoffice

import (
	"encoding/json"
	"errors"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func (h Handler) Register(mux *http.ServeMux) {
	base := "/system/admin_office/"
	mux.HandleFunc("GET "+base+"meeting_room/", h.listRooms)
	mux.HandleFunc("POST "+base+"meeting_room/{rest...}", h.roomAction)
	mux.HandleFunc("GET "+base+"meeting_reservation/", h.listReservations)
	mux.HandleFunc("POST "+base+"meeting_reservation/{rest...}", h.reservationAction)
	mux.HandleFunc("GET "+base+"seal/", h.listSeals)
	mux.HandleFunc("POST "+base+"seal/{rest...}", h.sealAction)
	mux.HandleFunc("GET "+base+"seal_application/", h.listSealApplications)
	mux.HandleFunc("POST "+base+"seal_application/{rest...}", h.sealApplicationAction)
	mux.HandleFunc("GET "+base+"document_category/", h.listCategories)
	mux.HandleFunc("POST "+base+"document_category/{rest...}", h.categoryAction)
	mux.HandleFunc("GET "+base+"document/", h.listDocuments)
	mux.HandleFunc("GET "+base+"document/{id}/", h.documentDetail)
	mux.HandleFunc("GET "+base+"document/detail/{id}/", h.documentDetail)
	mux.HandleFunc("POST "+base+"document/{rest...}", h.documentAction)
}
func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}
func (h Handler) admin(r *http.Request) bool { return h.isAdmin != nil && h.isAdmin(r) }
func (h Handler) mustUser(w http.ResponseWriter, r *http.Request) (int64, bool) {
	id, ok := h.user(r)
	if !ok {
		write(w, 401, "登录已过期", nil)
		return 0, false
	}
	return id, true
}
func (h Handler) listRooms(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.mustUser(w, r); !ok {
		return
	}
	data, err := h.store.ListRooms(r.Context())
	if err != nil {
		write(w, 500, "会议室加载失败", []Room{})
		return
	}
	write(w, 200, "success", data)
}
func (h Handler) roomAction(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.mustUser(w, r); !ok {
		return
	}
	rest := segments(r)
	if len(rest) == 1 && rest[0] == "create" {
		h.saveRoom(w, r, 0)
		return
	}
	if len(rest) == 2 {
		id, ok := idPart(rest[1])
		if !ok {
			http.NotFound(w, r)
			return
		}
		switch rest[0] {
		case "update":
			h.saveRoom(w, r, id)
		case "delete":
			if err := h.store.DeleteRoom(r.Context(), id); err != nil {
				write(w, 404, "会议室不存在", nil)
			} else {
				write(w, 200, "会议室删除成功", nil)
			}
		default:
			http.NotFound(w, r)
		}
		return
	}
	http.NotFound(w, r)
}
func (h Handler) saveRoom(w http.ResponseWriter, r *http.Request, id int64) {
	_ = r.ParseForm()
	room := Room{ID: id, Name: strings.TrimSpace(r.FormValue("name")), Code: strings.TrimSpace(r.FormValue("code")), Location: strings.TrimSpace(r.FormValue("location")), Capacity: number(r.FormValue("capacity"), 10), HasProjector: yes(r.FormValue("has_projector")), HasWhiteboard: yes(r.FormValue("has_whiteboard")), HasTV: yes(r.FormValue("has_tv")), HasPhone: yes(r.FormValue("has_phone")), HasWiFi: yes(r.FormValue("has_wifi")), Equipment: strings.TrimSpace(firstForm(r, "equipment_list", "equipment")), Description: strings.TrimSpace(r.FormValue("description")), Status: strings.TrimSpace(r.FormValue("status"))}
	if room.Name == "" || room.Code == "" {
		write(w, 400, "请填写会议室名称和编码", nil)
		return
	}
	if room.Status == "" {
		room.Status = "active"
	}
	item, err := h.store.SaveRoom(r.Context(), room)
	if err != nil {
		write(w, 500, "会议室保存失败", nil)
		return
	}
	write(w, 200, "会议室保存成功", item)
}
func (h Handler) listReservations(w http.ResponseWriter, r *http.Request) {
	user, ok := h.mustUser(w, r)
	if !ok {
		return
	}
	data, err := h.store.ListReservations(r.Context(), user, h.admin(r))
	if err != nil {
		write(w, 500, "预订加载失败", []Reservation{})
		return
	}
	write(w, 200, "success", data)
}
func (h Handler) reservationAction(w http.ResponseWriter, r *http.Request) {
	user, ok := h.mustUser(w, r)
	if !ok {
		return
	}
	p := segments(r)
	if len(p) == 1 && p[0] == "create" {
		h.createReservation(w, r)
		return
	}
	if len(p) != 2 {
		http.NotFound(w, r)
		return
	}
	id, valid := idPart(p[1])
	if !valid {
		http.NotFound(w, r)
		return
	}
	switch p[0] {
	case "update":
		h.saveReservation(w, r, user, id)
	case "delete":
		if err := h.store.DeleteReservation(r.Context(), id, user, h.admin(r)); err != nil {
			write(w, 404, "预订不存在或无权操作", nil)
		} else {
			write(w, 200, "会议室预订已取消", nil)
		}
	case "approve", "reject":
		if !h.admin(r) {
			write(w, 403, "无审批权限", nil)
			return
		}
		status := "approved"
		if p[0] == "reject" {
			status = "rejected"
		}
		item, err := h.store.DecideReservation(r.Context(), id, user, status)
		if err != nil {
			write(w, 400, "预订审批失败", nil)
		} else {
			write(w, 200, "预订审批完成", item)
		}
	default:
		http.NotFound(w, r)
	}
}
func (h Handler) createReservation(w http.ResponseWriter, r *http.Request) {
	user, ok := h.mustUser(w, r)
	if !ok {
		return
	}
	h.saveReservation(w, r, user, 0)
}
func (h Handler) saveReservation(w http.ResponseWriter, r *http.Request, user, id int64) {
	_ = r.ParseForm()
	start, e1 := parseDate(firstForm(r, "start_time", "reservation_time"))
	end, e2 := parseDate(r.FormValue("end_time"))
	input := ReservationInput{ID: id, RoomID: int64number(firstForm(r, "room_id", "meeting_room")), Title: strings.TrimSpace(r.FormValue("title")), StartTime: start, EndTime: end, AttendeeIDs: ids(firstForm(r, "attendee_ids", "participants")), Description: strings.TrimSpace(firstForm(r, "description", "purpose", "remarks"))}
	if input.Title == "" || input.RoomID < 1 || e1 != nil || e2 != nil || !end.After(start) {
		write(w, 400, "请填写有效的会议室、主题和时间", nil)
		return
	}
	existing, err := h.store.ListReservations(r.Context(), user, true)
	if err != nil {
		write(w, 500, "预订校验失败", nil)
		return
	}
	for _, one := range existing {
		if one.ID != id && one.RoomID == input.RoomID && one.Status == "approved" && input.StartTime.Before(one.EndTime) && input.EndTime.After(one.StartTime) {
			write(w, 400, "会议室该时段已被占用", nil)
			return
		}
	}
	item, err := h.store.SaveReservation(r.Context(), user, input)
	if errors.Is(err, ErrConflict) {
		write(w, 400, "会议室该时段已被占用", nil)
		return
	}
	if err != nil {
		write(w, 500, "会议室预订保存失败", nil)
		return
	}
	write(w, 200, "会议室预订申请已提交", item)
}
func (h Handler) listSeals(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.mustUser(w, r); !ok {
		return
	}
	data, err := h.store.ListSeals(r.Context())
	if err != nil {
		write(w, 500, "印章加载失败", []Seal{})
		return
	}
	write(w, 200, "success", data)
}
func (h Handler) sealAction(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.mustUser(w, r); !ok {
		return
	}
	p := segments(r)
	if len(p) == 1 && p[0] == "create" {
		h.saveSeal(w, r, 0)
		return
	}
	if len(p) == 2 {
		id, ok := idPart(p[1])
		if !ok {
			http.NotFound(w, r)
			return
		}
		if p[0] == "update" {
			h.saveSeal(w, r, id)
			return
		}
		if p[0] == "delete" {
			if err := h.store.DeleteSeal(r.Context(), id); err != nil {
				write(w, 404, "印章不存在", nil)
			} else {
				write(w, 200, "印章删除成功", nil)
			}
			return
		}
	}
	http.NotFound(w, r)
}
func (h Handler) saveSeal(w http.ResponseWriter, r *http.Request, id int64) {
	_ = r.ParseForm()
	item, err := h.store.SaveSeal(r.Context(), Seal{ID: id, Name: strings.TrimSpace(r.FormValue("name")), SealType: strings.TrimSpace(firstForm(r, "seal_type", "type")), KeeperID: int64number(r.FormValue("keeper")), Location: strings.TrimSpace(r.FormValue("location")), Description: strings.TrimSpace(r.FormValue("description")), Active: !strings.EqualFold(r.FormValue("status"), "inactive")})
	if item.Name == "" || item.SealType == "" {
		write(w, 400, "请填写印章名称和类型", nil)
		return
	}
	if err != nil {
		write(w, 500, "印章保存失败", nil)
		return
	}
	write(w, 200, "印章保存成功", item)
}
func (h Handler) listSealApplications(w http.ResponseWriter, r *http.Request) {
	user, ok := h.mustUser(w, r)
	if !ok {
		return
	}
	data, err := h.store.ListSealApplications(r.Context(), user, h.admin(r))
	if err != nil {
		write(w, 500, "用印申请加载失败", []SealApplication{})
		return
	}
	write(w, 200, "success", data)
}
func (h Handler) sealApplicationAction(w http.ResponseWriter, r *http.Request) {
	user, ok := h.mustUser(w, r)
	if !ok {
		return
	}
	p := segments(r)
	if len(p) == 1 && p[0] == "create" {
		h.saveSealApplication(w, r, user, 0)
		return
	}
	if len(p) != 2 {
		http.NotFound(w, r)
		return
	}
	id, valid := idPart(p[1])
	if !valid {
		http.NotFound(w, r)
		return
	}
	switch p[0] {
	case "update":
		h.saveSealApplication(w, r, user, id)
	case "delete":
		if err := h.store.DeleteSealApplication(r.Context(), id, user, h.admin(r)); err != nil {
			write(w, 404, "申请不存在或无权操作", nil)
		} else {
			write(w, 200, "印章申请已取消", nil)
		}
	case "approve", "reject":
		if !h.admin(r) {
			write(w, 403, "无审批权限", nil)
			return
		}
		status := "approved"
		if p[0] == "reject" {
			status = "rejected"
		}
		item, err := h.store.DecideSealApplication(r.Context(), id, user, status, strings.TrimSpace(r.FormValue("approve_comment")))
		if err != nil {
			write(w, 400, "印章申请审批失败", nil)
		} else {
			write(w, 200, "印章申请审批完成", item)
		}
	default:
		http.NotFound(w, r)
	}
}
func (h Handler) saveSealApplication(w http.ResponseWriter, r *http.Request, user, id int64) {
	_ = r.ParseForm()
	input := SealApplicationInput{ID: id, SealID: int64number(r.FormValue("seal")), Purpose: strings.TrimSpace(r.FormValue("purpose")), DocumentTitle: strings.TrimSpace(r.FormValue("document_title")), UseDate: strings.TrimSpace(r.FormValue("use_date")), Copies: number(r.FormValue("copies"), 1)}
	if input.SealID < 1 || input.Purpose == "" || input.DocumentTitle == "" || input.UseDate == "" {
		write(w, 400, "请填写完整的用印申请", nil)
		return
	}
	item, err := h.store.SaveSealApplication(r.Context(), user, input)
	if err != nil {
		write(w, 500, "印章申请保存失败", nil)
		return
	}
	write(w, 200, "印章申请已提交", item)
}
func (h Handler) listCategories(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.mustUser(w, r); !ok {
		return
	}
	data, err := h.store.ListCategories(r.Context())
	if err != nil {
		write(w, 500, "公文分类加载失败", []DocumentCategory{})
		return
	}
	write(w, 200, "success", data)
}
func (h Handler) categoryAction(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.mustUser(w, r); !ok {
		return
	}
	p := segments(r)
	if len(p) == 1 && p[0] == "create" {
		h.saveCategory(w, r, 0)
		return
	}
	if len(p) == 2 {
		id, ok := idPart(p[1])
		if !ok {
			http.NotFound(w, r)
			return
		}
		if p[0] == "update" {
			h.saveCategory(w, r, id)
			return
		}
		if p[0] == "delete" {
			if err := h.store.DeleteCategory(r.Context(), id); err != nil {
				write(w, 404, "公文分类不存在", nil)
			} else {
				write(w, 200, "公文分类删除成功", nil)
			}
			return
		}
	}
	http.NotFound(w, r)
}
func (h Handler) saveCategory(w http.ResponseWriter, r *http.Request, id int64) {
	_ = r.ParseForm()
	category := DocumentCategory{ID: id, Name: strings.TrimSpace(r.FormValue("name")), Code: strings.TrimSpace(r.FormValue("code")), Description: strings.TrimSpace(r.FormValue("description")), Active: !strings.EqualFold(r.FormValue("is_active"), "false")}
	if category.Name == "" || category.Code == "" {
		write(w, 400, "请填写分类名称和编码", nil)
		return
	}
	item, err := h.store.SaveCategory(r.Context(), category)
	if err != nil {
		write(w, 500, "公文分类保存失败", nil)
		return
	}
	write(w, 200, "公文分类保存成功", item)
}
func (h Handler) listDocuments(w http.ResponseWriter, r *http.Request) {
	user, ok := h.mustUser(w, r)
	if !ok {
		return
	}
	data, err := h.store.ListDocuments(r.Context(), user, h.admin(r))
	if err != nil {
		write(w, 500, "公文加载失败", []Document{})
		return
	}
	write(w, 200, "success", data)
}
func (h Handler) documentDetail(w http.ResponseWriter, r *http.Request) {
	user, ok := h.mustUser(w, r)
	if !ok {
		return
	}
	id, valid := idPart(r.PathValue("id"))
	if !valid {
		http.NotFound(w, r)
		return
	}
	item, err := h.store.GetDocument(r.Context(), id, user, h.admin(r))
	if err != nil {
		write(w, 404, "公文不存在或无权查看", nil)
		return
	}
	write(w, 200, "success", item)
}
func (h Handler) documentAction(w http.ResponseWriter, r *http.Request) {
	user, ok := h.mustUser(w, r)
	if !ok {
		return
	}
	p := segments(r)
	if len(p) == 1 && p[0] == "create" {
		h.saveDocument(w, r, user, 0)
		return
	}
	if len(p) != 2 {
		http.NotFound(w, r)
		return
	}
	id, valid := idPart(p[1])
	if !valid {
		http.NotFound(w, r)
		return
	}
	switch p[0] {
	case "update":
		h.saveDocument(w, r, user, id)
	case "delete":
		if err := h.store.DeleteDocument(r.Context(), id, user, h.admin(r)); err != nil {
			write(w, 404, "公文不存在或无权操作", nil)
		} else {
			write(w, 200, "公文删除成功", nil)
		}
	case "submit", "approve", "reject", "publish":
		status := map[string]string{"submit": "pending", "approve": "approved", "reject": "rejected", "publish": "published"}[p[0]]
		if (p[0] == "approve" || p[0] == "reject" || p[0] == "publish") && !h.admin(r) {
			write(w, 403, "无审批或发布权限", nil)
			return
		}
		item, err := h.store.DecideDocument(r.Context(), id, user, status, strings.TrimSpace(r.FormValue("review_comment")))
		if err != nil {
			write(w, 400, "公文状态更新失败", nil)
		} else {
			write(w, 200, "公文状态已更新", item)
		}
	default:
		http.NotFound(w, r)
	}
}
func (h Handler) saveDocument(w http.ResponseWriter, r *http.Request, user, id int64) {
	_ = r.ParseForm()
	input := DocumentInput{ID: id, CategoryID: int64number(r.FormValue("category")), ReviewerID: int64number(r.FormValue("current_reviewer")), Title: strings.TrimSpace(r.FormValue("title")), Number: strings.TrimSpace(r.FormValue("document_number")), Content: strings.TrimSpace(r.FormValue("content")), Summary: strings.TrimSpace(r.FormValue("summary")), Urgency: strings.TrimSpace(r.FormValue("urgency")), SecurityLevel: strings.TrimSpace(r.FormValue("security_level")), Attachments: strings.TrimSpace(r.FormValue("attachments"))}
	if input.Title == "" || input.CategoryID < 1 || input.Content == "" {
		write(w, 400, "请填写完整的公文内容", nil)
		return
	}
	if input.Urgency == "" {
		input.Urgency = "normal"
	}
	if input.SecurityLevel == "" {
		input.SecurityLevel = "internal"
	}
	item, err := h.store.SaveDocument(r.Context(), user, input)
	if err != nil {
		write(w, 500, "公文保存失败", nil)
		return
	}
	write(w, 200, "公文保存成功", item)
}
func segments(r *http.Request) []string {
	return strings.Split(strings.Trim(r.PathValue("rest"), "/"), "/")
}
func idPart(value string) (int64, bool) {
	id, err := strconv.ParseInt(value, 10, 64)
	return id, err == nil && id > 0
}
func number(value string, fallback int) int {
	n, err := strconv.Atoi(strings.TrimSpace(value))
	if err != nil || n < 1 {
		return fallback
	}
	return n
}
func int64number(value string) int64 {
	n, _ := strconv.ParseInt(strings.TrimSpace(value), 10, 64)
	return n
}
func yes(value string) bool { return value == "1" || strings.EqualFold(value, "true") || value == "on" }
func firstForm(r *http.Request, names ...string) string {
	for _, name := range names {
		if value := strings.TrimSpace(r.FormValue(name)); value != "" {
			return value
		}
	}
	return ""
}
func ids(value string) []int64 {
	out := []int64{}
	for _, raw := range strings.Split(value, ",") {
		if id, ok := idPart(strings.TrimSpace(raw)); ok {
			out = append(out, id)
		}
	}
	return out
}
func parseDate(value string) (time.Time, error) {
	for _, layout := range []string{"2006-01-02 15:04:05", "2006-01-02T15:04", "2006-01-02"} {
		if parsed, err := time.ParseInLocation(layout, strings.TrimSpace(value), time.Local); err == nil {
			return parsed, nil
		}
	}
	return time.Time{}, errors.New("invalid time")
}
func write(w http.ResponseWriter, status int, message string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]any{"code": map[bool]int{true: 0, false: 1}[status < 400], "msg": message, "data": data})
}
