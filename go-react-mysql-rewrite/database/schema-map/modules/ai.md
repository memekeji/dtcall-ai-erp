# ai Schema Map

## Django Sources

- `AIModelConfig`: `apps/ai/models.py:56`
- `AIWorkflow`: `apps/ai/models.py:203`
- `WorkflowNode`: `apps/ai/models.py:248`
- `WorkflowConnection`: `apps/ai/models.py:332`
- `AIWorkflowExecution`: `apps/ai/models.py:377`
- `AIChat`: `apps/ai/models.py:435`
- `AIChatMessage`: `apps/ai/models.py:455`
- `AIKnowledgeBase`: `apps/ai/models.py:486`
- `AIKnowledgeItem`: `apps/ai/models.py:534`
- `AIKnowledgeVector`: `apps/ai/models.py:647`
- `AIKnowledgeDocumentVersion`: `apps/ai/models.py:668`
- `AIKnowledgeChunk`: `apps/ai/models.py:698`
- `AIKnowledgeIndexJob`: `apps/ai/models.py:724`
- `AISalesStrategy`: `apps/ai/models.py:759`
- `AIIntentRecognition`: `apps/ai/models.py:789`
- `AIEmotionAnalysis`: `apps/ai/models.py:836`
- `AIComplianceRule`: `apps/ai/models.py:868`
- `AIActionTrigger`: `apps/ai/models.py:905`
- `AILog`: `apps/ai/models.py:937`
- `AIIntentRecognitionLog`: `apps/ai/models.py:974`
- `AIFeedback`: `apps/ai/models.py:1022`
- `AIBatchTest`: `apps/ai/models.py:1077`
- `AIBatchTestVariant`: `apps/ai/models.py:1115`
- `AIBatchTestResult`: `apps/ai/models.py:1147`
- `WorkflowVariable`: `apps/ai/models.py:1180`
- `WorkflowNodeType`: `apps/ai/models.py:1216`
- `NodeExecution`: `apps/ai/models.py:1251`
- `WorkflowDataAccessConfig`: `apps/ai/models.py:1300`
- `AITask`: `apps/ai/models.py:1345`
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
