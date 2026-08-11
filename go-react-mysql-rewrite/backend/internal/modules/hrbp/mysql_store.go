package hrbp

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"strings"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) Dashboard(ctx context.Context) (Dashboard, error) {
	var d Dashboard
	err := s.db.QueryRowContext(ctx, `SELECT (SELECT COUNT(*) FROM hrbp_job_position WHERE status='published'),(SELECT COUNT(*) FROM hrbp_candidate_pipeline),(SELECT COUNT(*) FROM hrbp_candidate_pipeline WHERE current_stage='hr_review' AND is_active=1),(SELECT COUNT(*) FROM hrbp_candidate_pipeline WHERE current_stage IN ('contact_interview','interview','interview_result') AND is_active=1),(SELECT COUNT(*) FROM hrbp_candidate_pipeline WHERE current_stage='exam_review' AND is_active=1),(SELECT COUNT(*) FROM hrbp_onboarding_record WHERE status<>'completed')`).Scan(&d.OpenPositions, &d.TotalCandidates, &d.PendingReviews, &d.Interviews, &d.PendingExamReviews, &d.OnboardingCount)
	return d, err
}
func (s MySQLStore) ListPositions(ctx context.Context) ([]Position, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT p.id,p.title,p.department_id,COALESCE(d.name,''),p.work_type,p.location,p.headcount,p.description,p.requirements,p.status FROM hrbp_job_position p LEFT JOIN department_department d ON d.id=p.department_id ORDER BY p.created_at DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Position{}
	for rows.Next() {
		var x Position
		if err = rows.Scan(&x.ID, &x.Title, &x.DepartmentID, &x.DepartmentName, &x.WorkType, &x.Location, &x.Headcount, &x.Description, &x.Requirements, &x.Status); err != nil {
			return nil, err
		}
		items = append(items, x)
	}
	return items, rows.Err()
}
func (s MySQLStore) GetPosition(ctx context.Context, id int64) (PositionDetail, error) {
	var x PositionDetail
	err := s.db.QueryRowContext(ctx, `SELECT p.id,p.title,p.department_id,COALESCE(d.name,''),p.work_type,p.location,p.headcount,p.description,p.requirements,p.status,
		(SELECT COUNT(*) FROM hrbp_resume_submission r WHERE r.position_id=p.id),
		(SELECT COUNT(*) FROM hrbp_resume_submission r WHERE r.position_id=p.id AND r.status='pending'),
		(SELECT COUNT(*) FROM hrbp_resume_submission r WHERE r.position_id=p.id AND r.status='completed')
		FROM hrbp_job_position p LEFT JOIN department_department d ON d.id=p.department_id WHERE p.id=?`, id).Scan(
		&x.ID, &x.Title, &x.DepartmentID, &x.DepartmentName, &x.WorkType, &x.Location, &x.Headcount, &x.Description, &x.Requirements, &x.Status,
		&x.ResumeCount, &x.PendingCount, &x.CompletedCount,
	)
	if errors.Is(err, sql.ErrNoRows) {
		return PositionDetail{}, errors.New("岗位不存在")
	}
	return x, err
}
func (s MySQLStore) CreatePosition(ctx context.Context, in PositionInput, actor int64) (Position, error) {
	if in.WorkType == "" {
		in.WorkType = "full_time"
	}
	if in.Headcount < 1 {
		in.Headcount = 1
	}
	r, err := s.db.ExecContext(ctx, `INSERT INTO hrbp_job_position(title,department_id,work_type,location,headcount,description,requirements,responsibilities,status,publisher_id) VALUES(?,?,?,?,?,?,?,'','draft',NULLIF(?,0))`, in.Title, in.DepartmentID, in.WorkType, in.Location, in.Headcount, in.Description, in.Requirements, actor)
	if err != nil {
		return Position{}, err
	}
	value := Position{ID: lastID(r), Title: in.Title, DepartmentID: in.DepartmentID, WorkType: in.WorkType, Location: in.Location, Headcount: in.Headcount, Description: in.Description, Requirements: in.Requirements, Status: PositionDraft}
	return value, nil
}
func (s MySQLStore) UpdatePosition(ctx context.Context, id int64, in PositionInput) (PositionDetail, error) {
	if in.WorkType == "" {
		in.WorkType = "full_time"
	}
	if in.Headcount < 1 {
		in.Headcount = 1
	}
	result, err := s.db.ExecContext(ctx, `UPDATE hrbp_job_position SET title=?,department_id=?,work_type=?,location=?,headcount=?,description=?,requirements=? WHERE id=?`, in.Title, in.DepartmentID, in.WorkType, in.Location, in.Headcount, in.Description, in.Requirements, id)
	if err = changed(result, err); err != nil {
		return PositionDetail{}, errors.New("岗位不存在")
	}
	return s.GetPosition(ctx, id)
}
func (s MySQLStore) ListPipelines(ctx context.Context, stage string) ([]Pipeline, error) {
	query := pipelineSelect
	args := []any{}
	if stage != "" {
		query += " WHERE p.current_stage=?"
		args = append(args, stage)
	}
	query += " ORDER BY p.created_at DESC"
	rows, err := s.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	values := []Pipeline{}
	for rows.Next() {
		x, scanErr := scanPipeline(rows)
		if scanErr != nil {
			return nil, scanErr
		}
		values = append(values, x)
	}
	return values, rows.Err()
}
func (s MySQLStore) CreateCandidate(ctx context.Context, in CandidateInput, actor int64) (Pipeline, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Pipeline{}, err
	}
	defer tx.Rollback()
	if in.FileType == "" {
		in.FileType = "pdf"
	}
	r, err := tx.ExecContext(ctx, `INSERT INTO hrbp_resume_submission(position_id,candidate_name,candidate_phone,candidate_email,file_type,file_path,file_name,file_size,status,submitter_id) VALUES(?,?,?,?,?,?,?,?,'pending',NULLIF(?,0))`, in.PositionID, in.CandidateName, in.Phone, in.Email, in.FileType, in.FilePath, in.FileName, in.FileSize, actor)
	if err != nil {
		return Pipeline{}, err
	}
	resumeID := lastID(r)
	r, err = tx.ExecContext(ctx, `INSERT INTO hrbp_candidate_pipeline(resume_submission_id,position_id,current_stage,stage_result,is_active) VALUES(?,?,'hr_review','pending',1)`, resumeID, in.PositionID)
	if err != nil {
		return Pipeline{}, err
	}
	pipelineID := lastID(r)
	if _, err = tx.ExecContext(ctx, `INSERT INTO hrbp_pipeline_stage_log(pipeline_id,stage,action,operator_id,detail,metadata) VALUES(?,'hr_review','enter',NULLIF(?,0),'简历已登记，等待HR人工筛选',JSON_OBJECT())`, pipelineID, actor); err != nil {
		return Pipeline{}, err
	}
	if err = tx.Commit(); err != nil {
		return Pipeline{}, err
	}
	return s.pipeline(ctx, pipelineID)
}
func (s MySQLStore) ListResumes(ctx context.Context, positionID int64, status string) ([]Resume, error) {
	query, args := resumeSelect+" WHERE r.position_id=?", []any{positionID}
	if status != "" {
		query += " AND r.status=?"
		args = append(args, status)
	}
	rows, err := s.db.QueryContext(ctx, query+" ORDER BY r.submitted_at DESC", args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Resume{}
	for rows.Next() {
		var x Resume
		if err = scanResume(rows, &x); err != nil {
			return nil, err
		}
		items = append(items, x)
	}
	return items, rows.Err()
}
func (s MySQLStore) GetResumeReport(ctx context.Context, id int64) (ResumeReport, error) {
	var x ResumeReport
	err := s.db.QueryRowContext(ctx, `SELECT r.id,r.position_id,r.candidate_name,r.candidate_phone,r.candidate_email,r.file_type,r.file_path,r.file_name,r.file_size,r.status,DATE_FORMAT(r.submitted_at,'%Y-%m-%d %H:%i'),r.error_message,
		COALESCE(CAST(a.match_score AS CHAR),''),COALESCE(a.match_level,''),COALESCE(a.extracted_name,''),COALESCE(a.extracted_phone,''),COALESCE(a.extracted_email,''),COALESCE(a.extracted_education,''),COALESCE(a.extracted_experience_years,0),COALESCE(a.extracted_skills,''),COALESCE(a.extracted_work_experience,''),COALESCE(a.strength_analysis,''),COALESCE(a.weakness_analysis,''),COALESCE(a.skill_match_detail,''),COALESCE(a.experience_match_detail,''),COALESCE(a.education_match_detail,''),COALESCE(a.comprehensive_evaluation,''),COALESCE(a.recommendation,'')
		FROM hrbp_resume_submission r LEFT JOIN hrbp_resume_analysis_report a ON a.resume_id=r.id WHERE r.id=?`, id).Scan(
		&x.ID, &x.PositionID, &x.CandidateName, &x.Phone, &x.Email, &x.FileType, &x.FilePath, &x.FileName, &x.FileSize, &x.Status, &x.SubmittedAt, &x.ErrorMessage,
		&x.MatchScore, &x.MatchLevel, &x.ExtractedName, &x.ExtractedPhone, &x.ExtractedEmail, &x.ExtractedEducation, &x.ExtractedExperience, &x.ExtractedSkills, &x.ExtractedWorkExperience, &x.StrengthAnalysis, &x.WeaknessAnalysis, &x.SkillMatchDetail, &x.ExperienceMatchDetail, &x.EducationMatchDetail, &x.ComprehensiveEvaluation, &x.Recommendation,
	)
	if errors.Is(err, sql.ErrNoRows) {
		return ResumeReport{}, errors.New("简历不存在")
	}
	return x, err
}
func (s MySQLStore) ReviewPipeline(ctx context.Context, id int64, action, comment string, actor int64) (Pipeline, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Pipeline{}, err
	}
	defer tx.Rollback()
	p, err := pipelineFrom(tx.QueryRowContext(ctx, pipelineSelect+" WHERE p.id=? FOR UPDATE", id))
	if err != nil {
		return Pipeline{}, errors.New("候选人流程不存在")
	}
	next, err := ApplyReview(p, action, comment, actor)
	if err != nil {
		return Pipeline{}, err
	}
	_, err = tx.ExecContext(ctx, `UPDATE hrbp_candidate_pipeline SET current_stage=?,stage_result=?,hr_reviewer_id=?,hr_comment=?,hr_reviewed_at=NOW(6),is_active=? WHERE id=?`, next.CurrentStage, next.StageResult, actor, next.HRComment, next.Active, id)
	if err != nil {
		return Pipeline{}, err
	}
	logAction := "manual_approve"
	if action == "reject" {
		logAction = "manual_reject"
	}
	_, err = tx.ExecContext(ctx, `INSERT INTO hrbp_pipeline_stage_log(pipeline_id,stage,action,operator_id,detail,metadata) VALUES(?,?,?,?,?,JSON_OBJECT())`, id, p.CurrentStage, logAction, actor, next.HRComment)
	if err != nil {
		return Pipeline{}, err
	}
	if err = tx.Commit(); err != nil {
		return Pipeline{}, err
	}
	return s.pipeline(ctx, id)
}
func (s MySQLStore) AdvancePipeline(ctx context.Context, id int64, target string, actor int64) (Pipeline, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Pipeline{}, err
	}
	defer tx.Rollback()
	p, err := pipelineFrom(tx.QueryRowContext(ctx, pipelineSelect+" WHERE p.id=? FOR UPDATE", id))
	if err != nil {
		return Pipeline{}, errors.New("候选人流程不存在")
	}
	next, err := AdvancePipeline(p, target)
	if err != nil {
		return Pipeline{}, err
	}
	_, err = tx.ExecContext(ctx, `UPDATE hrbp_candidate_pipeline SET current_stage=?,stage_result=?,is_active=? WHERE id=?`, next.CurrentStage, next.StageResult, next.Active, id)
	if err != nil {
		return Pipeline{}, err
	}
	_, err = tx.ExecContext(ctx, `INSERT INTO hrbp_pipeline_stage_log(pipeline_id,stage,action,operator_id,detail,metadata) VALUES(?,?,'manual_approve',NULLIF(?,0),?,JSON_OBJECT('from_stage',?))`, id, target, actor, "人工推进到 "+target, p.CurrentStage)
	if err != nil {
		return Pipeline{}, err
	}
	if err = tx.Commit(); err != nil {
		return Pipeline{}, err
	}
	return s.pipeline(ctx, id)
}
func (s MySQLStore) ListInterviews(ctx context.Context) ([]Interview, error) {
	rows, err := s.db.QueryContext(ctx, interviewSelect+" ORDER BY i.created_at DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	values := []Interview{}
	for rows.Next() {
		var x Interview
		if err = rows.Scan(&x.ID, &x.PipelineID, &x.CandidateName, &x.ContactInfo, &x.NotificationType, &x.InterviewType, &x.InterviewTime, &x.Location, &x.Message, &x.Status, &x.ExternalID); err != nil {
			return nil, err
		}
		values = append(values, x)
	}
	return values, rows.Err()
}
func (s MySQLStore) CreateInterview(ctx context.Context, in InterviewInput, actor int64) (Interview, error) {
	r, err := s.db.ExecContext(ctx, `INSERT INTO hrbp_interview_invitation(pipeline_id,notification_type,interview_type,interview_time,interview_location,message_content,status,sender_id) VALUES(?,?,?,?,?,?,'pending',NULLIF(?,0))`, in.PipelineID, in.NotificationType, in.InterviewType, nullTime(in.InterviewTime), in.Location, in.Message, actor)
	if err != nil {
		return Interview{}, err
	}
	return s.interview(ctx, lastID(r))
}
func (s MySQLStore) MarkInterviewSent(ctx context.Context, id int64, externalID string) (Interview, error) {
	if externalID != "" {
		result, err := s.db.ExecContext(ctx, `UPDATE hrbp_interview_invitation SET status='sent',external_id=?,sent_at=NOW(6),error_message='' WHERE id=? AND status='pending'`, externalID, id)
		if err = changed(result, err); err != nil {
			return Interview{}, errors.New("面试邀请不存在或已发送")
		}
	}
	return s.interview(ctx, id)
}
func (s MySQLStore) ListExams(ctx context.Context) ([]Exam, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT e.id,e.title,e.exam_type,e.difficulty,e.description,e.duration_minutes,CAST(e.passing_score AS CHAR),e.is_active,COUNT(ce.id) FROM hrbp_online_exam e LEFT JOIN hrbp_candidate_exam ce ON ce.exam_id=e.id GROUP BY e.id ORDER BY e.created_at DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	values := []Exam{}
	for rows.Next() {
		var x Exam
		if err = rows.Scan(&x.ID, &x.Title, &x.ExamType, &x.Difficulty, &x.Description, &x.DurationMinutes, &x.PassingScore, &x.Active, &x.CandidateCount); err != nil {
			return nil, err
		}
		values = append(values, x)
	}
	return values, rows.Err()
}
func (s MySQLStore) GetExamDetail(ctx context.Context, id int64) (ExamDetail, error) {
	var x ExamDetail
	err := s.db.QueryRowContext(ctx, `SELECT e.id,e.title,e.exam_type,e.difficulty,e.description,e.duration_minutes,CAST(e.passing_score AS CHAR),e.is_active,COUNT(ce.id) FROM hrbp_online_exam e LEFT JOIN hrbp_candidate_exam ce ON ce.exam_id=e.id WHERE e.id=? GROUP BY e.id`, id).Scan(&x.ID, &x.Title, &x.ExamType, &x.Difficulty, &x.Description, &x.DurationMinutes, &x.PassingScore, &x.Active, &x.CandidateCount)
	if errors.Is(err, sql.ErrNoRows) {
		return ExamDetail{}, errors.New("考核不存在")
	}
	if err != nil {
		return ExamDetail{}, err
	}
	rows, err := s.db.QueryContext(ctx, `SELECT id,exam_id,COALESCE(bank_group_id,0),question_type,content,options,correct_answer,CAST(score AS CHAR),sort_order,tags FROM hrbp_exam_question WHERE exam_id=? ORDER BY sort_order,id`, id)
	if err != nil {
		return ExamDetail{}, err
	}
	defer rows.Close()
	x.Questions = []ExamQuestion{}
	for rows.Next() {
		var question ExamQuestion
		if err = rows.Scan(&question.ID, &question.ExamID, &question.BankGroupID, &question.QuestionType, &question.Content, &question.Options, &question.CorrectAnswer, &question.Score, &question.SortOrder, &question.Tags); err != nil {
			return ExamDetail{}, err
		}
		x.Questions = append(x.Questions, question)
	}
	return x, rows.Err()
}
func (s MySQLStore) CreateExam(ctx context.Context, in ExamInput, actor int64) (Exam, error) {
	if in.ExamType == "" {
		in.ExamType = "technical"
	}
	if in.Difficulty == "" {
		in.Difficulty = "medium"
	}
	if in.PassingScore == "" {
		in.PassingScore = "60"
	}
	r, err := s.db.ExecContext(ctx, `INSERT INTO hrbp_online_exam(title,exam_type,difficulty,description,duration_minutes,passing_score,total_score,is_active,creator_id) VALUES(?,?,?,?,?,?,100,1,NULLIF(?,0))`, in.Title, in.ExamType, in.Difficulty, in.Description, in.DurationMinutes, in.PassingScore, actor)
	if err != nil {
		return Exam{}, err
	}
	return Exam{ID: lastID(r), Title: in.Title, ExamType: in.ExamType, Difficulty: in.Difficulty, Description: in.Description, DurationMinutes: in.DurationMinutes, PassingScore: in.PassingScore, Active: true}, nil
}
func (s MySQLStore) UpdateExam(ctx context.Context, id int64, in ExamInput) (ExamDetail, error) {
	if in.ExamType == "" {
		in.ExamType = "technical"
	}
	if in.Difficulty == "" {
		in.Difficulty = "medium"
	}
	if in.PassingScore == "" {
		in.PassingScore = "60"
	}
	var active any
	if in.Active != nil {
		active = *in.Active
	}
	result, err := s.db.ExecContext(ctx, `UPDATE hrbp_online_exam SET title=?,exam_type=?,difficulty=?,description=?,duration_minutes=?,passing_score=?,is_active=COALESCE(?,is_active) WHERE id=?`, in.Title, in.ExamType, in.Difficulty, in.Description, in.DurationMinutes, in.PassingScore, active, id)
	if err = changed(result, err); err != nil {
		return ExamDetail{}, errors.New("考核不存在")
	}
	return s.GetExamDetail(ctx, id)
}
func (s MySQLStore) CreateQuestion(ctx context.Context, in ExamQuestionInput) (ExamQuestion, error) {
	in.Options = validJSON(in.Options, []byte(`[]`))
	in.Tags = validJSON(in.Tags, []byte(`[]`))
	if in.Score == "" {
		in.Score = "5"
	}
	r, err := s.db.ExecContext(ctx, `INSERT INTO hrbp_exam_question(exam_id,bank_group_id,question_type,content,options,correct_answer,score,sort_order,tags) VALUES(?,NULLIF(?,0),?,?,?,?,?,?,?)`, in.ExamID, in.BankGroupID, in.QuestionType, in.Content, in.Options, in.CorrectAnswer, in.Score, in.SortOrder, in.Tags)
	if err != nil {
		return ExamQuestion{}, err
	}
	return s.question(ctx, lastID(r))
}
func (s MySQLStore) UpdateQuestion(ctx context.Context, id int64, in ExamQuestionInput) (ExamQuestion, error) {
	in.Options = validJSON(in.Options, []byte(`[]`))
	in.Tags = validJSON(in.Tags, []byte(`[]`))
	if in.Score == "" {
		in.Score = "5"
	}
	r, err := s.db.ExecContext(ctx, `UPDATE hrbp_exam_question SET exam_id=?,bank_group_id=NULLIF(?,0),question_type=?,content=?,options=?,correct_answer=?,score=?,sort_order=?,tags=? WHERE id=?`, in.ExamID, in.BankGroupID, in.QuestionType, in.Content, in.Options, in.CorrectAnswer, in.Score, in.SortOrder, in.Tags, id)
	if err = changed(r, err); err != nil {
		return ExamQuestion{}, errors.New("题目不存在")
	}
	return s.question(ctx, id)
}
func (s MySQLStore) DeleteQuestion(ctx context.Context, id int64) error {
	r, err := s.db.ExecContext(ctx, `DELETE FROM hrbp_exam_question WHERE id=?`, id)
	if err = changed(r, err); err != nil {
		return errors.New("题目不存在")
	}
	return nil
}
func (s MySQLStore) ListPipelineConfigs(ctx context.Context) ([]PipelineConfig, error) {
	for _, config := range defaultPipelineConfigs() {
		if _, err := s.db.ExecContext(ctx, `INSERT IGNORE INTO hrbp_recruitment_config(stage,stage_name,exec_mode,sort_order,is_enabled,description) VALUES(?,?,?,?,?,?)`, config.Stage, config.StageName, config.ExecMode, config.SortOrder, config.Enabled, config.Description); err != nil {
			return nil, err
		}
	}
	rows, err := s.db.QueryContext(ctx, `SELECT stage,stage_name,exec_mode,sort_order,is_enabled,description FROM hrbp_recruitment_config ORDER BY sort_order`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []PipelineConfig{}
	for rows.Next() {
		var item PipelineConfig
		if err = rows.Scan(&item.Stage, &item.StageName, &item.ExecMode, &item.SortOrder, &item.Enabled, &item.Description); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) UpdatePipelineConfig(ctx context.Context, stage, mode string, enabled bool) (PipelineConfig, error) {
	r, err := s.db.ExecContext(ctx, `UPDATE hrbp_recruitment_config SET exec_mode=?,is_enabled=? WHERE stage=?`, mode, enabled, stage)
	if err = changed(r, err); err != nil {
		return PipelineConfig{}, errors.New("流程阶段配置不存在")
	}
	var item PipelineConfig
	err = s.db.QueryRowContext(ctx, `SELECT stage,stage_name,exec_mode,sort_order,is_enabled,description FROM hrbp_recruitment_config WHERE stage=?`, stage).Scan(&item.Stage, &item.StageName, &item.ExecMode, &item.SortOrder, &item.Enabled, &item.Description)
	return item, err
}
func (s MySQLStore) ListQuestionBanks(ctx context.Context) ([]QuestionBankGroup, error) {
	rows, err := s.db.QueryContext(ctx, questionBankSelect+" GROUP BY g.id ORDER BY g.created_at DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []QuestionBankGroup{}
	for rows.Next() {
		var item QuestionBankGroup
		if err = scanQuestionBank(rows, &item); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) CreateQuestionBank(ctx context.Context, in QuestionBankInput, actor int64) (QuestionBankGroup, error) {
	if in.Difficulty == "" {
		in.Difficulty = "medium"
	}
	active := true
	if in.Active != nil {
		active = *in.Active
	}
	functionTags, _ := json.Marshal(in.FunctionTags)
	tags, _ := json.Marshal(in.Tags)
	r, err := s.db.ExecContext(ctx, `INSERT INTO hrbp_question_bank_group(name,position_id,function_tags,difficulty,tags,description,is_active,creator_id) VALUES(?,NULLIF(?,0),?,?,?,?,?,NULLIF(?,0))`, in.Name, in.PositionID, functionTags, in.Difficulty, tags, in.Description, active, actor)
	if err != nil {
		return QuestionBankGroup{}, err
	}
	return s.questionBank(ctx, lastID(r))
}
func (s MySQLStore) UpdateQuestionBank(ctx context.Context, id int64, in QuestionBankInput) (QuestionBankGroup, error) {
	if in.Difficulty == "" {
		in.Difficulty = "medium"
	}
	functionTags, _ := json.Marshal(in.FunctionTags)
	tags, _ := json.Marshal(in.Tags)
	var active any
	if in.Active != nil {
		active = *in.Active
	}
	r, err := s.db.ExecContext(ctx, `UPDATE hrbp_question_bank_group SET name=?,position_id=NULLIF(?,0),function_tags=?,difficulty=?,tags=?,description=?,is_active=COALESCE(?,is_active) WHERE id=?`, in.Name, in.PositionID, functionTags, in.Difficulty, tags, in.Description, active, id)
	if err = changed(r, err); err != nil {
		return QuestionBankGroup{}, errors.New("题库分组不存在")
	}
	return s.questionBank(ctx, id)
}
func (s MySQLStore) DeleteQuestionBank(ctx context.Context, id int64) error {
	r, err := s.db.ExecContext(ctx, `DELETE FROM hrbp_question_bank_group WHERE id=?`, id)
	if err = changed(r, err); err != nil {
		return errors.New("题库分组不存在")
	}
	return nil
}
func (s MySQLStore) ListAutoGenerationRules(ctx context.Context) ([]AutoGenerationRule, error) {
	rows, err := s.db.QueryContext(ctx, autoRuleSelect+" ORDER BY r.created_at DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []AutoGenerationRule{}
	for rows.Next() {
		var item AutoGenerationRule
		if err = scanAutoRule(rows, &item); err != nil {
			return nil, err
		}
		if item.BankGroupIDs, err = s.autoRuleGroups(ctx, item.ID); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) CreateAutoGenerationRule(ctx context.Context, in AutoGenerationRuleInput, actor int64) (AutoGenerationRule, error) {
	if in.Status == "" {
		in.Status = "draft"
	}
	if in.TotalScore == "" {
		in.TotalScore = "100"
	}
	in.DifficultyDistribution = validJSON(in.DifficultyDistribution, []byte(`{}`))
	in.QuestionTypeDistribution = validJSON(in.QuestionTypeDistribution, []byte(`{}`))
	in.TagRequirements = validJSON(in.TagRequirements, []byte(`{}`))
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return AutoGenerationRule{}, err
	}
	defer tx.Rollback()
	r, err := tx.ExecContext(ctx, `INSERT INTO hrbp_exam_auto_generation_rule(name,description,total_questions,total_score,difficulty_distribution,question_type_distribution,tag_requirements,position_filter_id,status,creator_id) VALUES(?,?,?,?,?,?,?,NULLIF(?,0),?,NULLIF(?,0))`, in.Name, in.Description, in.TotalQuestions, in.TotalScore, in.DifficultyDistribution, in.QuestionTypeDistribution, in.TagRequirements, in.PositionFilterID, in.Status, actor)
	if err != nil {
		return AutoGenerationRule{}, err
	}
	id := lastID(r)
	if err = replaceAutoRuleGroups(ctx, tx, id, in.BankGroupIDs); err != nil {
		return AutoGenerationRule{}, err
	}
	if err = tx.Commit(); err != nil {
		return AutoGenerationRule{}, err
	}
	return s.autoRule(ctx, id)
}
func (s MySQLStore) UpdateAutoGenerationRule(ctx context.Context, id int64, in AutoGenerationRuleInput) (AutoGenerationRule, error) {
	if in.Status == "" {
		in.Status = "draft"
	}
	if in.TotalScore == "" {
		in.TotalScore = "100"
	}
	in.DifficultyDistribution = validJSON(in.DifficultyDistribution, []byte(`{}`))
	in.QuestionTypeDistribution = validJSON(in.QuestionTypeDistribution, []byte(`{}`))
	in.TagRequirements = validJSON(in.TagRequirements, []byte(`{}`))
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return AutoGenerationRule{}, err
	}
	defer tx.Rollback()
	r, err := tx.ExecContext(ctx, `UPDATE hrbp_exam_auto_generation_rule SET name=?,description=?,total_questions=?,total_score=?,difficulty_distribution=?,question_type_distribution=?,tag_requirements=?,position_filter_id=NULLIF(?,0),status=? WHERE id=?`, in.Name, in.Description, in.TotalQuestions, in.TotalScore, in.DifficultyDistribution, in.QuestionTypeDistribution, in.TagRequirements, in.PositionFilterID, in.Status, id)
	if err = changed(r, err); err != nil {
		return AutoGenerationRule{}, errors.New("自动组卷规则不存在")
	}
	if err = replaceAutoRuleGroups(ctx, tx, id, in.BankGroupIDs); err != nil {
		return AutoGenerationRule{}, err
	}
	if err = tx.Commit(); err != nil {
		return AutoGenerationRule{}, err
	}
	return s.autoRule(ctx, id)
}
func (s MySQLStore) PreviewAutoGeneration(ctx context.Context, id int64) (GenerationPreview, error) {
	rule, err := s.autoRule(ctx, id)
	if err != nil {
		return GenerationPreview{}, err
	}
	questions, total, err := s.autoRuleQuestions(ctx, rule)
	if err != nil {
		return GenerationPreview{}, err
	}
	return GenerationPreview{RuleID: id, AvailableQuestions: total, SelectedQuestions: questions, Shortage: max(0, rule.TotalQuestions-total)}, nil
}
func (s MySQLStore) ExecuteAutoGeneration(ctx context.Context, id int64, title string, actor int64) (GeneratedExam, error) {
	rule, err := s.autoRule(ctx, id)
	if err != nil {
		return GeneratedExam{}, err
	}
	questions, total, err := s.autoRuleQuestions(ctx, rule)
	if err != nil {
		return GeneratedExam{}, err
	}
	if total < rule.TotalQuestions {
		return GeneratedExam{}, errors.New("题库可用题目不足")
	}
	if strings.TrimSpace(title) == "" {
		title = rule.Name + " 自动组卷"
	}
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return GeneratedExam{}, err
	}
	defer tx.Rollback()
	r, err := tx.ExecContext(ctx, `INSERT INTO hrbp_online_exam(title,exam_type,difficulty,description,duration_minutes,passing_score,total_score,is_active,creator_id) VALUES(?,'custom','medium',?,60,60,?,1,NULLIF(?,0))`, title, "由规则「"+rule.Name+"」自动生成", rule.TotalScore, actor)
	if err != nil {
		return GeneratedExam{}, err
	}
	examID := lastID(r)
	for index, question := range questions {
		if _, err = tx.ExecContext(ctx, `INSERT INTO hrbp_exam_question(exam_id,bank_group_id,question_type,content,options,correct_answer,score,sort_order,tags) VALUES(?,?,?,?,?,?,?,?,?)`, examID, question.BankGroupID, question.QuestionType, question.Content, question.Options, question.CorrectAnswer, question.Score, index+1, question.Tags); err != nil {
			return GeneratedExam{}, err
		}
	}
	if err = tx.Commit(); err != nil {
		return GeneratedExam{}, err
	}
	return GeneratedExam{ExamID: examID, QuestionCount: len(questions)}, nil
}
func (s MySQLStore) AssignExam(ctx context.Context, examID, pipelineID, actor int64) (CandidateExam, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return CandidateExam{}, err
	}
	defer tx.Rollback()
	var stage string
	if err = tx.QueryRowContext(ctx, `SELECT current_stage FROM hrbp_candidate_pipeline WHERE id=? AND is_active=1 FOR UPDATE`, pipelineID).Scan(&stage); err != nil {
		return CandidateExam{}, errors.New("候选人流程不存在")
	}
	if stage != StageOnlineExam {
		return CandidateExam{}, errors.New("候选人不在在线考核阶段")
	}
	r, err := tx.ExecContext(ctx, `INSERT INTO hrbp_candidate_exam(pipeline_id,exam_id,status,assigned_by_id) VALUES(?,?,'assigned',NULLIF(?,0))`, pipelineID, examID, actor)
	if err != nil {
		return CandidateExam{}, err
	}
	if err = tx.Commit(); err != nil {
		return CandidateExam{}, err
	}
	return s.candidateExam(ctx, lastID(r))
}
func (s MySQLStore) ReviewCandidateExam(ctx context.Context, id int64, action, score, feedback string, actor int64) (CandidateExam, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return CandidateExam{}, err
	}
	defer tx.Rollback()
	var pipelineID int64
	if err = tx.QueryRowContext(ctx, `SELECT pipeline_id FROM hrbp_candidate_exam WHERE id=? FOR UPDATE`, id).Scan(&pipelineID); err != nil {
		return CandidateExam{}, errors.New("考核记录不存在")
	}
	status := "hr_reviewed"
	if action == "pass" {
		status = ExamPassed
	} else if action == "fail" {
		status = ExamFailed
	}
	_, err = tx.ExecContext(ctx, `UPDATE hrbp_candidate_exam SET status=?,hr_score=NULLIF(?,''),hr_feedback=?,reviewer_id=NULLIF(?,0),reviewed_at=NOW(6) WHERE id=?`, status, score, feedback, actor, id)
	if err != nil {
		return CandidateExam{}, err
	}
	if action == "pass" {
		_, err = tx.ExecContext(ctx, `UPDATE hrbp_candidate_pipeline SET current_stage='offer',stage_result='passed' WHERE id=? AND current_stage='exam_review'`, pipelineID)
	} else if action == "fail" {
		_, err = tx.ExecContext(ctx, `UPDATE hrbp_candidate_pipeline SET current_stage='rejected',stage_result='rejected',is_active=0 WHERE id=?`, pipelineID)
	}
	if err != nil {
		return CandidateExam{}, err
	}
	if err = tx.Commit(); err != nil {
		return CandidateExam{}, err
	}
	return s.candidateExam(ctx, id)
}
func (s MySQLStore) ListCandidateExams(ctx context.Context, examID int64, status string) ([]CandidateExam, error) {
	query, args := candidateExamSelect+" WHERE ce.exam_id=?", []any{examID}
	if status != "" {
		query += " AND ce.status=?"
		args = append(args, status)
	}
	rows, err := s.db.QueryContext(ctx, query+" ORDER BY ce.created_at DESC", args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []CandidateExam{}
	for rows.Next() {
		var item CandidateExam
		if err = scanCandidateExam(rows, &item); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) ListOnboarding(ctx context.Context) ([]Onboarding, error) {
	rows, err := s.db.QueryContext(ctx, onboardingSelect+" ORDER BY o.created_at DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	values := []Onboarding{}
	for rows.Next() {
		var x Onboarding
		if err = rows.Scan(&x.ID, &x.PipelineID, &x.CandidateName, &x.PositionTitle, &x.Status, &x.ExpectedDate, &x.ActualDate, &x.SalaryOffered, &x.Remarks); err != nil {
			return nil, err
		}
		values = append(values, x)
	}
	return values, rows.Err()
}
func (s MySQLStore) SaveOnboarding(ctx context.Context, in OnboardingInput, actor int64) (Onboarding, error) {
	if in.Status == "" {
		in.Status = "pending"
	}
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Onboarding{}, err
	}
	defer tx.Rollback()
	var stage string
	if err = tx.QueryRowContext(ctx, `SELECT current_stage FROM hrbp_candidate_pipeline WHERE id=? FOR UPDATE`, in.PipelineID).Scan(&stage); err != nil {
		return Onboarding{}, errors.New("候选人流程不存在")
	}
	if stage != StageOnboarding && stage != StageOffer {
		return Onboarding{}, errors.New("候选人尚未进入入职阶段")
	}
	if in.Complete {
		in.Status = "completed"
	}
	_, err = tx.ExecContext(ctx, `INSERT INTO hrbp_onboarding_record(pipeline_id,status,expected_date,actual_date,salary_offered,remarks,handler_id) VALUES(?,?,NULLIF(?,''),NULLIF(?,''),NULLIF(?,''),?,NULLIF(?,0)) ON DUPLICATE KEY UPDATE status=VALUES(status),expected_date=VALUES(expected_date),actual_date=VALUES(actual_date),salary_offered=VALUES(salary_offered),remarks=VALUES(remarks),handler_id=VALUES(handler_id)`, in.PipelineID, in.Status, in.ExpectedDate, in.ActualDate, in.SalaryOffered, in.Remarks, actor)
	if err != nil {
		return Onboarding{}, err
	}
	nextStage, active := StageOnboarding, true
	if in.Complete {
		nextStage, active = StageCompleted, false
	}
	_, err = tx.ExecContext(ctx, `UPDATE hrbp_candidate_pipeline SET current_stage=?,stage_result=?,is_active=? WHERE id=?`, nextStage, map[bool]string{true: ResultPassed, false: ResultPending}[in.Complete], active, in.PipelineID)
	if err != nil {
		return Onboarding{}, err
	}
	if err = tx.Commit(); err != nil {
		return Onboarding{}, err
	}
	return s.onboarding(ctx, in.PipelineID)
}

const pipelineSelect = `SELECT p.id,p.resume_submission_id,p.position_id,j.title,r.candidate_name,r.candidate_phone,r.candidate_email,p.current_stage,p.stage_result,COALESCE(p.hr_reviewer_id,0),p.hr_comment,COALESCE(CAST(p.overall_score AS CHAR),''),p.is_active,DATE_FORMAT(p.created_at,'%Y-%m-%d %H:%i') FROM hrbp_candidate_pipeline p JOIN hrbp_resume_submission r ON r.id=p.resume_submission_id JOIN hrbp_job_position j ON j.id=p.position_id`

const questionBankSelect = `SELECT g.id,g.name,COALESCE(g.position_id,0),COALESCE(p.title,''),g.function_tags,g.difficulty,g.tags,g.description,g.is_active,COUNT(q.id) FROM hrbp_question_bank_group g LEFT JOIN hrbp_job_position p ON p.id=g.position_id LEFT JOIN hrbp_exam_question q ON q.bank_group_id=g.id`

func scanQuestionBank(row rowScanner, x *QuestionBankGroup) error {
	var functionTags, tags []byte
	if err := row.Scan(&x.ID, &x.Name, &x.PositionID, &x.PositionTitle, &functionTags, &x.Difficulty, &tags, &x.Description, &x.Active, &x.QuestionCount); err != nil {
		return err
	}
	_ = json.Unmarshal(functionTags, &x.FunctionTags)
	_ = json.Unmarshal(tags, &x.Tags)
	if x.FunctionTags == nil {
		x.FunctionTags = []string{}
	}
	if x.Tags == nil {
		x.Tags = []string{}
	}
	return nil
}
func (s MySQLStore) questionBank(ctx context.Context, id int64) (QuestionBankGroup, error) {
	var x QuestionBankGroup
	row := s.db.QueryRowContext(ctx, questionBankSelect+" WHERE g.id=? GROUP BY g.id", id)
	err := scanQuestionBank(row, &x)
	if errors.Is(err, sql.ErrNoRows) {
		return QuestionBankGroup{}, errors.New("题库分组不存在")
	}
	return x, err
}

const autoRuleSelect = `SELECT r.id,r.name,r.description,r.total_questions,CAST(r.total_score AS CHAR),r.difficulty_distribution,r.question_type_distribution,r.tag_requirements,COALESCE(r.position_filter_id,0),r.status FROM hrbp_exam_auto_generation_rule r`

func scanAutoRule(row rowScanner, x *AutoGenerationRule) error {
	return row.Scan(&x.ID, &x.Name, &x.Description, &x.TotalQuestions, &x.TotalScore, &x.DifficultyDistribution, &x.QuestionTypeDistribution, &x.TagRequirements, &x.PositionFilterID, &x.Status)
}
func (s MySQLStore) autoRule(ctx context.Context, id int64) (AutoGenerationRule, error) {
	var x AutoGenerationRule
	err := scanAutoRule(s.db.QueryRowContext(ctx, autoRuleSelect+" WHERE r.id=?", id), &x)
	if errors.Is(err, sql.ErrNoRows) {
		return AutoGenerationRule{}, errors.New("自动组卷规则不存在")
	}
	if err != nil {
		return AutoGenerationRule{}, err
	}
	x.BankGroupIDs, err = s.autoRuleGroups(ctx, id)
	return x, err
}
func (s MySQLStore) autoRuleGroups(ctx context.Context, id int64) ([]int64, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT group_id FROM hrbp_exam_auto_generation_rule_group WHERE rule_id=? ORDER BY group_id`, id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	values := []int64{}
	for rows.Next() {
		var groupID int64
		if err = rows.Scan(&groupID); err != nil {
			return nil, err
		}
		values = append(values, groupID)
	}
	return values, rows.Err()
}
func replaceAutoRuleGroups(ctx context.Context, tx *sql.Tx, ruleID int64, groupIDs []int64) error {
	if _, err := tx.ExecContext(ctx, `DELETE FROM hrbp_exam_auto_generation_rule_group WHERE rule_id=?`, ruleID); err != nil {
		return err
	}
	for _, groupID := range groupIDs {
		if groupID < 1 {
			return errors.New("题库分组无效")
		}
		if _, err := tx.ExecContext(ctx, `INSERT INTO hrbp_exam_auto_generation_rule_group(rule_id,group_id) VALUES(?,?)`, ruleID, groupID); err != nil {
			return err
		}
	}
	return nil
}
func (s MySQLStore) autoRuleQuestions(ctx context.Context, rule AutoGenerationRule) ([]ExamQuestion, int, error) {
	var total int
	if err := s.db.QueryRowContext(ctx, `SELECT COUNT(*) FROM hrbp_exam_question q JOIN hrbp_exam_auto_generation_rule_group link ON link.group_id=q.bank_group_id WHERE link.rule_id=?`, rule.ID).Scan(&total); err != nil {
		return nil, 0, err
	}
	rows, err := s.db.QueryContext(ctx, `SELECT q.id,q.exam_id,COALESCE(q.bank_group_id,0),q.question_type,q.content,q.options,q.correct_answer,CAST(q.score AS CHAR),q.sort_order,q.tags FROM hrbp_exam_question q JOIN hrbp_exam_auto_generation_rule_group link ON link.group_id=q.bank_group_id WHERE link.rule_id=? ORDER BY q.sort_order,q.id LIMIT ?`, rule.ID, rule.TotalQuestions)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	questions := []ExamQuestion{}
	for rows.Next() {
		var question ExamQuestion
		if err = rows.Scan(&question.ID, &question.ExamID, &question.BankGroupID, &question.QuestionType, &question.Content, &question.Options, &question.CorrectAnswer, &question.Score, &question.SortOrder, &question.Tags); err != nil {
			return nil, 0, err
		}
		questions = append(questions, question)
	}
	return questions, total, rows.Err()
}
func validJSON(value, fallback []byte) []byte {
	if json.Valid(value) {
		return value
	}
	return fallback
}
func defaultPipelineConfigs() []PipelineConfig {
	configs := []PipelineConfig{
		{Stage: StageResumeReceived, StageName: "简历已接收", ExecMode: "manual", SortOrder: 0},
		{Stage: "ai_matching", StageName: "AI匹配评分", ExecMode: "ai", SortOrder: 1},
		{Stage: StageHRReview, StageName: "HR审批筛选", ExecMode: "manual", SortOrder: 2},
		{Stage: StageContactInterview, StageName: "联系面试", ExecMode: "manual", SortOrder: 3},
		{Stage: StageInterview, StageName: "面试中", ExecMode: "manual", SortOrder: 4},
		{Stage: StageInterviewResult, StageName: "面试结果评估", ExecMode: "manual", SortOrder: 5},
		{Stage: StageOnlineExam, StageName: "在线考核", ExecMode: "manual", SortOrder: 6},
		{Stage: StageExamReview, StageName: "考核审批", ExecMode: "manual", SortOrder: 7},
		{Stage: StageOffer, StageName: "发放Offer", ExecMode: "manual", SortOrder: 8},
		{Stage: StageOnboarding, StageName: "入职办理", ExecMode: "manual", SortOrder: 9},
		{Stage: StageCompleted, StageName: "已完成", ExecMode: "auto", SortOrder: 10},
		{Stage: StageRejected, StageName: "已淘汰", ExecMode: "manual", SortOrder: 11},
	}
	for index := range configs {
		configs[index].Enabled = true
	}
	return configs
}
func max(a, b int) int {
	if a > b {
		return a
	}
	return b
}

const resumeSelect = `SELECT r.id,r.position_id,r.candidate_name,r.candidate_phone,r.candidate_email,r.file_type,r.file_path,r.file_name,r.file_size,r.status,DATE_FORMAT(r.submitted_at,'%Y-%m-%d %H:%i'),r.error_message FROM hrbp_resume_submission r`

func scanResume(row rowScanner, x *Resume) error {
	return row.Scan(&x.ID, &x.PositionID, &x.CandidateName, &x.Phone, &x.Email, &x.FileType, &x.FilePath, &x.FileName, &x.FileSize, &x.Status, &x.SubmittedAt, &x.ErrorMessage)
}

type rowScanner interface{ Scan(...any) error }

func pipelineFrom(row rowScanner) (Pipeline, error) {
	var x Pipeline
	err := row.Scan(&x.ID, &x.ResumeID, &x.PositionID, &x.PositionTitle, &x.CandidateName, &x.CandidatePhone, &x.CandidateEmail, &x.CurrentStage, &x.StageResult, &x.ReviewerID, &x.HRComment, &x.OverallScore, &x.Active, &x.CreatedAt)
	return x, err
}
func scanPipeline(row rowScanner) (Pipeline, error) { return pipelineFrom(row) }
func (s MySQLStore) pipeline(ctx context.Context, id int64) (Pipeline, error) {
	return pipelineFrom(s.db.QueryRowContext(ctx, pipelineSelect+" WHERE p.id=?", id))
}

const interviewSelect = `SELECT i.id,i.pipeline_id,r.candidate_name,CASE i.notification_type WHEN 'email' THEN r.candidate_email WHEN 'sms' THEN r.candidate_phone ELSE COALESCE(NULLIF(r.candidate_phone,''),r.candidate_email) END,i.notification_type,i.interview_type,COALESCE(DATE_FORMAT(i.interview_time,'%Y-%m-%dT%H:%i'),''),i.interview_location,i.message_content,i.status,i.external_id FROM hrbp_interview_invitation i JOIN hrbp_candidate_pipeline p ON p.id=i.pipeline_id JOIN hrbp_resume_submission r ON r.id=p.resume_submission_id`

func (s MySQLStore) interview(ctx context.Context, id int64) (Interview, error) {
	var x Interview
	err := s.db.QueryRowContext(ctx, interviewSelect+" WHERE i.id=?", id).Scan(&x.ID, &x.PipelineID, &x.CandidateName, &x.ContactInfo, &x.NotificationType, &x.InterviewType, &x.InterviewTime, &x.Location, &x.Message, &x.Status, &x.ExternalID)
	return x, err
}
func (s MySQLStore) candidateExam(ctx context.Context, id int64) (CandidateExam, error) {
	var x CandidateExam
	err := scanCandidateExam(s.db.QueryRowContext(ctx, candidateExamSelect+" WHERE ce.id=?", id), &x)
	return x, err
}

const candidateExamSelect = `SELECT ce.id,ce.pipeline_id,ce.exam_id,r.candidate_name,e.title,ce.status,COALESCE(CAST(ce.hr_score AS CHAR),''),ce.hr_feedback,ce.exam_link FROM hrbp_candidate_exam ce JOIN hrbp_candidate_pipeline p ON p.id=ce.pipeline_id JOIN hrbp_resume_submission r ON r.id=p.resume_submission_id JOIN hrbp_online_exam e ON e.id=ce.exam_id`

func scanCandidateExam(row rowScanner, x *CandidateExam) error {
	return row.Scan(&x.ID, &x.PipelineID, &x.ExamID, &x.CandidateName, &x.ExamTitle, &x.Status, &x.HRScore, &x.HRFeedback, &x.ExamLink)
}
func (s MySQLStore) question(ctx context.Context, id int64) (ExamQuestion, error) {
	var x ExamQuestion
	err := s.db.QueryRowContext(ctx, `SELECT id,exam_id,COALESCE(bank_group_id,0),question_type,content,options,correct_answer,CAST(score AS CHAR),sort_order,tags FROM hrbp_exam_question WHERE id=?`, id).Scan(&x.ID, &x.ExamID, &x.BankGroupID, &x.QuestionType, &x.Content, &x.Options, &x.CorrectAnswer, &x.Score, &x.SortOrder, &x.Tags)
	if errors.Is(err, sql.ErrNoRows) {
		return ExamQuestion{}, errors.New("题目不存在")
	}
	return x, err
}

const onboardingSelect = `SELECT o.id,o.pipeline_id,r.candidate_name,j.title,o.status,COALESCE(DATE_FORMAT(o.expected_date,'%Y-%m-%d'),''),COALESCE(DATE_FORMAT(o.actual_date,'%Y-%m-%d'),''),COALESCE(CAST(o.salary_offered AS CHAR),''),o.remarks FROM hrbp_onboarding_record o JOIN hrbp_candidate_pipeline p ON p.id=o.pipeline_id JOIN hrbp_resume_submission r ON r.id=p.resume_submission_id JOIN hrbp_job_position j ON j.id=p.position_id`

func (s MySQLStore) onboarding(ctx context.Context, pipelineID int64) (Onboarding, error) {
	var x Onboarding
	err := s.db.QueryRowContext(ctx, onboardingSelect+" WHERE o.pipeline_id=?", pipelineID).Scan(&x.ID, &x.PipelineID, &x.CandidateName, &x.PositionTitle, &x.Status, &x.ExpectedDate, &x.ActualDate, &x.SalaryOffered, &x.Remarks)
	return x, err
}
func lastID(r sql.Result) int64 { id, _ := r.LastInsertId(); return id }
func changed(r sql.Result, err error) error {
	if err != nil {
		return err
	}
	n, err := r.RowsAffected()
	if err != nil {
		return err
	}
	if n == 0 {
		return sql.ErrNoRows
	}
	return nil
}
func nullTime(value string) any {
	if strings.TrimSpace(value) == "" {
		return nil
	}
	return value
}

var _ Store = MySQLStore{}
