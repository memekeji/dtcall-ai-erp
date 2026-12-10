(function () {
    'use strict';
    const bootstrap = document.getElementById('business-agent-bootstrap');
    if (!bootstrap) return;
    const state = JSON.parse(bootstrap.textContent);
    const endpoint = '/ai/business-agent/';
    const form = document.getElementById('businessAgentForm');
    const results = document.getElementById('agentResults');
    const progress = document.getElementById('agentProgress');
    const enabled = document.getElementById('agentEnabled');
    const objective = document.getElementById('agentObjective');
    const run = document.getElementById('runBusinessAgent');
    const stop = document.getElementById('stopBusinessAgent');
    let stopped = false;
    const csrf = document.querySelector('[name=csrfmiddlewaretoken]').value;
    document.getElementById('agentName').textContent = state.name;
    enabled.checked = state.config.enabled;
    objective.value = state.config.objective;

    function element(tag, text, className) {
        const node = document.createElement(tag);
        if (text !== undefined) node.textContent = String(text);
        if (className) node.className = className;
        return node;
    }
    async function api(values) {
        const response = await fetch(endpoint, {method: 'POST', credentials: 'same-origin',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf, 'X-Requested-With': 'XMLHttpRequest'},
            body: JSON.stringify(Object.assign({agent_id: state.agent_id}, values))});
        const payload = await response.json().catch(() => null);
        if (!response.ok || !payload || !payload.success) throw new Error(payload && (payload.message || payload.data && payload.data.message) || '请求失败（HTTP ' + response.status + '），请稍后重试');
        return payload.data;
    }
    function paramsFromForm() {
        return Object.fromEntries(Array.from(new FormData(form).entries()).filter(item => item[1] !== ''));
    }
    function objectLabel(params) {
        const field = state.fields.find(item => item.name === state.parameter);
        const value = params && params[state.parameter];
        const option = field && (field.options || []).find(item => String(item.value) === String(value));
        return option ? option.label : value ? '业务记录 #' + value : state.name;
    }
    for (const field of state.fields) {
        const wrapper = element('div');
        const label = element('label', field.label);
        label.htmlFor = 'business-field-' + field.name;
        let input;
        if (field.type === 'select') {
            input = element('select', undefined, 'layui-input');
            input.appendChild(new Option('请选择' + field.label, ''));
            for (const option of field.options || []) input.appendChild(new Option(option.label, option.value));
            if (field.name === state.parameter && state.ids.length === 1 && !Array.from(input.options).some(item => item.value === String(state.ids[0]))) {
                input.appendChild(new Option('已选记录 #' + state.ids[0], state.ids[0]));
            }
        } else {
            input = element('input', undefined, 'layui-input');
            input.type = field.type === 'number' ? 'number' : field.type === 'date' ? 'date' : 'text';
        }
        input.id = label.htmlFor;
        input.name = field.name;
        input.required = !!field.required;
        if (field.name === state.parameter && state.ids.length) {
            input.value = state.ids[0];
            input.disabled = true;
            input.required = false;
            wrapper.appendChild(element('p', '已从业务页面选中 ' + state.ids.length + ' 条记录，将逐条分析。'));
        }
        wrapper.append(label, input);
        document.getElementById('agentFields').appendChild(wrapper);
    }
    async function saveConfig() {
        await api({mode: 'config', config: {enabled: enabled.checked, objective: objective.value.trim()}});
    }
    document.getElementById('saveAgentConfig').addEventListener('click', async function () {
        this.disabled = true;
        const status = document.getElementById('configStatus');
        try { await saveConfig(); status.textContent = '配置已保存'; }
        catch (error) { status.textContent = error.message; }
        finally { this.disabled = false; }
    });
    function renderResult(data, params, historical) {
        document.getElementById('agentEmpty').hidden = true;
        const row = element('article', undefined, 'agent-result');
        row.append(element('h3', objectLabel(params) + (historical ? ' · 历史分析' : '')),
            element('p', data.summary), element('p', '分析记录 #' + data.task_id + ' · 风险等级：' + ({low: '低', medium: '中', high: '高', unknown: '待判断'}[data.risk_level] || '待判断')));
        if (data.evidence) {
            const details = element('details');
            details.appendChild(element('summary', '分析依据'));
            details.appendChild(element('p', data.evidence.coverage || ''));
            const labels = {followups: '客户跟进', orders: '客户订单', tasks: '业务任务', workhours: '工时', bom_materials: '物料清单', inventory: '库存'};
            for (const [key, section] of Object.entries(data.evidence.sections || {})) {
                const count = Array.isArray(section) ? section.length : section.total;
                details.appendChild(element('p', (labels[key] || key) + '：' + (count === undefined ? '已读取权限范围内数据' : count + ' 条')));
            }
            row.appendChild(details);
        }
        if ((data.risk_points || []).length) {
            const list = element('ul');
            data.risk_points.forEach(text => list.appendChild(element('li', text)));
            row.appendChild(list);
        }
        const suggestions = element('ul');
        (data.suggestions || []).forEach(text => suggestions.appendChild(element('li', text)));
        row.appendChild(suggestions);
        for (const [index, action] of (data.next_actions || []).entries()) {
            const definition = (state.actions || {})[action.action_id] || {};
            const button = element('button', definition.label || action.params.title || '预览建议动作', 'layui-btn layui-btn-sm layui-btn-primary');
            button.type = 'button';
            if ((data.executed_actions || []).includes(index)) {
                button.textContent = '已执行，可在业务页面查看';
                button.disabled = true;
            }
            let pending = null;
            let confirming = false;
            button.addEventListener('click', async function () {
                button.disabled = true;
                try {
                    pending = await api({mode: 'preview', task_id: data.task_id, action_index: index});
                    const preview = element('div');
                    preview.className = 'business-agent-preview';
                    preview.style.padding = '20px';
                    preview.appendChild(element('p', '确认以下内容后写入业务数据。'));
                    (pending.preview_change_set || []).forEach(change => {
                        const values = change.after_snapshot || {};
                        const before = change.before_snapshot || {};
                        const labels = {title: '标题', description: '任务说明', customer_id: '客户编号', due_at: '截止时间',
                            owner_id: '负责人编号', created_by_id: '创建人编号'};
                        Object.values(state.actions || {}).forEach(item => (item.fields || []).forEach(field => { labels[field.name] = field.label; }));
                        const keys = change.changed_fields || Object.keys(values);
                        const lines = keys.map(key => (labels[key] || key) + '：' +
                            (Object.hasOwn(before, key) ? JSON.stringify(before[key]) + ' → ' : '') +
                            (values[key] === null || values[key] === undefined ? '未设置' : String(values[key])));
                        preview.appendChild(element('pre', lines.join('\n'), 'agent-preview'));
                    });
                    document.body.appendChild(preview);
                    layui.layer.open({type: 1, title: '确认业务操作', area: [window.innerWidth < 640 ? '96%' : '620px', 'auto'],
                        content: layui.$(preview), btn: ['确认执行', '取消'], yes: async function (layerIndex) {
                            if (confirming) return;
                            confirming = true;
                            layui.layer.close(layerIndex);
                            try {
                                await api({mode: 'confirm', operation_id: pending.operation.id, token: pending.operation.token});
                                button.textContent = '已执行，可在业务页面查看';
                                button.disabled = true;
                            } catch (error) {
                                row.appendChild(element('p', error.message, 'agent-error'));
                                button.disabled = false;
                            } finally { confirming = false; }
                        }, end: function () {
                            preview.remove();
                            if (!confirming && !button.textContent.startsWith('已执行')) button.disabled = false;
                        }});
                } catch (error) { row.appendChild(element('p', error.message, 'agent-error')); button.disabled = false; }
            });
            row.appendChild(button);
        }
        if (state.business_page && state.business_page.allowed) {
            const link = element('a', '查看' + state.business_page.label, 'layui-btn layui-btn-sm layui-btn-primary');
            link.href = state.business_page.url;
            row.appendChild(link);
        }
        results.prepend(row);
    }
    for (const item of (state.history || []).slice().reverse()) renderResult(item.result, item.params, true);
    stop.addEventListener('click', () => { stopped = true; stop.disabled = true; progress.textContent = '当前分析完成后停止，已完成结果保留'; });
    form.addEventListener('submit', async function (event) {
        event.preventDefault();
        if (!enabled.checked) { progress.textContent = '请先启用该智能体'; return; }
        run.disabled = true;
        stop.hidden = false;
        stop.disabled = false;
        stopped = false;
        const base = paramsFromForm();
        const jobs = state.ids.length && state.parameter ? state.ids.map(id => Object.assign({}, base, {[state.parameter]: id})) : [base];
        let completed = 0, failed = 0;
        try {
            await saveConfig();
            for (const params of jobs) {
                if (stopped) break;
                progress.textContent = '正在分析 ' + (completed + failed + 1) + ' / ' + jobs.length;
                try {
                    const payload = await api({mode: 'analyze', params: params});
                    renderResult(payload.data, params, false);
                    completed += 1;
                } catch (error) {
                    failed += 1;
                    document.getElementById('agentEmpty').hidden = true;
                    const row = element('article', undefined, 'agent-result');
                    row.append(element('h3', objectLabel(params)), element('p', error.message, 'agent-error'));
                    results.prepend(row);
                }
            }
            progress.textContent = '成功 ' + completed + ' 条，失败 ' + failed + ' 条，未开始 ' + (jobs.length - completed - failed) + ' 条';
        } catch (error) { progress.textContent = error.message; }
        finally { run.disabled = false; stop.hidden = true; }
    });
})();
