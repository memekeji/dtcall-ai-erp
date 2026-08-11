package oameeting

import (
	"crypto/rand"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

const maxAudioUploadSize int64 = 100 << 20

var audioExtensions = map[string]bool{
	".mp3": true, ".wav": true, ".flac": true, ".ogg": true, ".aac": true, ".wma": true,
}

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /oa/meeting/datalist/", h.list)
	mux.HandleFunc("GET /oa/meeting/list/", h.list)
	mux.HandleFunc("GET /oa/meeting/view/{id}/", h.detail)
	mux.HandleFunc("GET /oa/meeting/get_info/{id}/", h.detail)
	mux.HandleFunc("POST /oa/meeting/apply/", h.create)
	mux.HandleFunc("POST /oa/meeting/delete/", h.delete)
	mux.HandleFunc("POST /oa/meeting/update_summary/", h.updateSummary)
	mux.HandleFunc("GET /oa/meeting/minutes/", h.minutes)
	mux.HandleFunc("POST /oa/meeting/create-temp/", h.createTemporary)
	mux.HandleFunc("POST /oa/upload/audio/", h.uploadAudio)
	mux.HandleFunc("POST /oa/meeting/save-audio/", h.saveAudio)
	mux.HandleFunc("GET /oa/meeting/audio/{id}/", h.downloadAudio)
	mux.HandleFunc("GET /oa/ai/meeting-summary/{id}/", h.aiSummary)
	mux.HandleFunc("GET /oa/ai/meeting-action-items/{id}/", h.aiActionItems)
	mux.HandleFunc("GET /oa/meeting/rooms/", h.rooms)
	mux.HandleFunc("GET /oa/user/all/", h.users)
}

