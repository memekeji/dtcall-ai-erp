CREATE TABLE IF NOT EXISTS hrbp_job_position (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  title VARCHAR(200) NOT NULL,
  department_id BIGINT UNSIGNED NOT NULL,
  work_type VARCHAR(20) NOT NULL DEFAULT 'full_time',
  location VARCHAR(200) NOT NULL,
  salary_min DECIMAL(12,2) NULL,
  salary_max DECIMAL(12,2) NULL,
  headcount INT NOT NULL DEFAULT 1,
  description TEXT NOT NULL,
  requirements TEXT NOT NULL,
  responsibilities TEXT NOT NULL,
  skills_required TEXT NOT NULL,
  education_required VARCHAR(50) NOT NULL DEFAULT '',
  experience_years INT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'draft',
  publisher_id BIGINT UNSIGNED NULL,
  published_at DATETIME(6) NULL,
  deadline DATE NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), KEY idx_hrbp_position_status (status), KEY idx_hrbp_position_department (department_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS hrbp_resume_submission (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  position_id BIGINT UNSIGNED NOT NULL,
  candidate_name VARCHAR(100) NOT NULL DEFAULT '',
  candidate_phone VARCHAR(20) NOT NULL DEFAULT '',
  candidate_email VARCHAR(100) NOT NULL DEFAULT '',
  file_type VARCHAR(20) NOT NULL DEFAULT 'pdf',
  file_path VARCHAR(500) NOT NULL DEFAULT '',
  file_name VARCHAR(255) NOT NULL,
  file_size BIGINT NOT NULL DEFAULT 0,
  status VARCHAR(20) NOT NULL DEFAULT 'pending',
  submitter_id BIGINT UNSIGNED NULL,
  submitted_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  analyzed_at DATETIME(6) NULL,
  error_message TEXT NOT NULL,
  PRIMARY KEY (id), KEY idx_hrbp_resume_position (position_id), KEY idx_hrbp_resume_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS hrbp_resume_analysis_report (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  resume_id BIGINT UNSIGNED NOT NULL,
  match_score DECIMAL(5,2) NOT NULL DEFAULT 0,
  match_level VARCHAR(20) NOT NULL DEFAULT 'poor',
  extracted_name VARCHAR(100) NOT NULL DEFAULT '',
  extracted_phone VARCHAR(20) NOT NULL DEFAULT '',
  extracted_email VARCHAR(100) NOT NULL DEFAULT '',
  extracted_education VARCHAR(50) NOT NULL DEFAULT '',
  extracted_experience_years INT NULL,
  extracted_skills TEXT NOT NULL,
  extracted_work_experience TEXT NOT NULL,
  strength_analysis TEXT NOT NULL,
  weakness_analysis TEXT NOT NULL,
  skill_match_detail TEXT NOT NULL,
  experience_match_detail TEXT NOT NULL,
  education_match_detail TEXT NOT NULL,
  comprehensive_evaluation TEXT NOT NULL,
  recommendation TEXT NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), UNIQUE KEY uk_hrbp_report_resume (resume_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS hrbp_candidate_pipeline (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  resume_submission_id BIGINT UNSIGNED NOT NULL,
  position_id BIGINT UNSIGNED NOT NULL,
  current_stage VARCHAR(30) NOT NULL DEFAULT 'resume_received',
  stage_result VARCHAR(20) NOT NULL DEFAULT 'pending',
  hr_reviewer_id BIGINT UNSIGNED NULL,
  hr_comment TEXT NOT NULL,
  hr_reviewed_at DATETIME(6) NULL,
  overall_score DECIMAL(5,2) NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), UNIQUE KEY uk_hrbp_pipeline_resume (resume_submission_id), KEY idx_hrbp_pipeline_stage (current_stage), KEY idx_hrbp_pipeline_active_stage (is_active,current_stage)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS hrbp_pipeline_stage_log (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  pipeline_id BIGINT UNSIGNED NOT NULL,
  stage VARCHAR(30) NOT NULL,
  action VARCHAR(30) NOT NULL,
  operator_id BIGINT UNSIGNED NULL,
  detail TEXT NOT NULL,
  metadata JSON NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), KEY idx_hrbp_log_pipeline (pipeline_id,created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS hrbp_interview_invitation (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  pipeline_id BIGINT UNSIGNED NOT NULL,
  notification_type VARCHAR(20) NOT NULL,
  interview_type VARCHAR(20) NOT NULL,
  interview_time DATETIME(6) NULL,
  interview_location VARCHAR(500) NOT NULL,
  message_content TEXT NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'pending',
  sender_id BIGINT UNSIGNED NULL,
  sent_at DATETIME(6) NULL,
  error_message TEXT NOT NULL,
  external_id VARCHAR(200) NOT NULL DEFAULT '',
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), KEY idx_hrbp_interview_pipeline (pipeline_id,status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS hrbp_recruitment_config (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  stage VARCHAR(50) NOT NULL,
  stage_name VARCHAR(100) NOT NULL,
  exec_mode VARCHAR(10) NOT NULL DEFAULT 'manual',
  sort_order INT NOT NULL DEFAULT 0,
  is_enabled TINYINT(1) NOT NULL DEFAULT 1,
  description TEXT NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), UNIQUE KEY uk_hrbp_config_stage(stage)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS hrbp_online_exam (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  title VARCHAR(200) NOT NULL,
  exam_type VARCHAR(20) NOT NULL DEFAULT 'technical',
  difficulty VARCHAR(10) NOT NULL DEFAULT 'medium',
  description TEXT NOT NULL,
  duration_minutes INT NOT NULL DEFAULT 60,
  passing_score DECIMAL(5,2) NOT NULL DEFAULT 60,
  total_score DECIMAL(5,2) NOT NULL DEFAULT 100,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  creator_id BIGINT UNSIGNED NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), KEY idx_hrbp_exam_active (is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS hrbp_exam_question (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  exam_id BIGINT UNSIGNED NOT NULL,
  question_type VARCHAR(20) NOT NULL,
  content TEXT NOT NULL,
  options JSON NOT NULL,
  correct_answer TEXT NOT NULL,
  score DECIMAL(6,2) NOT NULL DEFAULT 5,
  sort_order INT NOT NULL DEFAULT 0,
  tags JSON NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), KEY idx_hrbp_question_exam (exam_id,sort_order)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS hrbp_candidate_exam (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  pipeline_id BIGINT UNSIGNED NOT NULL,
  exam_id BIGINT UNSIGNED NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'assigned',
  assigned_by_id BIGINT UNSIGNED NULL,
  started_at DATETIME(6) NULL,
  submitted_at DATETIME(6) NULL,
  total_correct INT NULL,
  total_questions INT NULL,
  ai_score DECIMAL(5,2) NULL,
  ai_feedback TEXT NOT NULL,
  hr_score DECIMAL(5,2) NULL,
  hr_feedback TEXT NOT NULL,
  reviewer_id BIGINT UNSIGNED NULL,
  reviewed_at DATETIME(6) NULL,
  exam_link VARCHAR(500) NOT NULL DEFAULT '',
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), UNIQUE KEY uk_hrbp_candidate_exam (pipeline_id,exam_id), KEY idx_hrbp_candidate_exam_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS hrbp_candidate_exam_answer (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  candidate_exam_id BIGINT UNSIGNED NOT NULL,
  question_id BIGINT UNSIGNED NOT NULL,
  answer TEXT NOT NULL,
  is_correct TINYINT(1) NULL,
  ai_score DECIMAL(6,2) NULL,
  ai_comment TEXT NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), UNIQUE KEY uk_hrbp_answer (candidate_exam_id,question_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS hrbp_onboarding_record (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  pipeline_id BIGINT UNSIGNED NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'pending',
  expected_date DATE NULL,
  actual_date DATE NULL,
  offer_letter VARCHAR(500) NOT NULL DEFAULT '',
  salary_offered DECIMAL(12,2) NULL,
  remarks TEXT NOT NULL,
  handler_id BIGINT UNSIGNED NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), UNIQUE KEY uk_hrbp_onboarding_pipeline (pipeline_id), KEY idx_hrbp_onboarding_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS hrbp_recruitment_notification (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  pipeline_id BIGINT UNSIGNED NOT NULL,
  notify_type VARCHAR(20) NOT NULL,
  scene VARCHAR(50) NOT NULL,
  recipient VARCHAR(200) NOT NULL,
  contact_info VARCHAR(200) NOT NULL,
  title VARCHAR(200) NOT NULL DEFAULT '',
  content TEXT NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'pending',
  sender_id BIGINT UNSIGNED NULL,
  sent_at DATETIME(6) NULL,
  error_message TEXT NOT NULL,
  external_id VARCHAR(200) NOT NULL DEFAULT '',
  retry_count INT NOT NULL DEFAULT 0,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), KEY idx_hrbp_notification_pipeline (pipeline_id,created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
