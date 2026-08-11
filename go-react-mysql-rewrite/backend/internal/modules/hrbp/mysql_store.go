package hrbp

import (
	"context"
	"database/sql"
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
	r, err := tx.ExecContext(ctx, `INSERT INTO hrbp_resume_submission(position_id,candidate_name,candidate_phone,candidate_email,file_type,file_path,file_name,status,submitter_id) VALUES(?,?,?,?,?,?,?,'pending',NULLIF(?,0))`, in.PositionID, in.CandidateName, in.Phone, in.Email, in.FileType, in.FilePath, in.FileName, actor)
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
	err := s.db.QueryRowContext(ctx, `SELECT ce.id,ce.pipeline_id,ce.exam_id,r.candidate_name,e.title,ce.status,COALESCE(CAST(ce.hr_score AS CHAR),''),ce.hr_feedback,ce.exam_link FROM hrbp_candidate_exam ce JOIN hrbp_candidate_pipeline p ON p.id=ce.pipeline_id JOIN hrbp_resume_submission r ON r.id=p.resume_submission_id JOIN hrbp_online_exam e ON e.id=ce.exam_id WHERE ce.id=?`, id).Scan(&x.ID, &x.PipelineID, &x.ExamID, &x.CandidateName, &x.ExamTitle, &x.Status, &x.HRScore, &x.HRFeedback, &x.ExamLink)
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