func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	filter := Filter{Search: strings.TrimSpace(r.URL.Query().Get("keywords")), HostID: strings.TrimSpace(r.URL.Query().Get("host_id"))}
	if filter.Search == "" {
		filter.Search = strings.TrimSpace(r.URL.Query().Get("search"))
	}
	filter.DateFrom, filter.DateTo = dateRange(r.URL.Query().Get("diff_time"))
	items, count, err := h.store.List(r.Context(), userID, filter)
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "会议记录加载失败", "count": 0, "data": []Meeting{}})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, valid := pathID(r)
	if !ok {
		unauthorized(w)
		return
	}
	if !valid {
		output(w, map[string]any{"code": 1, "msg": "会议不存在"})
		return
	}
	item, err := h.store.Detail(r.Context(), userID, id)
	if errors.Is(err, ErrForbidden) {
		output(w, map[string]any{"code": 403, "msg": "无权限查看此会议"})
		return
	}
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "会议不存在"})
		return
	}
	output(w, map[string]any{"code": 0, "data": item})
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	input, message := meetingInput(r)
	if message != "" {
		output(w, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.store.Create(r.Context(), userID, input)
	if errors.Is(err, ErrRoomConflict) {
		output(w, map[string]any{"code": 1, "msg": "会议室该时段已被占用"})
		return
	}
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "会议创建失败"})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "会议预订成功", "data": map[string]any{"id": item.ID, "reservation_id": item.ID}})
}
func (h Handler) createTemporary(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	_ = r.ParseForm()
	meetingDate := time.Now()
	if value := strings.TrimSpace(r.FormValue("meeting_date")); value != "" {
		parsed, err := parseTime(value)
		if err != nil {
			output(w, map[string]any{"code": 1, "msg": "会议时间格式无效"})
			return
		}
		meetingDate = parsed
	}
	title := strings.TrimSpace(r.FormValue("title"))
	if title == "" {
		title = "临时会议记录"
	}
	meeting, err := h.store.CreateTemporary(r.Context(), userID, TemporaryInput{Title: title, MeetingDate: meetingDate})
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "创建临时会议记录失败"})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "临时会议记录创建成功", "data": map[string]any{"meeting_id": meeting.ID}})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	_ = r.ParseForm()
	id, err := strconv.ParseInt(r.FormValue("id"), 10, 64)
	if err != nil || id < 1 || h.store.Delete(r.Context(), userID, id) != nil {
		output(w, map[string]any{"code": 1, "msg": "会议记录不存在或无权限删除"})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "删除成功"})
}
func (h Handler) updateSummary(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	var body struct {
		MeetingID  int64  `json:"meeting_id"`
		Summary    string `json:"summary"`
		Resolution string `json:"resolution"`
	}
	if json.NewDecoder(r.Body).Decode(&body) != nil || body.MeetingID < 1 {
		output(w, map[string]any{"code": 1, "msg": "会议ID不能为空"})
		return
	}
	if err := h.store.UpdateSummary(r.Context(), userID, body.MeetingID, strings.TrimSpace(body.Summary), strings.TrimSpace(body.Resolution)); err != nil {
		output(w, map[string]any{"code": 1, "msg": "无权限编辑此会议纪要"})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "会议纪要更新成功"})
}
func (h Handler) minutes(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	id, err := strconv.ParseInt(r.URL.Query().Get("id"), 10, 64)
	if err != nil || id < 1 {
		output(w, map[string]any{"code": 1, "msg": "会议ID不能为空"})
		return
	}
	item, err := h.store.Detail(r.Context(), userID, id)
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "未找到对应的会议记录"})
		return
	}
	output(w, map[string]any{"code": 0, "data": item})
}
func (h Handler) uploadAudio(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.user(r); !ok {
		unauthorized(w)
		return
	}
	path, err := h.receiveAudio(r, "file", "")
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": audioErrorMessage(err)})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "success", "data": map[string]any{"file_path": path}})
}
func (h Handler) saveAudio(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	if err := r.ParseMultipartForm(maxAudioUploadSize); err != nil {
		output(w, map[string]any{"code": 1, "msg": "上传数据错误"})
		return
	}
	defer removeMultipart(r)
	id, err := strconv.ParseInt(strings.TrimSpace(r.FormValue("meeting_id")), 10, 64)
	if err != nil || id < 1 {
		output(w, map[string]any{"code": 1, "msg": "缺少会议ID"})
		return
	}
	meeting, err := h.store.Detail(r.Context(), userID, id)
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "会议记录不存在或无权访问"})
		return
	}
	path, err := h.receiveParsedAudio(r, "audio_file", "meeting_"+strconv.FormatInt(id, 10)+"_")
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": audioErrorMessage(err)})
		return
	}
	if err := h.store.UpdateAudio(r.Context(), userID, id, path); err != nil {
		_ = os.Remove(filepath.Join(h.uploadRoot, filepath.FromSlash(path)))
		output(w, map[string]any{"code": 1, "msg": "会议录音保存失败"})
		return
	}
	content := strings.TrimSpace(meeting.Content)
	if content == "" {
		content = strings.TrimSpace(meeting.Summary)
	}
	output(w, map[string]any{"code": 0, "msg": "音频保存和会议纪要生成完成", "data": map[string]any{"content": content, "decisions": meeting.Resolution, "action_items": meetingActionItems(meeting), "file_path": path, "meeting_id": id, "summary": content, "scenario": "oa_meeting_audio_minutes", "source_refs": []map[string]any{{"type": "meeting", "id": id}}}})
}
func (h Handler) downloadAudio(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, valid := pathID(r)
	if !ok {
		unauthorized(w)
		return
	}
	if !valid {
		http.NotFound(w, r)
		return
	}
	meeting, err := h.store.Detail(r.Context(), userID, id)
	if err != nil || meeting.AudioFile == "" {
		http.NotFound(w, r)
		return
	}
	path, err := h.safeAudioPath(meeting.AudioFile)
	if err != nil {
		http.NotFound(w, r)
		return
	}
	file, err := os.Open(path)
	if err != nil {
		http.NotFound(w, r)
		return
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil || !info.Mode().IsRegular() {
		http.NotFound(w, r)
		return
	}
	name := filepath.Base(meeting.AudioFile)
	if contentType := mime.TypeByExtension(strings.ToLower(filepath.Ext(name))); contentType != "" {
		w.Header().Set("Content-Type", contentType)
	} else {
		w.Header().Set("Content-Type", "application/octet-stream")
	}
	w.Header().Set("Content-Disposition", mime.FormatMediaType("attachment", map[string]string{"filename": name}))
	http.ServeContent(w, r, name, info.ModTime(), file)
}
func (h Handler) aiSummary(w http.ResponseWriter, r *http.Request) {
	meeting, ok := h.meetingForAI(w, r)
	if !ok {
		return
	}
	content := strings.TrimSpace(meeting.Summary)
	if content == "" {
		content = strings.TrimSpace(meeting.Content)
	}
	output(w, map[string]any{"code": 0, "msg": "会议纪要生成成功", "data": map[string]any{"meeting_id": meeting.ID, "summary": content, "content": content, "resolutions": meeting.Resolution, "scenario": "meeting_summary", "source_refs": []map[string]any{{"type": "meeting", "id": meeting.ID}}}})
}
func (h Handler) aiActionItems(w http.ResponseWriter, r *http.Request) {
	meeting, ok := h.meetingForAI(w, r)
	if !ok {
		return
	}
	output(w, map[string]any{"code": 0, "msg": "任务项提取成功", "data": map[string]any{"meeting_id": meeting.ID, "action_items": meetingActionItems(meeting), "content": meeting.Content, "scenario": "meeting_action_items", "source_refs": []map[string]any{{"type": "meeting", "id": meeting.ID}}}})
}
func (h Handler) meetingForAI(w http.ResponseWriter, r *http.Request) (Meeting, bool) {
	userID, ok := h.user(r)
	id, valid := pathID(r)
	if !ok {
		unauthorized(w)
		return Meeting{}, false
	}
	if !valid {
		output(w, map[string]any{"code": 404, "msg": "会议记录不存在"})
		return Meeting{}, false
	}
	meeting, err := h.store.Detail(r.Context(), userID, id)
	if err != nil {
		output(w, map[string]any{"code": 404, "msg": "会议记录不存在"})
		return Meeting{}, false
	}
	return meeting, true
}
func (h Handler) rooms(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.user(r); !ok {
		unauthorized(w)
		return
	}
	items, err := h.store.Rooms(r.Context())
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "会议室加载失败", "data": []Room{}})
		return
	}
	output(w, map[string]any{"code": 0, "data": items})
}
func (h Handler) users(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.user(r); !ok {
		unauthorized(w)
		return
	}
	items, err := h.store.Users(r.Context())
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "用户加载失败", "data": []User{}})
		return
	}
	output(w, map[string]any{"code": 0, "data": items})
}
func meetingInput(r *http.Request) (Input, string) {
	_ = r.ParseForm()
	start, startErr := parseTime(r.FormValue("meeting_date"))
	end, endErr := parseTime(r.FormValue("end_time"))
	input := Input{Title: strings.TrimSpace(r.FormValue("title")), MeetingType: strings.TrimSpace(r.FormValue("meeting_type")), Content: strings.TrimSpace(r.FormValue("content")), Location: strings.TrimSpace(r.FormValue("location")), MeetingDate: start, EndTime: end}
	input.RoomID, _ = strconv.ParseInt(r.FormValue("room_id"), 10, 64)
	if input.MeetingType == "" {
		input.MeetingType = "regular"
	}
	for _, raw := range strings.Split(r.FormValue("join_uids"), ",") {
		if id, err := strconv.ParseInt(strings.TrimSpace(raw), 10, 64); err == nil && id > 0 {
			input.ParticipantIDs = append(input.ParticipantIDs, id)
		}
	}
	if input.Title == "" || startErr != nil || endErr != nil {
		return Input{}, "请填写所有必填字段"
	}
	if !input.EndTime.After(input.MeetingDate) {
		return Input{}, "会议结束时间必须晚于开始时间"
	}
	return input, ""
}
func parseTime(value string) (time.Time, error) {
	for _, layout := range []string{"2006-01-02 15:04:05", "2006-01-02T15:04:05", "2006-01-02T15:04", time.RFC3339} {
		if parsed, err := time.ParseInLocation(layout, strings.TrimSpace(value), time.Local); err == nil {
			return parsed, nil
		}
	}
	return time.Time{}, errors.New("invalid time")
}
func dateRange(value string) (string, string) {
	parts := strings.Split(value, "~")
	if len(parts) != 2 {
		return "", ""
	}
	return strings.TrimSpace(parts[0]), strings.TrimSpace(parts[1])
}
func pathID(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}
func (h Handler) receiveAudio(r *http.Request, field, prefix string) (string, error) {
	if err := r.ParseMultipartForm(maxAudioUploadSize); err != nil {
		return "", errors.New("invalid upload")
	}
	defer removeMultipart(r)
	return h.receiveParsedAudio(r, field, prefix)
}
func (h Handler) receiveParsedAudio(r *http.Request, field, prefix string) (string, error) {
	file, header, err := r.FormFile(field)
	if err != nil {
		return "", errors.New("missing audio")
	}
	defer file.Close()
	ext := strings.ToLower(filepath.Ext(filepath.Base(strings.TrimSpace(header.Filename))))
	if !audioExtensions[ext] {
		return "", errors.New("unsupported audio")
	}
	if header.Size > maxAudioUploadSize {
		return "", errors.New("audio too large")
	}
	return h.storeAudio(file, prefix, ext)
}
func (h Handler) storeAudio(source io.Reader, prefix, extension string) (string, error) {
	directory, err := h.audioStorageDirectory()
	if err != nil {
		return "", err
	}
	relative := filepath.ToSlash(filepath.Join("meeting_recordings", prefix+audioStorageName(extension)))
	absolute := filepath.Join(directory, filepath.Base(filepath.FromSlash(relative)))
	temporary, err := os.CreateTemp(directory, ".upload-*")
	if err != nil {
		return "", err
	}
	temporaryName := temporary.Name()
	size, copyErr := io.Copy(temporary, io.LimitReader(source, maxAudioUploadSize+1))
	closeErr := temporary.Close()
	if copyErr != nil || closeErr != nil || size > maxAudioUploadSize {
		_ = os.Remove(temporaryName)
		if copyErr != nil {
			return "", copyErr
		}
		if closeErr != nil {
			return "", closeErr
		}
		return "", errors.New("audio too large")
	}
	if err = os.Rename(temporaryName, absolute); err != nil {
		_ = os.Remove(temporaryName)
		return "", err
	}
	return relative, nil
}

