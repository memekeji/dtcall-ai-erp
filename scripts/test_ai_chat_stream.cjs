const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('templates/ai/chat.html', 'utf8');
const start = source.indexOf('    function parseSSEFrame(');
const end = source.indexOf('    function abortActiveChatStream(', start);
const context = vm.createContext({});
vm.runInContext(source.slice(start, end), context);
let events = [];
let rest = context.consumeSSEBuffer('event: done\ndata: {"message":"ok"}', frame => events.push(frame));
assert.equal(events.length, 0);
rest = context.consumeSSEBuffer(rest, frame => events.push(frame), true);
assert.equal(rest, '');
assert.equal(events[0].event, 'done');
assert.equal(events[0].data.message, 'ok');
events = [];
rest = context.consumeSSEBuffer('event: chunk\r\ndata: {"content":"first"}\r\n\r\nevent: done\ndata: ', frame => events.push(frame));
assert.equal(events.length, 1);
context.consumeSSEBuffer(rest + '{"message":"finished"}\n\n', frame => events.push(frame));
assert.equal(events.length, 2);
assert.equal(events[1].data.message, 'finished');
console.log('SSE end-of-stream and split-frame checks passed');
const batchStart = source.indexOf('    function renderBatchSelection(');
const batchEnd = source.indexOf('    function syncBatchSelection(', batchStart);
context.escapeHtml = value => String(value).replace(/[<>&"]/g, char => ({'<':'&lt;','>':'&gt;','&':'&amp;','"':'&quot;'}[char]));
context.formatResultValue = value => value === undefined ? '-' : String(value);
context.isFinishedDialogTask = task => task.execution_status === 'executed';
vm.runInContext(source.slice(batchStart, batchEnd), context);
const task = {batch_items: [{key: '1', record: '<script>alert(1)</script>', action: 'update',
    previews: [{rows: [{field: 'title', before: 'before', after: 'after'}]}]},
    {key:'2', record:'second', action:'update', previews:[]}]};
const html = context.renderBatchSelection(task);
assert.equal((html.match(/class="ai-batch-row"/g) || []).length, 2);
assert.ok(html.includes('ai-batch-all'));
assert.ok(html.includes('&lt;script&gt;'));
assert.ok(!html.includes('<script>'));
assert.ok(!html.includes(' checked'));
task.execution_status = 'executed';
task.selected_keys = ['1'];
const completed = context.renderBatchSelection(task);
assert.ok(!completed.includes('type="checkbox"'));
assert.ok(completed.includes('已执行'));
assert.ok(completed.includes('未选'));
console.log('Batch selection rendering, escaping and completed state checks passed');
const formStart = source.indexOf('    function renderInputForm(');
const formEnd = source.indexOf('    function submitInputForm(', formStart);
vm.runInContext(source.slice(formStart, formEnd), context);
const form = context.renderInputForm({input_message_id: 7, submit_label: '提交并继续', input_values: {amount: 125}, input_fields: {
    customer_id: {type: 'integer', description: '客户', lookup: 'customer'},
    order_date: {type: 'string', format: 'date', description: '日期'},
    start_time: {type: 'string', format: 'time', widget: 'time', description: '开始时间'},
    notes: {type: 'string', widget: 'textarea', description: '补充说明', required: false, placeholder: '可以留空'},
    status: {type: 'string', enum: ['pending', 'confirmed'], enumNames: ['待处理', '已确认'], description: '状态'}
}});
assert.ok(form.includes('搜索客户名称'));
assert.ok(form.includes('type="date"'));
assert.ok(form.includes('type="time"'));
assert.ok(form.includes('待处理'));
assert.ok(form.includes('125'));
assert.ok(form.includes('提交并继续'));
assert.ok(form.includes('textarea'));
assert.ok(form.includes('可以留空'));
assert.ok(form.includes('补充说明'));
assert.ok(!form.includes('type="checkbox"'));
console.log('Schema-driven collection form rendering checks passed');
