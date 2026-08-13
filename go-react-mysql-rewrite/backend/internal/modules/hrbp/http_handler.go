package hrbp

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

const (
	maxResumeUploadSize  = 20 << 20
	maxResumeUploadFiles = 20
)

type Handler struct {
	store       Store
	notifier    Notifier
	aiService   AIService
	currentUser func(*http.Request) (int64, bool)
	uploadRoot  string
}
type Option func(*Handler)

func WithNotifier(notifier Notifier) Option  { return func(h *Handler) { h.notifier = notifier } }
func WithAIService(service AIService) Option { return func(h *Handler) { h.aiService = service } }
func WithUploadRoot(root string) Option      { return func(h *Handler) { h.uploadRoot = root } }
func WithCurrentUser(fn func(*http.Request) (int64, bool)) Option {
	return func(h *Handler) { h.currentUser = fn }
}
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store, uploadRoot: "uploads/hrbp"}
	for _, option := range options {
		option(&h)
	}
	return h
}

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("/hrbp/", h.legacyRouter)
	api := h.requireUser
	mux.HandleFunc("GET /hrbp/api/dashboard/", api(h.dashboard))
	mux.HandleFunc("GET /hrbp/api/positions/", api(h.positions))
	mux.HandleFunc("POST /hrbp/api/positions/", api(h.createPosition))
	mux.HandleFunc("GET /hrbp/api/positions/{id}/", api(h.position))
	mux.HandleFunc("POST /hrbp/api/positions/{id}/", api(h.updatePosition))
	mux.HandleFunc("GET /hrbp/api/pipelines/", api(h.pipelines))
	mux.HandleFunc("POST /hrbp/api/candidates/", api(h.createCandidate))
	mux.HandleFunc("POST /hrbp/api/positions/{id}/resumes/upload/", api(h.uploadResumes))
	mux.HandleFunc("POST /hrbp/position/{id}/upload/", api(h.uploadResumes))
	mux.HandleFunc("POST /hrbp/api/pipelines/{id}/review/", api(h.review))
	mux.HandleFunc("POST /hrbp/api/pipelines/{id}/advance/", api(h.advance))
	mux.HandleFunc("GET /hrbp/api/interviews/", api(h.interviews))
	mux.HandleFunc("POST /hrbp/api/interviews/", api(h.createInterview))
	mux.HandleFunc("POST /hrbp/api/interviews/{id}/notify/", api(h.notifyInterview))
	mux.HandleFunc("POST /hrbp/api/resumes/{id}/analyze/", api(h.analyzeResume))
	mux.HandleFunc("GET /hrbp/api/positions/{id}/resumes/", api(h.resumes))
	mux.HandleFunc("GET /hrbp/api/resumes/{id}/report/", api(h.resumeReport))
	mux.HandleFunc("GET /hrbp/api/resumes/{id}/download/", api(h.downloadResume))
	mux.HandleFunc("GET /hrbp/resume/{id}/download/", api(h.downloadResume))
	mux.HandleFunc("GET /hrbp/api/exams/", api(h.exams))
	mux.HandleFunc("POST /hrbp/api/exams/", api(h.createExam))
	mux.HandleFunc("GET /hrbp/api/exams/{id}/", api(h.exam))
	mux.HandleFunc("POST /hrbp/api/exams/{id}/", api(h.updateExam))
	mux.HandleFunc("POST /hrbp/api/exams/{id}/assign/", api(h.assignExam))
	mux.HandleFunc("GET /hrbp/api/exams/{id}/results/", api(h.examResults))
	mux.HandleFunc("POST /hrbp/api/candidate-exams/{id}/review/", api(h.reviewExam))
	mux.HandleFunc("POST /hrbp/api/candidate-exams/{id}/ai-grade/", api(h.gradeExam))
	mux.HandleFunc("POST /hrbp/api/questions/", api(h.createQuestion))
	mux.HandleFunc("POST /hrbp/api/questions/{id}/", api(h.updateQuestion))
	mux.HandleFunc("POST /hrbp/api/questions/{id}/delete/", api(h.deleteQuestion))
	mux.HandleFunc("GET /hrbp/api/config/", api(h.pipelineConfigs))
	mux.HandleFunc("POST /hrbp/api/config/", api(h.updatePipelineConfig))
	mux.HandleFunc("GET /hrbp/api/question-banks/", api(h.questionBanks))
	mux.HandleFunc("POST /hrbp/api/question-banks/", api(h.createQuestionBank))
	mux.HandleFunc("POST /hrbp/api/question-banks/{id}/", api(h.updateQuestionBank))
	mux.HandleFunc("POST /hrbp/api/question-banks/{id}/delete/", api(h.deleteQuestionBank))
	mux.HandleFunc("GET /hrbp/api/auto-rules/", api(h.autoRules))
	mux.HandleFunc("POST /hrbp/api/auto-rules/", api(h.createAutoRule))
	mux.HandleFunc("POST /hrbp/api/auto-rules/{id}/", api(h.updateAutoRule))
	mux.HandleFunc("GET /hrbp/api/auto-rules/{id}/preview/", api(h.previewAutoRule))
	mux.HandleFunc("POST /hrbp/api/auto-rules/{id}/execute/", api(h.executeAutoRule))
	mux.HandleFunc("GET /hrbp/api/onboarding/", api(h.onboarding))
	mux.HandleFunc("POST /hrbp/api/onboarding/", api(h.saveOnboarding))
}