func (h Handler) audioStorageDirectory() (string, error) {
	root, err := filepath.Abs(h.uploadRoot)
	if err != nil {
		return "", err
	}
	if err := os.MkdirAll(root, 0755); err != nil {
		return "", err
	}
	resolvedRoot, err := filepath.EvalSymlinks(root)
	if err != nil {
		return "", err
	}
	directory := filepath.Join(root, "meeting_recordings")
	if info, err := os.Lstat(directory); err == nil && info.Mode()&os.ModeSymlink != 0 {
		return "", errors.New("audio storage symlink is not allowed")
	} else if err != nil && !os.IsNotExist(err) {
		return "", err
	}
	if err := os.MkdirAll(directory, 0755); err != nil {
		return "", err
	}
	resolvedDirectory, err := filepath.EvalSymlinks(directory)
	if err != nil || !withinRoot(resolvedRoot, resolvedDirectory) {
		return "", errors.New("audio path outside root")
	}
	return resolvedDirectory, nil
}
func audioStorageName(extension string) string {
	bytes := make([]byte, 16)
	if _, err := rand.Read(bytes); err != nil {
		return strconv.FormatInt(time.Now().UnixNano(), 10) + extension
	}
	return fmt.Sprintf("%x%s", bytes, extension)
}
func (h Handler) safeAudioPath(relativePath string) (string, error) {
	root, err := filepath.Abs(h.uploadRoot)
	if err != nil {
		return "", err
	}
	value := filepath.Clean(filepath.FromSlash(strings.TrimSpace(relativePath)))
	if value == "." || filepath.IsAbs(value) || filepath.VolumeName(value) != "" {
		return "", errors.New("invalid audio path")
	}
	path := filepath.Join(root, value)
	if !withinRoot(root, path) {
		return "", errors.New("audio path outside root")
	}
	resolvedRoot, err := filepath.EvalSymlinks(root)
	if err != nil {
		return "", err
	}
	resolvedPath, err := filepath.EvalSymlinks(path)
	if err != nil || !withinRoot(resolvedRoot, resolvedPath) {
		return "", errors.New("audio path outside root")
	}
	return resolvedPath, nil
}
func withinRoot(root, path string) bool {
	relative, err := filepath.Rel(root, path)
	return err == nil && relative != ".." && !strings.HasPrefix(relative, ".."+string(filepath.Separator)) && !filepath.IsAbs(relative)
}
func removeMultipart(r *http.Request) {
	if r.MultipartForm != nil {
		_ = r.MultipartForm.RemoveAll()
	}
}
func audioErrorMessage(err error) string {
	switch err.Error() {
	case "missing audio":
		return "请选择要上传的文件"
	case "unsupported audio":
		return "不支持的音频格式，请上传.mp3、.wav、.flac、.ogg、.aac、.wma格式"
	case "audio too large":
		return "音频文件过大，请上传小于100MB的文件"
	default:
		return "音频文件保存失败"
	}
}
func meetingActionItems(meeting Meeting) []string {
	if len(meeting.ActionItems) > 0 {
		return meeting.ActionItems
	}
	items := []string{}
	for _, line := range strings.Split(meeting.Content, "\n") {
		line = strings.TrimSpace(line)
		for _, prefix := range []string{"- [ ]", "TODO:", "todo:", "行动项：", "行动项:"} {
			if strings.HasPrefix(line, prefix) {
				if item := strings.TrimSpace(strings.TrimPrefix(line, prefix)); item != "" {
					items = append(items, item)
				}
				break
			}
		}
	}
	return items
}
func unauthorized(w http.ResponseWriter) {
	output(w, map[string]any{"code": 401, "msg": "登录已过期"})
}
func output(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
