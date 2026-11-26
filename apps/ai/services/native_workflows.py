"""Explicit recruitment, acquisition and marketing native contracts."""

from apps.hrbp import forms as hr_forms
from apps.hrbp.models import CandidatePipeline, OnboardingRecord
from django import forms
from apps.ai.services.mcp_finance import form_schema


def workflow_form_schema(form_class, update=False):
    schema = form_schema(form_class, update=update)
    for name, field in form_class.base_fields.items():
        if isinstance(field, forms.ModelMultipleChoiceField):
            schema['properties'][name] = {'type': 'array', 'items': {'type': 'integer', 'minimum': 1}, 'maxItems': 100}
        elif isinstance(field, forms.JSONField):
            schema['properties'][name] = {'type': ['object', 'array', 'string', 'null']}
    return schema


def obj(properties=None, required=()):
    return {'type': 'object', 'properties': properties or {}, 'required': list(required), 'additionalProperties': False}


ID = {'type': 'integer', 'minimum': 1}
TEXT = {'type': 'string', 'maxLength': 4000}
PAGE = {'page': ID, 'search': TEXT, 'status': TEXT}
OPERATIONS = {}


def register(name, route, permission, *, schema=None, path=None, method='POST', target=None, **extra):
    OPERATIONS[name] = {'name': name, 'label': extra.pop('label', name), 'route': route,
                        'permission': permission, 'method': method, 'read': method == 'GET',
                        'schema': schema or obj(), 'params': obj({path: ID}, [path]) if path else obj(),
                        'encoding': 'form', **extra}
    if target:
        OPERATIONS[name]['target'] = ('hrbp', target, path)


for kind, model, form, create_route, edit_route, key, result_id in [
    ('position', 'JobPosition', hr_forms.JobPositionForm, 'position_create', 'position_update', 'pk', 'position_id'),
    ('exam', 'OnlineExam', hr_forms.OnlineExamForm, 'exam_create', 'exam_edit', 'exam_id', 'exam_id'),
    ('question_bank', 'QuestionBankGroup', hr_forms.QuestionBankGroupForm, 'question_bank_create', 'question_bank_edit', 'group_id', 'group_id'),
    ('auto_rule', 'ExamAutoGenerationRule', hr_forms.ExamAutoGenerationRuleForm, 'auto_rule_create', 'auto_rule_edit', 'rule_id', 'rule_id'),
]:
    for operation, route, target in [('create', create_route, None), ('update', edit_route, model)]:
        register(f'hrbp.{kind}_{operation}', f'hrbp:{route}', f'hrbp.{"add" if operation == "create" else "change"}_{model.lower()}',
                 schema=workflow_form_schema(form, update=operation == 'update'), form_class=form,
                 path=key if target else None, target=target, label=f'{"新增" if operation == "create" else "编辑"}{form._meta.model._meta.verbose_name}')
    OPERATIONS[f'hrbp.{kind}_create'].update(target_model=f'hrbp.{model}', result_id=result_id)


for name, route, model, key, fields, path in [
    ('position_list', 'position_list', 'JobPosition', 'positions', ['id', 'title', 'department_id', 'status', 'description', 'requirements', 'headcount'], None),
    ('position_detail', 'position_detail', 'JobPosition', 'position', ['id', 'title', 'department_id', 'status', 'description', 'requirements', 'responsibilities', 'headcount'], 'pk'),
    ('resume_list', 'resume_list', 'ResumeSubmission', 'resumes', ['id', 'position_id', 'candidate_name', 'status'], 'position_id'),
    ('screening_list', 'screening_list', 'CandidatePipeline', 'pipelines', ['id', 'resume_submission_id', 'current_stage', 'stage_result', 'hr_comment', 'is_active'], None),
    ('pipeline_detail', 'pipeline_detail', 'CandidatePipeline', 'pipeline', ['id', 'resume_submission_id', 'current_stage', 'stage_result', 'hr_comment', 'is_active'], 'pk'),
    ('interview_list', 'interview_list', 'CandidatePipeline', 'pipelines', ['id', 'resume_submission_id', 'current_stage', 'stage_result'], None),
    ('exam_list', 'exam_list', 'OnlineExam', 'exams', ['id', 'title', 'description', 'duration_minutes', 'passing_score', 'is_active'], None),
    ('exam_detail', 'exam_detail', 'OnlineExam', 'exam', ['id', 'title', 'description', 'duration_minutes', 'passing_score', 'is_active'], 'pk'),
    ('question_bank_list', 'question_bank_list', 'QuestionBankGroup', 'groups', ['id', 'name', 'description', 'difficulty', 'is_active'], None),
    ('question_bank_detail', 'question_bank_detail', 'QuestionBankGroup', 'group', ['id', 'name', 'description', 'difficulty', 'is_active'], 'pk'),
    ('auto_rule_list', 'auto_rule_list', 'ExamAutoGenerationRule', 'rules', ['id', 'name', 'description', 'status'], None),
]:
    register('hrbp.' + name, 'hrbp:' + route, 'hrbp.view_' + model.lower(), method='GET', path=path,
             schema=obj(PAGE), read_context={'key': key, 'fields': fields}, label=str(name))