// legacyRouter keeps source Django URLs usable while all interactive screens live
// in the React console. Actions are delegated to the same authenticated handlers.
func (h Handler) legacyRouter(w http.ResponseWriter, r *http.Request) {
	path := strings.TrimPrefix(r.URL.Path, "/hrbp/")
	if !strings.HasPrefix(path, "api/") {
		api := h.requireUser
		switch {
		case r.Method == http.MethodPost && path == "position/create/":
			api(h.createPosition)(w, r)
			return
		case r.Method == http.MethodPost && strings.HasPrefix(path, "position/") && strings.HasSuffix(path, "/update/"):
			if setLegacyID(r, path, "position", "/update/") {
				api(h.updatePosition)(w, r)
			} else {
				fail(w, "岗位参数无效")
			}
			return
		case r.Method == http.MethodPost && path == "screening/batch-approve/":
			api(h.review)(w, r)
			return
		case r.Method == http.MethodPost && strings.HasPrefix(path, "screening/") && strings.HasSuffix(path, "/approve/"):
			api(h.legacyReview("approve"))(w, r)
			return
		case r.Method == http.MethodPost && strings.HasPrefix(path, "screening/") && strings.HasSuffix(path, "/reject/"):
			api(h.legacyReview("reject"))(w, r)
			return
		case r.Method == http.MethodPost && strings.HasPrefix(path, "pipeline/") && strings.HasSuffix(path, "/advance/"):
			api(h.legacyAdvance)(w, r)
			return
		case r.Method == http.MethodPost && path == "exam/create/", r.Method == http.MethodPost && path == "exam/create-drawer/":
			api(h.createExam)(w, r)
			return
		case r.Method == http.MethodPost && strings.HasPrefix(path, "exam/") && strings.HasSuffix(path, "/edit/"):
			if setLegacyID(r, path, "exam", "/edit/") {
				api(h.updateExam)(w, r)
			} else {
				fail(w, "考核参数无效")
			}
			return
		case r.Method == http.MethodPost && strings.HasPrefix(path, "exam-result/") && strings.HasSuffix(path, "/review/"):
			if setLegacyID(r, path, "exam-result", "/review/") {
				api(h.reviewExam)(w, r)
			} else {
				fail(w, "考核审批参数无效")
			}
			return
		case r.Method == http.MethodPost && strings.HasPrefix(path, "onboarding/") && strings.HasSuffix(path, "/manage/"):
			if setLegacyID(r, path, "onboarding", "/manage/") {
				api(h.saveOnboarding)(w, r)
			} else {
				fail(w, "入职参数无效")
			}
			return
		case r.Method == http.MethodPost && path == "config/update/":
			api(h.updatePipelineConfig)(w, r)
			return
		case r.Method == http.MethodPost && strings.HasPrefix(path, "exam/question/") && strings.HasSuffix(path, "/update/"):
			if setLegacyID(r, path, "exam/question", "/update/") {
				api(h.updateQuestion)(w, r)
			} else {
				fail(w, "题目参数无效")
			}
			return
		case r.Method == http.MethodPost && strings.HasPrefix(path, "exam/question/") && strings.HasSuffix(path, "/delete/"):
			if setLegacyID(r, path, "exam/question", "/delete/") {
				api(h.deleteQuestion)(w, r)
			} else {
				fail(w, "题目参数无效")
			}
			return
		case r.Method == http.MethodPost && strings.HasPrefix(path, "question-bank/") && strings.HasSuffix(path, "/edit/"):
			if setLegacyID(r, path, "question-bank", "/edit/") {
				api(h.updateQuestionBank)(w, r)
			} else {
				fail(w, "题库参数无效")
			}
			return
		case r.Method == http.MethodPost && strings.HasPrefix(path, "question-bank/") && strings.HasSuffix(path, "/delete/"):
			if setLegacyID(r, path, "question-bank", "/delete/") {
				api(h.deleteQuestionBank)(w, r)
			} else {
				fail(w, "题库参数无效")
			}
			return
		case r.Method == http.MethodPost && path == "question-bank/create/":
			api(h.createQuestionBank)(w, r)
			return
		case r.Method == http.MethodPost && path == "auto-rule/create/":
			api(h.createAutoRule)(w, r)
			return
		case r.Method == http.MethodPost && strings.HasPrefix(path, "auto-rule/") && strings.HasSuffix(path, "/edit/"):
			if setLegacyID(r, path, "auto-rule", "/edit/") {
				api(h.updateAutoRule)(w, r)
			} else {
				fail(w, "自动组卷规则参数无效")
			}
			return
		case r.Method == http.MethodPost && strings.HasPrefix(path, "auto-generate/") && strings.HasSuffix(path, "/execute/"):
			if setLegacyID(r, path, "auto-generate", "/execute/") {
				api(h.executeAutoRule)(w, r)
			} else {
				fail(w, "组卷参数无效")
			}
			return
		case r.Method == http.MethodGet:
			http.Redirect(w, r, "/#hrbp", http.StatusTemporaryRedirect)
			return
		}
	}
	http.NotFound(w, r)
}

