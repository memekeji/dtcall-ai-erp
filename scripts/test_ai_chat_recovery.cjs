const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {webcrypto} = require('node:crypto');
const source = fs.readFileSync('templates/ai/chat.html', 'utf8');

async function scenario(kind) {
    const rendered = [], calls = [], notices = [];
    const message = {length: 1};
    const context = vm.createContext({
        AbortController, AbortSignal, URLSearchParams, TextDecoder, Uint8Array,
        currentChatId: 7, activeChatStreamController: null, csrfToken: 'test',
        window: {crypto: webcrypto, parent: {postMessage() {}}, location: {origin: 'https://test'}},
        appendAssistantStreamMessage: () => message,
        getStoredPageContext: () => ({}),
        setAssistantStreamMessage: (_, text) => rendered.push(text),
        setAssistantStreamComponents() {}, setAssistantStreamRecognitionMeta() {},
        setAssistantStreamCitations() {}, setAssistantStreamTask: (_, task) => { message.task = task; },
        setAssistantStreamTime() {}, bindRenderedTaskCards() {}, appendRelatedOffer() {},
        scrollMessagesToBottom() {}, loadChats() {},
        layer: {msg: text => notices.push(text)},
        setTimeout: (fn, ms) => { if (ms === 2000) queueMicrotask(fn); return 1; }, clearTimeout() {},
        fetch: async (url, options) => {
            calls.push({url, options});
            if (url === '/ai/chat/stream/') {
                if (kind === 'switch') {
                    context.abortActiveChatStream();
                    context.currentChatId = 8;
                    throw new TypeError('network error');
                }
                if (kind === 'done-then-close-error') {
                    let read = false;
                    return {ok: true, body: {getReader: () => ({
                        read: async () => { assert.equal(read, false); read = true; return {
                            done: false, value: new TextEncoder().encode('event: done\ndata: {"chat_id":7,"ai_message":"completed"}\n\n')}; },
                        cancel: async () => { throw new Error('cancel failed'); }
                    })}};
                }
                return {ok: true, body: {getReader: () => ({read: async () => { throw new TypeError('network error'); }})}};
            }
            assert.match(url, /^\/ai\/chat\/request\/.+\/$/);
            assert.notEqual(options.method, 'POST');
            if (kind === 'pending' && calls.length === 2) {
                return {ok: true, json: async () => ({chat_id: 7, state: 'pending'})};
            }
            return {ok: true, json: async () => ({chat_id: 7, state: 'completed', reply: {
                content: '已恢复日报表单', task: {execution_mode: 'input_form', input_message_id: 42}
            }})};
        },
    });
    vm.runInContext(source.slice(source.indexOf('    function parseSSEFrame('), source.indexOf('    function renderBatchSelection(')), context);
    if (kind === 'sync-failure') context.window.crypto = undefined;
    await context.startChatStream('提交日报');
    if (kind === 'disconnect' || kind === 'pending') {
        assert.equal(rendered.at(-1), '已恢复日报表单');
        assert.equal(message.task.input_message_id, 42);
        assert.equal(calls.length, kind === 'pending' ? 3 : 2);
    } else if (kind === 'switch') {
        assert.deepEqual(notices, []);
        assert.equal(calls.length, 1);
        assert.equal(context.currentChatId, 8);
    } else if (kind === 'done-then-close-error') {
        assert.equal(rendered.at(-1), 'completed');
        assert.deepEqual(notices, []);
        assert.equal(calls.length, 1);
    } else if (kind === 'sync-failure') {
        assert.equal(calls.length, 0);
        assert.equal(notices.length, 1);
    }
    assert.equal(calls.filter(c => c.options.method === 'POST').length, kind === 'sync-failure' ? 0 : 1);
    assert.equal(context.activeChatStreamController, null);
}

function historyRace() {
    const requests = [], rendered = [], notices = [];
    const widget = {html(value) { rendered.push(value); return this; },
        removeClass() { return this; }, addClass() { return this; }, val() { return this; }};
    const jquery = () => widget;
    jquery.ajax = options => requests.push(options);
    const context = vm.createContext({$: jquery, currentChatId: 7, chatLoadSequence: 0,
        chatHistoryLoading: false, activeChatStreamController: null,
        abortActiveChatStream() {}, setHeader() {}, renderMessage: (_, text) => text,
        bindRenderedTaskCards() {}, initializeResultCharts() {}, scrollMessagesToBottom() {},
        sendPendingMessageIfNeeded() {}, draftAttachments: [], renderDraftAttachments() {},
        layer: {msg: text => notices.push(text)},
    });
    vm.runInContext(source.slice(source.indexOf('    function openChat('), source.indexOf('    function createChat(')), context);
    context.openChat(7);
    context.openChat(8);
    context.openChat(7);
    requests[2].success({messages: [{content: 'current'}]});
    requests[0].success({messages: [{content: 'stale'}]});
    requests[1].error();
    assert.equal(rendered.at(-1), 'current');
    assert.equal(context.chatHistoryLoading, false);
    assert.deepEqual(notices, []);
}
(async () => {
    await scenario('disconnect');
    await scenario('pending');
    await scenario('switch');
    await scenario('done-then-close-error');
    await scenario('sync-failure');
    historyRace();
    console.log('Saved reply recovery, no duplicate POST, stale request and completed stream checks passed');
})().catch(error => { console.error(error); process.exitCode = 1; });