register('hrbp.resume_retry', 'hrbp:resume_retry', 'hrbp.change_resumesubmission', path='pk', target='ResumeSubmission', external=True, label='重新分析简历')
register('hrbp.screening_approve', 'hrbp:approve_candidate', 'hrbp.change_candidatepipeline', path='pipeline_id', target='CandidatePipeline',
         schema=obj({'comment': TEXT, 'auto_notify': {'type': 'string', 'enum': ['true', 'false']}}), external=True, label='通过候选人筛选')
register('hrbp.screening_reject', 'hrbp:reject_candidate', 'hrbp.change_candidatepipeline', path='pipeline_id', target='CandidatePipeline', schema=obj({'comment': TEXT}), label='驳回候选人筛选')
register('hrbp.pipeline_advance', 'hrbp:advance_stage', 'hrbp.change_candidatepipeline', path='pipeline_id', target='CandidatePipeline',
         schema=obj({'target_stage': {'type': 'string', 'enum': [value for value, _ in CandidatePipeline.STAGE_CHOICES]}}), external=True, label='推进候选人流程')
question_fields = {'question_type': {'type': 'string', 'enum': ['single', 'multiple', 'judge', 'essay']},
                   'content': TEXT, 'correct_answer': TEXT, 'score': {'type': 'number', 'minimum': 0}, 'sort_order': {'type': 'integer'}}
register('hrbp.question_create', 'hrbp:question_create', 'hrbp.add_examquestion', schema=obj({'exam_id': ID, **question_fields}, ['exam_id', 'content']), label='新增考核题目')
OPERATIONS['hrbp.question_create'].update(target_model='hrbp.ExamQuestion', result_id='id')
register('hrbp.question_update', 'hrbp:question_update', 'hrbp.change_examquestion', path='question_id', target='ExamQuestion', schema=obj(question_fields), label='编辑考核题目')
register('hrbp.question_delete', 'hrbp:question_delete', 'hrbp.delete_examquestion', path='question_id', target='ExamQuestion', label='删除考核题目')
register('hrbp.onboarding_list', 'hrbp:onboarding_list', 'hrbp.view_onboardingrecord', method='GET', schema=obj(PAGE),
         read_context={'key': 'records', 'fields': ['id', 'pipeline_id', 'expected_date', 'actual_date', 'salary_offered', 'status', 'remarks']}, label='查询入职记录')
onboarding_schema = workflow_form_schema(hr_forms.OnboardingForm, update=True)
onboarding_schema['properties'].update({'send_notice': {'type': 'string', 'enum': ['on', 'off']}, 'mark_completed': {'type': 'string', 'enum': ['on', 'off']}})
register('hrbp.onboarding_manage', 'hrbp:onboarding_manage', 'hrbp.change_onboardingrecord', path='pipeline_id', target='CandidatePipeline',
         schema=onboarding_schema, form_class=hr_forms.OnboardingForm,
         form_instance=lambda user, arguments: OnboardingRecord.objects.filter(pipeline_id=arguments['path']['pipeline_id']).first(),
         external=True, label='办理入职')
register('hrbp.exam_results', 'hrbp:exam_results', 'hrbp.view_candidateexam', method='GET', path='exam_id',
         schema=obj({'page': ID, 'status': TEXT}), read_context={'key': 'results', 'fields': [
             'id', 'pipeline_id', 'exam_id', 'status', 'ai_score', 'ai_feedback', 'hr_score', 'hr_feedback']}, label='查询考核结果')
register('hrbp.exam_review', 'hrbp:exam_review', 'hrbp.change_candidateexam', path='candidate_exam_id', target='CandidateExam',
         schema=obj({'action': {'type': 'string', 'enum': ['pass', 'fail', 'adjust']},
                     'hr_score': {'type': 'number', 'minimum': 0, 'maximum': 100}, 'hr_feedback': TEXT}, ['action']),
         external=True, label='审核候选人考核结果')
register('hrbp.send_notification', 'hrbp:send_notification', 'hrbp.add_recruitmentnotification', path='pipeline_id', target='CandidatePipeline',
         schema=obj({'scene': {'type': 'string', 'enum': ['interview_invite', 'exam_invite', 'offer_notice', 'onboarding_notice']},
                     'exam_link': {'type': 'string', 'maxLength': 500}}, ['scene']), external=True, label='发送招聘通知')
