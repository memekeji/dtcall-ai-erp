# hrbp Schema Map

## Django Sources

- `JobPosition`: `apps/hrbp/models.py:9`
- `ResumeSubmission`: `apps/hrbp/models.py:93`
- `ResumeAnalysisReport`: `apps/hrbp/models.py:151`
- `InterviewInvitation`: `apps/hrbp/models.py:212`
- `RecruitmentConfig`: `apps/hrbp/models.py:282`
- `CandidatePipeline`: `apps/hrbp/models.py:314`
- `PipelineStageLog`: `apps/hrbp/models.py:382`
- `OnlineExam`: `apps/hrbp/models.py:425`
- `ExamQuestion`: `apps/hrbp/models.py:477`
- `CandidateExam`: `apps/hrbp/models.py:532`
- `CandidateExamAnswer`: `apps/hrbp/models.py:589`
- `OnboardingRecord`: `apps/hrbp/models.py:621`
- `RecruitmentNotification`: `apps/hrbp/models.py:671`
- `QuestionBankGroup`: `apps/hrbp/models.py:734`
- `ExamAutoGenerationRule`: `apps/hrbp/models.py:790`

## MySQL Target Tables

- [ ] Define table names and primary keys.
- [ ] Preserve legacy IDs where rows already exist.
- [ ] Convert fields using `00-global-mapping-rules.md`.
- [ ] Add indexes and constraints after import order is verified.

## Data Import Order

- [ ] List prerequisite modules.
- [ ] List source tables.
- [ ] List target tables.
- [ ] Document row count parity checks.

## Verification Evidence

- [ ] Schema migration applied to empty MySQL.
- [ ] Data import completed.
- [ ] Row counts match source.
- [ ] API regression passed.
- [ ] React page parity passed.
- [ ] Permission parity passed.
