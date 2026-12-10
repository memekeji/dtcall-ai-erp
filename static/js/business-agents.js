(function () {
    'use strict';
    if (window.dtcallBusinessAgentsLoaded) return;
    const path = window.location.pathname.replace(/^\/adm(?=\/)/, '');
    if (new URLSearchParams(window.location.search).has('__dtcall_popup') && !document.querySelector('[data-business-agent-id], [data-business-agent-table]')) return;
    if (path.startsWith('/ai/')) return;
    const entries = [
        [/^\/customer\/(?:list\/|detail\/\d+\/)?$/, 'customer_followup_agent'],
        [/^\/customer\/orders?\//, 'order_fulfillment_agent'],
        [/^\/project\/(?:list\/|detail\/\d+\/)?$/, 'project_risk_agent'],
        [/^\/production\/(?:task\/plan|plan)\//, 'production_dispatch_agent'],
        [/^\/inventory\/(?:inventory|alert)\//, 'inventory_health_agent'],
        [/^\/contract\/(?:list\/|datalist\/|sales\/|purchase\/|detail\/\d+\/)?$/, 'contract_review_agent'],
        [/^\/finance\/(?:index|dashboard|expense|payment|income|receivable|payable)?\/?$/, 'finance_ops_agent'],
        [/^\/approval\/(?:pending|my|record)\//, 'approval_workbench_agent'],
        [/^\/(?:user\/department|system\/department|department|position)\//, 'workforce_planning_agent'],
        [/^\/(?:oa\/meeting|work\/meeting|system\/admin_office\/(?:meeting_room|meeting_reservation))\//, 'meeting_coordination_agent'],
        [/^\/(?:oa\/document|work\/document|system\/admin_office\/document)\//, 'document_flow_agent'],
        [/^\/(?:message|system\/admin_office\/notice|oa\/notice|work\/notice)\//, 'admin_communication_agent'],
        [/^\/disk\/(?:home|personal|file|folder)?\/?$/, 'disk_collaboration_agent'],
        [/^\/personal\//, 'personal_execution_agent'],
        [/^\/user\/employee\/(?:list\/)?$/, 'employee_masterdata_agent']
    ];
    const explicit = document.currentScript && document.currentScript.dataset.agentId;
    const agent = explicit ? [null, explicit] : entries.find(item => item[0].test(path));
    if (!agent) return;
    window.dtcallBusinessAgentsLoaded = true;
    window.openBusinessAgent = function (agentId, ids) {
        const values = Array.from(new Set(ids || []));
        if (values.length > 20) { layui.layer.msg('每次最多选择20条记录，请分批处理'); return; }
        const url = '/ai/business-agent/?agent_id=' + encodeURIComponent(agentId) + (values.length ? '&ids=' + values.join(',') : '');
        layui.layer.open({type: 2, title: '业务智能体', area: [window.innerWidth < 768 ? '100%' : '80%', '100%'],
            offset: 'r', anim: 2, shadeClose: false, content: url});
    };
    fetch('/ai/business-agent/?mode=entry&agent_id=' + encodeURIComponent(agent[1]), {credentials: 'same-origin',
        headers: {'X-Requested-With': 'XMLHttpRequest'}}).then(response => response.ok ? response.json() : null).then(payload => {
        if (!payload || !payload.success) return;
        document.body.classList.add('business-agent-authorized');
        document.querySelectorAll('[data-customer-agent]').forEach(node => { node.hidden = false; });
        const container = document.querySelector('[data-business-agent-toolbar], .button-group .layui-btn-group, .toolbar, .toolbar-container, .layui-card-header, .department-toolbar-controls, .production-actions, .page-header, .head, .layui-card-body, main, .layui-fluid, .content-box');
        if (!container || document.getElementById('businessAgentEntry')) return;
        const button = document.createElement('button');
        button.type = 'button'; button.id = 'businessAgentEntry';
        button.className = 'layui-btn layui-btn-sm layui-btn-primary';
        button.textContent = payload.data.name;
        const current = path.match(/\/(?:detail|view)\/(\d+)\/$/);
        const currentIds = current && ['customer_followup_agent', 'project_risk_agent', 'contract_review_agent', 'production_dispatch_agent'].includes(agent[1]) ? [current[1]] : [];
        button.addEventListener('click', () => window.openBusinessAgent(agent[1], currentIds));
        container.prepend(button);
        const table = document.querySelector('[data-business-agent-table]');
        if (table) {
            const selected = document.createElement('button');
            selected.type = 'button';
            selected.className = button.className;
            selected.textContent = '分析选中记录';
            selected.addEventListener('click', function () {
                const rows = layui.table.checkStatus(table.id).data || [];
                const field = table.dataset.businessAgentIdField || 'id';
                const ids = rows.map(item => item[field]).filter(value => value !== null && value !== undefined);
                if (!ids.length) { layui.layer.msg('请先选择业务记录'); return; }
                window.openBusinessAgent(agent[1], ids);
            });
            container.appendChild(selected);
        }
        if (agent[1] === 'disk_collaboration_agent') {
            const selected = document.createElement('button');
            selected.type = 'button'; selected.className = button.className; selected.textContent = '分析选中文件';
            selected.addEventListener('click', function () {
                const ids = Array.from(document.querySelectorAll('input[data-file-id]:checked')).map(input => input.dataset.fileId);
                if (!ids.length) { layui.layer.msg('请先选择文件'); return; }
                window.openBusinessAgent(agent[1], ids);
            });
            container.appendChild(selected);
        }
        document.querySelectorAll('[data-business-agent-id]').forEach(node => {
            node.hidden = false;
            node.addEventListener('click', event => { event.stopPropagation(); window.openBusinessAgent(agent[1], [node.dataset.businessAgentId]); });
        });
    }).catch(() => { /* Entry discovery never interrupts the business page. */ });
})();
