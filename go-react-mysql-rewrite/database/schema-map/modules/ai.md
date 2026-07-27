# ai Schema Map

## Django Sources

- `AIModelConfig`: `apps/ai/models.py:56`
- `AIWorkflow`: `apps/ai/models.py:196`
- `WorkflowNode`: `apps/ai/models.py:241`
- `WorkflowConnection`: `apps/ai/models.py:325`
- `AIWorkflowExecution`: `apps/ai/models.py:370`
- `AIChat`: `apps/ai/models.py:419`
- `AIChatMessage`: `apps/ai/models.py:439`
- `AIKnowledgeBase`: `apps/ai/models.py:470`
- `AIKnowledgeItem`: `apps/ai/models.py:501`
- `AIKnowledgeVector`: `apps/ai/models.py:610`
- `AISalesStrategy`: `apps/ai/models.py:631`
- `AIIntentRecognition`: `apps/ai/models.py:661`
- `AIEmotionAnalysis`: `apps/ai/models.py:708`
- `AIComplianceRule`: `apps/ai/models.py:740`
- `AIActionTrigger`: `apps/ai/models.py:777`
- `AILog`: `apps/ai/models.py:809`
- `AIIntentRecognitionLog`: `apps/ai/models.py:846`
- `AIFeedback`: `apps/ai/models.py:894`
- `AIBatchTest`: `apps/ai/models.py:949`
- `AIBatchTestVariant`: `apps/ai/models.py:987`
- `AIBatchTestResult`: `apps/ai/models.py:1019`
- `WorkflowVariable`: `apps/ai/models.py:1052`
- `WorkflowNodeType`: `apps/ai/models.py:1088`
- `NodeExecution`: `apps/ai/models.py:1123`
- `WorkflowDataAccessConfig`: `apps/ai/models.py:1172`
- `AITask`: `apps/ai/models.py:1217`
- `WorkflowPermission`: `apps/ai/models_enhanced.py:11`
- `AIWorkflowAuditLog`: `apps/ai/models_enhanced.py:44`
- `WorkflowTemplate`: `apps/ai/models_enhanced.py:100`
- `WorkflowSchedule`: `apps/ai/models_enhanced.py:140`
- `WorkflowVersion`: `apps/ai/models_enhanced.py:202`
- `WorkflowWebhook`: `apps/ai/models_enhanced.py:234`
- `AIOperation`: `apps/ai/models_operation.py:3`
- `AIOperationChangeSet`: `apps/ai/models_operation.py:84`
- `AIOperationConfirmation`: `apps/ai/models_operation.py:119`
- `AIOperationRollback`: `apps/ai/models_operation.py:149`
- `WorkflowInteraction`: `apps/ai/models_workflow_interaction.py:12`
- `WorkflowInteractionTemplate`: `apps/ai/models_workflow_interaction.py:157`
- `NodeInputForm`: `apps/ai/models_workflow_interaction.py:212`
- `WorkflowCheckpoint`: `apps/ai/models_workflow_interaction.py:317`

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