func setLegacyID(r *http.Request, path, prefix, suffix string) bool {
	value := strings.TrimPrefix(strings.TrimSuffix(path, suffix), prefix+"/")
	id, err := strconv.ParseInt(value, 10, 64)
	if err != nil || id < 1 {
		return false
	}
	r.SetPathValue("id", strconv.FormatInt(id, 10))
	return true
}

func (h Handler) legacyReview(action string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		parts := strings.Split(strings.TrimSuffix(strings.TrimPrefix(r.URL.Path, "/hrbp/screening/"), "/"), "/")
		if len(parts) != 2 {
			fail(w, "审批参数无效")
			return
		}
		pipelineID, err := strconv.ParseInt(parts[0], 10, 64)
		if err != nil || pipelineID < 1 {
			fail(w, "审批参数无效")
			return
		}
		var body struct {
			Comment string `json:"comment"`
		}
		if decode(r, &body) != nil {
			fail(w, "审批参数无效")
			return
		}
		value, err := h.store.ReviewPipeline(r.Context(), pipelineID, action, body.Comment, h.actor(r))
		reply(w, value, err)
	}
}

func (h Handler) legacyAdvance(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.TrimSuffix(strings.TrimPrefix(r.URL.Path, "/hrbp/pipeline/"), "/"), "/")
	if len(parts) != 2 {
		fail(w, "推进阶段无效")
		return
	}
	pipelineID, err := strconv.ParseInt(parts[0], 10, 64)
	if err != nil || pipelineID < 1 {
		fail(w, "推进阶段无效")
		return
	}
	var body struct {
		TargetStage string `json:"target_stage"`
	}
	if decode(r, &body) != nil || strings.TrimSpace(body.TargetStage) == "" {
		fail(w, "推进阶段无效")
		return
	}
	value, err := h.store.AdvancePipeline(r.Context(), pipelineID, strings.TrimSpace(body.TargetStage), h.actor(r))
	reply(w, value, err)
}