register('hrbp.stage_config', 'hrbp:api_config', 'hrbp.view_recruitmentconfig', method='GET', label='查询招聘流程配置')
register('hrbp.auto_generate_preview', 'hrbp:auto_generate_preview', 'hrbp.view_examautogenerationrule', method='GET', path='rule_id', label='预览自动组卷')
register('hrbp.auto_generate_execute', 'hrbp:auto_generate_execute', 'hrbp.add_onlineexam', path='rule_id', target='ExamAutoGenerationRule',
         schema=obj({'title': {'type': 'string', 'maxLength': 200}}), label='执行自动组卷')
register('hrbp.question_bank_add_question', 'hrbp:question_bank_add_question', 'hrbp.add_examquestion', path='group_id', target='QuestionBankGroup',
         schema=workflow_form_schema(hr_forms.ExamQuestionForm), label='向题库添加题目')
for kind, route, model, key in [('question_bank', 'question_bank_delete', 'QuestionBankGroup', 'group_id')]:
    register('hrbp.' + kind + '_delete', 'hrbp:' + route, 'hrbp.delete_' + model.lower(), path=key, target=model, label='删除题库分组')

register('spider.task_list', 'spider:task_list_data', 'spider.view_acquisitiontask', method='GET', schema=obj({'page': ID, 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100}, 'search': TEXT}), label='查询采集任务')
register('spider.task_create', 'spider:task_create', 'spider.add_acquisitiontask', schema=obj({'target_description': {'type': 'string', 'minLength': 2, 'maxLength': 2000}, 'target_count': {'type': 'integer', 'minimum': 1, 'maximum': 1000}}, ['target_description', 'target_count']), external=True, label='创建采集任务')
OPERATIONS['spider.task_create'].update(target_model='spider.AcquisitionTask', result_id='data.id')
register('spider.task_status', 'spider:task_status', 'spider.view_acquisitiontask', method='GET', path='pk', label='查询采集任务详情')
for action in ['cancel', 'retry']:
    register('spider.task_' + action, 'spider:task_' + action, 'spider.change_acquisitiontask', path='pk', label='取消采集任务' if action == 'cancel' else '重试采集任务',
             external=True)
    OPERATIONS['spider.task_' + action]['target'] = ('spider', 'AcquisitionTask', 'pk')

for name, route, permission in [('dashboard', 'dashboard_data', 'view_marketingcampaign'), ('credentials', 'credential_list', 'view_channelcredential'), ('campaigns', 'campaign_list', 'view_marketingcampaign')]:
    register('marketing.' + name, 'marketing:' + route, 'marketing.' + permission, method='GET', label='营销' + name)
register('marketing.campaign_action', 'marketing:campaign_action', 'marketing.change_marketingcampaign', path='pk',
         schema=obj({'action': {'type': 'string', 'enum': ['validate', 'approve', 'start', 'pause', 'cancel']}}, ['action']), encoding='json', external=True, label='执行营销活动操作')
OPERATIONS['marketing.campaign_action']['target'] = ('marketing', 'MarketingCampaign', 'pk')

from apps.marketing.forms import MarketingCampaignForm, JourneyStepForm

campaign_schema = workflow_form_schema(MarketingCampaignForm)
# These defaults are supplied by the same native form and controller.
campaign_schema['required'] = [key for key in campaign_schema['required'] if key not in {'budget_amount', 'timezone_name'}]
step_schema = workflow_form_schema(JourneyStepForm)
step_schema['required'] = [key for key in step_schema['required'] if key not in {'delay_minutes', 'failure_policy', 'max_attempts', 'is_active'}]
campaign_schema['properties']['steps'] = {'type': 'array', 'items': step_schema, 'minItems': 1, 'maxItems': 100}
campaign_schema['required'].append('steps')
register('marketing.campaign_create', 'marketing:campaign_list', 'marketing.add_marketingcampaign', schema=campaign_schema,
         encoding='json', label='创建营销活动及旅程')
OPERATIONS['marketing.campaign_create'].update(target_model='marketing.MarketingCampaign', result_id='data.id')
for action, label in [('validate', '验证渠道配置'), ('test_send', '发送渠道测试消息')]:
    register('marketing.credential_' + action, 'marketing:credential_' + action, 'marketing.change_channelcredential', path='pk',
             schema=obj({'recipient': {'type': 'string', 'minLength': 1, 'maxLength': 320}, 'subject': TEXT, 'text_body': TEXT}, ['recipient']) if action == 'test_send' else obj(),
             encoding='json', external=True, label=label)
    OPERATIONS['marketing.credential_' + action]['target'] = ('marketing', 'ChannelCredential', 'pk')
