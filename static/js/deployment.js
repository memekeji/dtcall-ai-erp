(() => {
    const options = document.getElementById('deployment-options');
    if (!options || window.top !== window && document.getElementById('deployment-consent')) return;
    const statusURL = options.dataset.statusUrl;
    const csrf = options.elements.csrfmiddlewaretoken.value;
    const consent = document.getElementById('deployment-consent');
    const message = document.getElementById('deployment-message');
    const renewalDialog = document.getElementById('deployment-renewal-dialog');
    const renewalOpen = document.getElementById('deployment-renewal-open');
    const notice = document.getElementById('deployment-status');
    const statusLabel = document.querySelector('[data-deployment-label]');
    const renewal = document.getElementById('deployment-renewal');
    const renewalPlan = document.getElementById('deployment-renewal-plan');
    const renewalButton = document.getElementById('deployment-renewal-submit');
    const renewalError = document.getElementById('deployment-renewal-error');
    const renewalProgress = document.getElementById('deployment-renewal-progress');
    const renewalRetry = document.getElementById('deployment-renewal-retry');
    const readOnlyMessages = {
        expired: '部署授权已到期。你可以办理续费，也可以继续只读使用。',
        commercial_required: '当前部署尚未获得商业授权。你可以办理续费，也可以继续只读使用。',
        revoked: '官网授权已失效。请由管理员联系官网。',
        offline_expired: '超过 10 天未能验证官网授权。恢复联网后将自动重试。',
        clock_rollback: '系统时间异常。校准服务器时间后，请重新验证授权。',
        invalid_license: '本地授权签名不可用，请重新验证。',
    };
    let active = false;
    let lastNotice = '';
    let renewalPlansLoaded = false;
    let renewalPendingUntil = 0;
    let checkoutWindow = null;
    function setRenewalError(text) {
        if (!renewalError) return;
        renewalError.textContent = text;
        renewalError.hidden = !text;
    }
    async function loadRenewalPlans() {
        if (!renewal || !renewalPlan || renewalPlansLoaded) return;
        renewalPlansLoaded = true;
        renewalRetry.hidden = true;
        renewalButton.disabled = true;
        renewalPlan.disabled = true;
        try {
            const response = await fetch(renewal.dataset.plansUrl, { cache: 'no-store', signal: AbortSignal.timeout(6000) });
            const result = await response.json();
            if (!response.ok || !Array.isArray(result.plans) || !result.plans.length) throw new Error(result.msg || '当前没有可购买的续费套餐。');
            const placeholder = new Option('请选择套餐', '', true, true);
            placeholder.disabled = true;
            renewalPlan.replaceChildren(placeholder, ...result.plans.map(plan => {
                const option = document.createElement('option');
                option.value = plan.id;
                option.dataset.priceCents = plan.priceCents;
                option.dataset.durationDays = plan.durationDays;
                option.textContent = `${plan.name} · ${plan.durationDays} 天 · ¥${(plan.priceCents / 100).toFixed(2)}`;
                return option;
            }));
            renewalPlan.disabled = false;
            setRenewalError('');
        } catch (error) {
            renewalPlansLoaded = false;
            renewalPlan.replaceChildren(new Option('暂无可用套餐', ''));
            renewalRetry.hidden = false;
            setRenewalError(error instanceof Error ? error.message : '暂时无法获取续费套餐。');
        }
    }
    renewalRetry?.addEventListener('click', loadRenewalPlans);
    renewalPlan?.addEventListener('change', () => { renewalButton.disabled = !renewalPlan.value; });
    function showStatus(state) {
        const text = readOnlyMessages[state.status];
        if (notice) notice.hidden = !text;
        if (statusLabel) statusLabel.textContent = text || (state.status === 'active' ? '授权有效' : '首次验证等待中');
        const canRenew = Boolean(state.canRenew && text);
        if (renewalOpen) renewalOpen.hidden = !canRenew;
        if (!canRenew && renewalDialog?.open) renewalDialog.close();
        if (renewal) {
            renewal.hidden = !canRenew;
            if (state.status === 'active' && renewalPendingUntil) {
                renewalPendingUntil = 0;
                if (renewalDialog?.open) renewalDialog.close();
                if (message?.open) message.close();
                window.location.reload();
            }
        }
        const uuid = document.querySelector('[data-deployment-uuid]');
        if (uuid && state.uuid) uuid.textContent = state.uuid;
        if (text && text !== lastNotice && message && !message.open && !consent?.open) {
            document.getElementById('deployment-message-text').textContent = text;
            message.showModal();
            lastNotice = text;
        } else if (!text) {
            lastNotice = '';
            if (message?.open) message.close();
        }
        if (state.needsChoice && consent && !consent.open && !message?.open) consent.showModal();
    }
    renewalOpen?.addEventListener('click', () => {
        if (!renewalDialog || !renewal || renewal.hidden) return;
        renewalDialog.showModal();
        void loadRenewalPlans();
    });
    if (renewalButton) {
        renewalButton.addEventListener('click', async () => {
            if (!renewalPlan?.value) return;
            if (checkoutWindow && !checkoutWindow.closed) { checkoutWindow.focus(); return; }
            const selected = renewalPlan.selectedOptions[0];
            checkoutWindow = window.open('about:blank', '_blank');
            if (!checkoutWindow) {
                setRenewalError('浏览器拦截了支付页面，请允许新窗口后重试。');
                return;
            }
            checkoutWindow.opener = null;
            renewalButton.disabled = true;
            setRenewalError('');
            if (renewalProgress) { renewalProgress.textContent = '正在创建支付宝订单…'; renewalProgress.hidden = false; }
            try {
                const response = await fetch(renewal.dataset.orderUrl, {
                    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf, 'X-Requested-With': 'XMLHttpRequest' },
                    credentials: 'same-origin', cache: 'no-store', signal: AbortSignal.timeout(12000),
                    body: JSON.stringify({ planId: selected.value, priceCents: Number(selected.dataset.priceCents), durationDays: Number(selected.dataset.durationDays) }),
                });
                const result = await response.json();
                if (response.status === 409) renewalPlansLoaded = false;
                if (!response.ok || typeof result.checkoutUrl !== 'string') throw new Error(result.msg || '无法创建续费订单。');
                const checkout = new URL(result.checkoutUrl);
                if (checkout.protocol !== 'https:' || !checkout.hash) throw new Error('官网返回的支付地址不安全。');
                checkoutWindow.location.replace(checkout.href);
                renewalPendingUntil = Date.now() + 20 * 60 * 1000;
                if (renewalProgress) renewalProgress.textContent = '已打开支付宝支付页面。支付完成后本系统会自动验证并恢复。';
            } catch (error) {
                checkoutWindow?.close();
                checkoutWindow = null;
                setRenewalError(error instanceof Error ? error.message : '创建订单失败，请重试。');
                if (renewalProgress) renewalProgress.hidden = true;
            } finally {
                renewalButton.disabled = !renewalPlansLoaded || !renewalPlan.value;
                if (!renewalPlansLoaded) void loadRenewalPlans();
            }
        });
    }
    async function check() {
        if (active) return;
        active = true;
        try {
            const request = Date.now() < renewalPendingUntil ? {
                method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
                body: JSON.stringify({ refreshRenewal: true }),
            } : {};
            const response = await fetch(statusURL, { ...request, cache: 'no-store', signal: AbortSignal.timeout(5000) });
            if (!response.ok) return;
            const state = await response.json();
            showStatus(state);
            if (!state.relay) return;
            const sendProof = (url, body) => fetch(url, {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                cache: 'no-store', redirect: 'error', credentials: 'omit', referrerPolicy: 'no-referrer',
                signal: AbortSignal.timeout(5000), body: JSON.stringify(body),
            });
            let official = await sendProof(state.relay.url, state.relay.body);
            if (state.relay.legacyUrl && official.status === 409) {
                official = await sendProof(state.relay.legacyUrl, { uuid: state.uuid });
            }
            if (!official.ok) return;
            const { data } = await official.json();
            const verified = await fetch(statusURL, {
                method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
                signal: AbortSignal.timeout(5000), body: JSON.stringify(data),
            });
            if (verified.ok) showStatus(await verified.json());
        } catch {
            // The server continues using its verified offline cache.
        } finally {
            active = false;
        }
    }
    if (consent) {
        const form = consent.querySelector('form');
        const error = document.getElementById('deployment-consent-error');
        consent.addEventListener('cancel', event => event.preventDefault());
        form.addEventListener('submit', async event => {
            event.preventDefault();
            const action = event.submitter?.value !== 'decline' && form.elements.statistics.checked ? 'accept' : 'decline';
            const body = new FormData(form);
            body.set('action', action);
            const buttons = [...form.querySelectorAll('button')];
            buttons.forEach(button => { button.disabled = true; });
            error.hidden = true;
            try {
                const response = await fetch(form.action, { method: 'POST', body, headers: { 'X-Requested-With': 'XMLHttpRequest' }, signal: AbortSignal.timeout(5000) });
                if (!response.ok || !(await response.json()).ok) throw new Error('save failed');
                consent.close();
                void check();
            } catch {
                error.hidden = false;
            } finally {
                buttons.forEach(button => { button.disabled = false; });
            }
        });
    }
    window.addEventListener('online', check);
    window.addEventListener('focus', () => { if (renewalPendingUntil) void check(); });
    window.setInterval(() => {
        if (Date.now() < renewalPendingUntil && !document.hidden) void check();
    }, 15000);
    window.setInterval(check, 5 * 60 * 1000);
    void check();
})();