func (h Handler) requireUser(next http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if _, ok := h.user(r); !ok {
			w.WriteHeader(http.StatusUnauthorized)
			output(w, map[string]any{"code": 401, "msg": "登录已过期"})
			return
		}
		next(w, r)
	}
}

func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	userID, ok := h.currentUser(r)
	return userID, ok && userID > 0
}
func (h Handler) dashboard(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.Dashboard(r.Context())
	reply(w, value, err)
}
func (h Handler) positions(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.ListPositions(r.Context())
	reply(w, value, err)
}
func (h Handler) position(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.GetPosition(r.Context(), id(r))
	reply(w, value, err)
}
func (h Handler) updatePosition(w http.ResponseWriter, r *http.Request) {
	var input PositionInput
	if decode(r, &input) != nil || !ValidPositionInput(input) {
		fail(w, "岗位信息无效")
		return
	}
	value, err := h.store.UpdatePosition(r.Context(), id(r), input)
	reply(w, value, err)
}
func (h Handler) createPosition(w http.ResponseWriter, r *http.Request) {
	var input PositionInput
	if decode(r, &input) != nil || !ValidPositionInput(input) {
		fail(w, "岗位信息无效")
		return
	}
	value, err := h.store.CreatePosition(r.Context(), input, h.actor(r))
	reply(w, value, err)
}
func (h Handler) pipelines(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.ListPipelines(r.Context(), strings.TrimSpace(r.URL.Query().Get("stage")))
	reply(w, value, err)
}
func (h Handler) createCandidate(w http.ResponseWriter, r *http.Request) {
	var input CandidateInput
	if decode(r, &input) != nil || !ValidCandidateInput(input) {
		fail(w, "候选人简历信息无效")
		return
	}
	value, err := h.store.CreateCandidate(r.Context(), input, h.actor(r))
	reply(w, value, err)
}
func (h Handler) uploadResumes(w http.ResponseWriter, r *http.Request) {
	positionID := id(r)
	if positionID < 1 {
		fail(w, "岗位不存在")
		return
	}
	if err := r.ParseMultipartForm(maxResumeUploadSize); err != nil {
		fail(w, "上传数据错误")
		return
	}
	defer func() {
		if r.MultipartForm != nil {
			_ = r.MultipartForm.RemoveAll()
		}
	}()
	files := r.MultipartForm.File["resume_files"]
	if len(files) == 0 {
		files = r.MultipartForm.File["file"]
	}
	if len(files) == 0 || len(files) > maxResumeUploadFiles {
		fail(w, "请选择有效的简历文件")
		return
	}
	for _, header := range files {
		if _, ok := resumeFileType(header.Filename); !ok || header.Size > maxResumeUploadSize {
			fail(w, "仅支持PDF、Word或图片简历，且单个文件不得超过20MB")
			return
		}
	}
	actor := h.actor(r)
	candidates := make([]Pipeline, 0, len(files))
	for _, header := range files {
		file, err := header.Open()
		if err != nil {
			fail(w, "读取简历文件失败")
			return
		}
		path, size, err := h.storeResumeFile(file, header.Filename, positionID)
		_ = file.Close()
		if err != nil {
			fail(w, "保存简历文件失败")
			return
		}
		candidateName := strings.TrimSpace(r.FormValue("candidate_name"))
		if candidateName == "" {
			candidateName = strings.TrimSuffix(filepath.Base(header.Filename), filepath.Ext(header.Filename))
		}
		fileType, _ := resumeFileType(header.Filename)
		candidate, err := h.store.CreateCandidate(r.Context(), CandidateInput{
			PositionID: positionID, CandidateName: candidateName, Phone: strings.TrimSpace(r.FormValue("candidate_phone")), Email: strings.TrimSpace(r.FormValue("candidate_email")),
			FileName: filepath.Base(header.Filename), FilePath: path, FileType: fileType, FileSize: size,
		}, actor)
		if err != nil {
			_ = os.Remove(filepath.Join(h.uploadRoot, filepath.FromSlash(path)))
			reply(w, nil, err)
			return
		}
		candidates = append(candidates, candidate)
	}
	output(w, map[string]any{"code": 0, "msg": "简历上传成功，正在分析中...", "data": candidates})
}
func resumeFileType(name string) (string, bool) {
	switch strings.ToLower(filepath.Ext(filepath.Base(name))) {
	case ".pdf":
		return "pdf", true
	case ".doc", ".docx":
		return "word", true
	case ".jpg", ".jpeg", ".png":
		return "image", true
	default:
		return "", false
	}
}
func (h Handler) storeResumeFile(source io.Reader, originalName string, positionID int64) (string, int64, error) {
	_, allowed := resumeFileType(originalName)
	if !allowed {
		return "", 0, errors.New("unsupported resume file type")
	}
	root, err := filepath.Abs(h.uploadRoot)
	if err != nil {
		return "", 0, err
	}
	relative := filepath.ToSlash(filepath.Join("resumes", strconv.FormatInt(positionID, 10), time.Now().Format("20060102"), resumeStorageName(filepath.Ext(originalName))))
	absolute := filepath.Join(root, filepath.FromSlash(relative))
	if err = os.MkdirAll(filepath.Dir(absolute), 0755); err != nil {
		return "", 0, err
	}
	tmp, err := os.CreateTemp(filepath.Dir(absolute), ".upload-*")
	if err != nil {
		return "", 0, err
	}
	tmpName := tmp.Name()
	size, copyErr := io.Copy(tmp, io.LimitReader(source, maxResumeUploadSize+1))
	closeErr := tmp.Close()
	if copyErr != nil || closeErr != nil || size > maxResumeUploadSize {
		_ = os.Remove(tmpName)
		if copyErr != nil {
			return "", 0, copyErr
		}
		if closeErr != nil {
			return "", 0, closeErr
		}
		return "", 0, errors.New("resume file exceeds size limit")
	}
	if err = os.Rename(tmpName, absolute); err != nil {
		_ = os.Remove(tmpName)
		return "", 0, err
	}
	return relative, size, nil
}
func resumeStorageName(extension string) string {
	bytes := make([]byte, 16)
	if _, err := rand.Read(bytes); err != nil {
		return strconv.FormatInt(time.Now().UnixNano(), 10) + strings.ToLower(extension)
	}
	return fmt.Sprintf("%x%s", bytes, strings.ToLower(extension))
}
func (h Handler) resumes(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.ListResumes(r.Context(), id(r), strings.TrimSpace(r.URL.Query().Get("status")))
	reply(w, value, err)
}
func (h Handler) resumeReport(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.GetResumeReport(r.Context(), id(r))
	reply(w, value, err)
}
func (h Handler) downloadResume(w http.ResponseWriter, r *http.Request) {
	resume, err := h.store.GetResumeReport(r.Context(), id(r))
	if err != nil {
		reply(w, nil, err)
		return
	}
	path, err := h.safeResumePath(resume.FilePath)
	if err != nil {
		fail(w, "简历附件不存在")
		return
	}
	file, err := os.Open(path)
	if err != nil {
		fail(w, "简历附件不存在")
		return
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil || !info.Mode().IsRegular() {
		fail(w, "简历附件不存在")
		return
	}
	name := filepath.Base(resume.FileName)
	if name == "." || name == "" {
		name = "resume" + filepath.Ext(resume.FilePath)
	}
	if contentType := mime.TypeByExtension(strings.ToLower(filepath.Ext(name))); contentType != "" {
		w.Header().Set("Content-Type", contentType)
	} else {
		w.Header().Set("Content-Type", "application/octet-stream")
	}
	w.Header().Set("Content-Disposition", mime.FormatMediaType("attachment", map[string]string{"filename": name}))
	http.ServeContent(w, r, name, info.ModTime(), file)
}
func (h Handler) safeResumePath(relativePath string) (string, error) {
	root, err := filepath.Abs(h.uploadRoot)
	if err != nil {
		return "", err
	}
	value := filepath.Clean(filepath.FromSlash(strings.TrimSpace(relativePath)))
	if value == "." || filepath.IsAbs(value) || filepath.VolumeName(value) != "" {
		return "", errors.New("invalid resume path")
	}
	path := filepath.Join(root, value)
	if !pathWithinRoot(root, path) {
		return "", errors.New("resume path outside root")
	}
	root, err = filepath.EvalSymlinks(root)
	if err != nil {
		return "", err
	}
	path, err = filepath.EvalSymlinks(path)
	if err != nil || !pathWithinRoot(root, path) {
		return "", errors.New("resume path outside root")
	}
	return path, nil
}
func pathWithinRoot(root, path string) bool {
	relative, err := filepath.Rel(root, path)
	return err == nil && relative != ".." && !strings.HasPrefix(relative, ".."+string(filepath.Separator)) && !filepath.IsAbs(relative)
}
func (h Handler) review(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Action  string `json:"action"`
		Comment string `json:"comment"`
	}
	if decode(r, &body) != nil {
		fail(w, "审批参数无效")
		return
	}
	value, err := h.store.ReviewPipeline(r.Context(), id(r), strings.TrimSpace(body.Action), body.Comment, h.actor(r))
	reply(w, value, err)
}
func (h Handler) advance(w http.ResponseWriter, r *http.Request) {
	var body struct {
		TargetStage string `json:"target_stage"`
	}
	if decode(r, &body) != nil || body.TargetStage == "" {
		fail(w, "推进阶段无效")
		return
	}
	value, err := h.store.AdvancePipeline(r.Context(), id(r), body.TargetStage, h.actor(r))
	reply(w, value, err)
}
func (h Handler) interviews(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.ListInterviews(r.Context())
	reply(w, value, err)
}
func (h Handler) createInterview(w http.ResponseWriter, r *http.Request) {
	var input InterviewInput
	if decode(r, &input) != nil || !ValidInterviewInput(input) {
		fail(w, "面试通知信息无效")
		return
	}
	value, err := h.store.CreateInterview(r.Context(), input, h.actor(r))
	reply(w, value, err)
}
func (h Handler) notifyInterview(w http.ResponseWriter, r *http.Request) {
	if h.notifier == nil {
		fail(w, "通知发送服务未配置，未发送任何消息")
		return
	}
	interview, err := h.store.MarkInterviewSent(r.Context(), id(r), "")
	if err != nil {
		reply(w, nil, err)
		return
	}
	externalID, err := h.notifier.Send(r.Context(), Notification{InterviewID: interview.ID, PipelineID: interview.PipelineID, Recipient: interview.ContactInfo, Channel: interview.NotificationType, Subject: "面试邀请", Body: interview.Message})
	if err != nil {
		fail(w, err.Error())
		return
	}
	value, err := h.store.MarkInterviewSent(r.Context(), interview.ID, externalID)
	reply(w, value, err)
}
func (h Handler) analyzeResume(w http.ResponseWriter, r *http.Request) {
	if h.aiService == nil {
		fail(w, "AI服务未配置，未生成简历分析结果")
		return
	}
	value, err := h.aiService.AnalyzeResume(r.Context(), id(r))
	reply(w, value, err)
}
func (h Handler) exams(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.ListExams(r.Context())
	reply(w, value, err)
}
func (h Handler) exam(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.GetExamDetail(r.Context(), id(r))
	reply(w, value, err)
}
func (h Handler) updateExam(w http.ResponseWriter, r *http.Request) {
	var input ExamInput
	if decode(r, &input) != nil || !ValidExamInput(input) {
		fail(w, "在线考核信息无效")
		return
	}
	value, err := h.store.UpdateExam(r.Context(), id(r), input)
	reply(w, value, err)
}
func (h Handler) createExam(w http.ResponseWriter, r *http.Request) {
	var input ExamInput
	if decode(r, &input) != nil || !ValidExamInput(input) {
		fail(w, "在线考核信息无效")
		return
	}
	value, err := h.store.CreateExam(r.Context(), input, h.actor(r))
	reply(w, value, err)
}
func (h Handler) assignExam(w http.ResponseWriter, r *http.Request) {
	var body struct {
		PipelineID int64 `json:"pipeline_id"`
	}
	if decode(r, &body) != nil || body.PipelineID < 1 {
		fail(w, "候选人流程无效")
		return
	}
	value, err := h.store.AssignExam(r.Context(), id(r), body.PipelineID, h.actor(r))
	reply(w, value, err)
}
func (h Handler) examResults(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.ListCandidateExams(r.Context(), id(r), strings.TrimSpace(r.URL.Query().Get("status")))
	reply(w, value, err)
}
func (h Handler) reviewExam(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Action     string `json:"action"`
		HRScore    string `json:"hr_score"`
		HRFeedback string `json:"hr_feedback"`
	}
	if decode(r, &body) != nil || (body.Action != "pass" && body.Action != "fail" && body.Action != "adjust") {
		fail(w, "考核审批参数无效")
		return
	}
	value, err := h.store.ReviewCandidateExam(r.Context(), id(r), body.Action, body.HRScore, body.HRFeedback, h.actor(r))
	reply(w, value, err)
}
func (h Handler) gradeExam(w http.ResponseWriter, r *http.Request) {
	if h.aiService == nil {
		fail(w, "AI服务未配置，未生成考核评分")
		return
	}
	value, err := h.aiService.GradeCandidateExam(r.Context(), id(r))
	reply(w, value, err)
}
func (h Handler) createQuestion(w http.ResponseWriter, r *http.Request) {
	var input ExamQuestionInput
	if decode(r, &input) != nil || !validQuestion(input) {
		fail(w, "题目信息无效")
		return
	}
	value, err := h.store.CreateQuestion(r.Context(), input)
	reply(w, value, err)
}
func (h Handler) updateQuestion(w http.ResponseWriter, r *http.Request) {
	var input ExamQuestionInput
	if decode(r, &input) != nil || !validQuestion(input) {
		fail(w, "题目信息无效")
		return
	}
	value, err := h.store.UpdateQuestion(r.Context(), id(r), input)
	reply(w, value, err)
}
func (h Handler) deleteQuestion(w http.ResponseWriter, r *http.Request) {
	if err := h.store.DeleteQuestion(r.Context(), id(r)); err != nil {
		reply(w, nil, err)
		return
	}
	reply(w, map[string]bool{"deleted": true}, nil)
}
func (h Handler) pipelineConfigs(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.ListPipelineConfigs(r.Context())
	reply(w, value, err)
}
func (h Handler) updatePipelineConfig(w http.ResponseWriter, r *http.Request) {
	var input struct {
		Stage    string `json:"stage"`
		ExecMode string `json:"exec_mode"`
		Enabled  bool   `json:"is_enabled"`
	}
	if decode(r, &input) != nil || strings.TrimSpace(input.Stage) == "" || !validExecMode(input.ExecMode) {
		fail(w, "流程配置无效")
		return
	}
	value, err := h.store.UpdatePipelineConfig(r.Context(), input.Stage, input.ExecMode, input.Enabled)
	reply(w, value, err)
}
func validExecMode(value string) bool { return value == "ai" || value == "auto" || value == "manual" }
func validQuestion(input ExamQuestionInput) bool {
	return input.ExamID > 0 && strings.TrimSpace(input.QuestionType) != "" && strings.TrimSpace(input.Content) != ""
}
func (h Handler) questionBanks(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.ListQuestionBanks(r.Context())
	reply(w, value, err)
}
func (h Handler) createQuestionBank(w http.ResponseWriter, r *http.Request) {
	var input QuestionBankInput
	if decode(r, &input) != nil || strings.TrimSpace(input.Name) == "" {
		fail(w, "题库分组信息无效")
		return
	}
	value, err := h.store.CreateQuestionBank(r.Context(), input, h.actor(r))
	reply(w, value, err)
}
func (h Handler) updateQuestionBank(w http.ResponseWriter, r *http.Request) {
	var input QuestionBankInput
	if decode(r, &input) != nil || strings.TrimSpace(input.Name) == "" {
		fail(w, "题库分组信息无效")
		return
	}
	value, err := h.store.UpdateQuestionBank(r.Context(), id(r), input)
	reply(w, value, err)
}
func (h Handler) deleteQuestionBank(w http.ResponseWriter, r *http.Request) {
	if err := h.store.DeleteQuestionBank(r.Context(), id(r)); err != nil {
		reply(w, nil, err)
		return
	}
	reply(w, map[string]bool{"deleted": true}, nil)
}
func (h Handler) autoRules(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.ListAutoGenerationRules(r.Context())
	reply(w, value, err)
}
func (h Handler) createAutoRule(w http.ResponseWriter, r *http.Request) {
	var input AutoGenerationRuleInput
	if decode(r, &input) != nil || !validAutoRule(input) {
		fail(w, "自动组卷规则信息无效")
		return
	}
	value, err := h.store.CreateAutoGenerationRule(r.Context(), input, h.actor(r))
	reply(w, value, err)
}
func (h Handler) updateAutoRule(w http.ResponseWriter, r *http.Request) {
	var input AutoGenerationRuleInput
	if decode(r, &input) != nil || !validAutoRule(input) {
		fail(w, "自动组卷规则信息无效")
		return
	}
	value, err := h.store.UpdateAutoGenerationRule(r.Context(), id(r), input)
	reply(w, value, err)
}
func (h Handler) previewAutoRule(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.PreviewAutoGeneration(r.Context(), id(r))
	reply(w, value, err)
}
func (h Handler) executeAutoRule(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Title string `json:"title"`
	}
	if decode(r, &body) != nil {
		fail(w, "组卷参数无效")
		return
	}
	value, err := h.store.ExecuteAutoGeneration(r.Context(), id(r), body.Title, h.actor(r))
	reply(w, value, err)
}
func validAutoRule(input AutoGenerationRuleInput) bool {
	return strings.TrimSpace(input.Name) != "" && input.TotalQuestions > 0 && len(input.BankGroupIDs) > 0
}
func (h Handler) onboarding(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.ListOnboarding(r.Context())
	reply(w, value, err)
}
func (h Handler) saveOnboarding(w http.ResponseWriter, r *http.Request) {
	var input OnboardingInput
	if decode(r, &input) != nil || input.PipelineID < 1 {
		fail(w, "入职信息无效")
		return
	}
	value, err := h.store.SaveOnboarding(r.Context(), input, h.actor(r))
	reply(w, value, err)
}
func (h Handler) actor(r *http.Request) int64 {
	id, ok := h.user(r)
	if !ok {
		return 0
	}
	return id
}
func decode(r *http.Request, v any) error { return json.NewDecoder(r.Body).Decode(v) }
func id(r *http.Request) int64 {
	value, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if err != nil || value < 1 {
		return 0
	}
	return value
}
func reply(w http.ResponseWriter, value any, err error) {
	if err != nil {
		fail(w, err.Error())
		return
	}
	output(w, map[string]any{"code": 0, "data": value})
}
func fail(w http.ResponseWriter, message string) {
	if message == "" {
		message = errors.New("操作失败").Error()
	}
	output(w, map[string]any{"code": 1, "msg": message})
}
func output(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
