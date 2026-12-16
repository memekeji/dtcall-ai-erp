(() => {
    const options = document.getElementById('deployment-options');
    if (!options || window.top !== window && document.getElementById('deployment-consent')) return;
    const statusURL = options.dataset.statusUrl;
    const csrf = options.elements.csrfmiddlewaretoken.value;
    const consent = document.getElementById('deployment-consent');
    const message = document.getElementById('deployment-message');
    const renewalDialog = document.getElementById('deployment-renewal-dialog');
    const renewalOpen = document.getElementById('deployment-renewal-open');
    const licenseRefresh = document.getElementById('deployment-license-refresh');
    const licenseRefreshResult = document.getElementById('deployment-license-refresh-result');
    const notice = document.getElementById('deployment-status');
    const statusLabel = document.querySelector('[data-deployment-label]');
    const renewal = document.getElementById('deployment-renewal');
    const renewalPlans = document.getElementById('deployment-renewal-plans');
    const renewalButton = document.getElementById('deployment-renewal-submit');
    const renewalError = document.getElementById('deployment-renewal-error');
    const renewalProgress = document.getElementById('deployment-renewal-progress');
    const renewalRetry = document.getElementById('deployment-renewal-retry');
    const readOnlyMessages = {
        expired: '部署授权已到期。请管理员在官网调整有效期限后重新验证，或办理在线续费。',
        commercial_required: '当前部署尚未获得商业写入授权。请管理员在官网确认商业授权与业务写入权限后重新验证，或办理在线续费。',
        revoked: '官网授权已失效。请由管理员联系官网。',
        offline_expired: '超过 10 天未能验证官网授权。恢复联网后将自动重试。',
        clock_rollback: '系统时间异常。校准服务器时间后，请重新验证授权。',
        invalid_license: '本地授权签名不可用，请重新验证。',
    };
    let active = false;
    let lastNotice = '';
    let renewalPlansLoaded = false;
    let renewalCanPurchase = false;
    let renewalPendingUntil = 0;
    let checkoutWindow = null;
    function setRenewalError(text) {
        if (!renewalError) return;
        renewalError.textContent = text;
        renewalError.hidden = !text;
    }
    function planFeatures(description, durationDays) {
        const features = String(description || '').split(/[\r\n;；|｜]+/)
            .flatMap(line => line.trim().split(/\s+/)).filter(Boolean);
        return features.length ? features : [`${durationDays} 天授权`];
    }
    async function loadRenewalPlans() {
        if (!renewal || !renewalPlans || renewalPlansLoaded) return;
        renewalPlansLoaded = true;
        renewalRetry.hidden = true;
        renewalButton.disabled = true;
        setRenewalError('');
        try {
            const response = await fetch(renewal.dataset.plansUrl, { cache: 'no-store', signal: AbortSignal.timeout(6000) });
            const result = await response.json();
            if (!response.ok || !Array.isArray(result.plans)) throw new Error(result.msg || '暂时无法读取续费套餐。');
            renewalCanPurchase = result.canPurchase !== false;
            renewalPlans.replaceChildren();
            if (!result.plans.length) {
                renewalPlansLoaded = false;
                renewalRetry.hidden = false;
                setRenewalError(result.availabilityMessage || '官网尚未配置已启用的续费套餐。');
                return;
            }
            if (!renewalCanPurchase) {
                renewalPlansLoaded = false;
                renewalRetry.hidden = false;
                setRenewalError(result.availabilityMessage || '官网支付配置暂不可用，请稍后重试。');
            }
            const unitPrices = result.plans.map(plan => Number(plan.priceCents) / Number(plan.durationDays));
            const bestUnitPrice = Math.min(...unitPrices.filter(Number.isFinite));
            for (const [index, plan] of result.plans.entries()) {
                const card = document.createElement('label');
                card.className = 'deployment-plan-card';
                const radio = document.createElement('input');
                radio.type = 'radio';
                radio.name = 'deployment-renewal-plan';
                radio.value = plan.id;
                radio.dataset.priceCents = String(plan.priceCents);
                radio.dataset.durationDays = String(plan.durationDays);
                radio.setAttribute('aria-label', `${plan.name}，${plan.durationDays} 天，${(plan.priceCents / 100).toFixed(2)} 元`);
                radio.addEventListener('change', () => { renewalButton.disabled = !renewalCanPurchase; });
                const head = document.createElement('div');
                head.className = 'deployment-plan-card-head';
                const choice = document.createElement('div');
                choice.className = 'deployment-plan-choice';
                const name = document.createElement('strong');
                name.className = 'deployment-plan-name';
                name.textContent = plan.name;
                choice.append(name);
                head.append(choice);
                if (result.plans.length > 1 && unitPrices[index] === bestUnitPrice) {
                    const badge = document.createElement('span');
                    badge.className = 'deployment-plan-badge';
                    badge.textContent = '单日成本最低';
                    head.append(badge);
                }
                const price = document.createElement('span');
                price.className = 'deployment-plan-price';
                price.textContent = `¥${(plan.priceCents / 100).toFixed(2)}`;
                const term = document.createElement('span');
                term.className = 'deployment-plan-term';
                term.textContent = `${plan.durationDays} 天授权`;
                const features = document.createElement('ul');
                features.className = 'deployment-plan-features';
                for (const featureText of planFeatures(plan.description, plan.durationDays)) {
                    const feature = document.createElement('li');
                    feature.className = 'deployment-plan-feature';
                    const icon = document.createElement('i');
                    icon.className = 'layui-icon layui-icon-ok';
                    icon.setAttribute('aria-hidden', 'true');
                    const text = document.createElement('span');
                    text.textContent = featureText;
                    feature.append(icon, text);
                    features.append(feature);
                }
                const selectHint = document.createElement('span');
                selectHint.className = 'deployment-plan-select';
                selectHint.textContent = '点击选择此方案';
                card.append(radio, head, price, term, features, selectHint);
                renewalPlans.append(card);
            }
        } catch (error) {
            renewalPlansLoaded = false;
            renewalPlans.replaceChildren();
            renewalRetry.hidden = false;
            setRenewalError(error instanceof Error ? error.message : '暂时无法获取续费套餐。');
        }
    }
    renewalRetry?.addEventListener('click', loadRenewalPlans);
    function showStatus(state) {
        const text = readOnlyMessages[state.status];
        if (notice) notice.hidden = !text;
        if (statusLabel) statusLabel.textContent = text || (state.status === 'active' ? '授权有效' : '首次验证等待中');
        const canRenew = Boolean(state.canRenew && text);
        if (renewalOpen) renewalOpen.hidden = !canRenew;
        if (licenseRefresh) licenseRefresh.hidden = !canRenew;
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
    licenseRefresh?.addEventListener('click', async () => {
        if (licenseRefresh.disabled) return;
        licenseRefresh.disabled = true;
        if (licenseRefreshResult) {
            licenseRefreshResult.hidden = false;
            licenseRefreshResult.textContent = '正在向官网重新验证授权…';
        }
        const deadline = Date.now() + 15_000;
        while (active && Date.now() < deadline) await new Promise(resolve => setTimeout(resolve, 100));
        const state = await check(true);
        if (state?.status === 'active') {
            window.location.reload();
            return;
        }
        if (licenseRefreshResult) {
            licenseRefreshResult.textContent = state?.status === 'commercial_required'
                ? '验证完成：官网记录仍未启用商业授权或业务写入权限。请先在官网保存授权，再重新验证。'
                : state ? `验证完成：${readOnlyMessages[state.status] || '授权仍不可用。'}` : '暂时无法连接官网或验证失败，请检查网络后重试。';
        }
        licenseRefresh.disabled = false;
    });
    if (renewalButton) {
        renewalButton.addEventListener('click', async () => {
            const plan = renewalPlans?.querySelector('input[name="deployment-renewal-plan"]:checked');
            if (!renewalCanPurchase || !(plan instanceof HTMLInputElement) || !plan.value) return;
            if (checkoutWindow && !checkoutWindow.closed) { checkoutWindow.focus(); return; }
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
                    body: JSON.stringify({ planId: plan.value, priceCents: Number(plan.dataset.priceCents), durationDays: Number(plan.dataset.durationDays) }),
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
                renewalButton.disabled = !renewalPlans?.querySelector('input[name="deployment-renewal-plan"]:checked');
                if (!renewalPlansLoaded) void loadRenewalPlans();
            }
        });
    }
    async function check(forceRenewal = false) {
        if (active) return null;
        active = true;
        try {
            const request = forceRenewal || Date.now() < renewalPendingUntil ? {
                method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
                body: JSON.stringify({ refreshRenewal: true }),
            } : {};
            const response = await fetch(statusURL, { ...request, cache: 'no-store', signal: AbortSignal.timeout(forceRenewal ? 15000 : 5000) });
            if (!response.ok) return null;
            let state = await response.json();
            showStatus(state);
            if (!state.relay) return state;
            const sendProof = (url, body) => fetch(url, {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                cache: 'no-store', redirect: 'error', credentials: 'omit', referrerPolicy: 'no-referrer',
                signal: AbortSignal.timeout(5000), body: JSON.stringify(body),
            });
            let official = await sendProof(state.relay.url, state.relay.body);
            if (state.relay.legacyUrl && official.status === 409) {
                official = await sendProof(state.relay.legacyUrl, { uuid: state.uuid });
            }
            if (!official.ok) return state;
            const { data } = await official.json();
            const verified = await fetch(statusURL, {
                method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
                signal: AbortSignal.timeout(5000), body: JSON.stringify(data),
            });
            if (verified.ok) {
                state = await verified.json();
                showStatus(state);
            }
            return state;
        } catch {
            // The server continues using its verified offline cache.
            return null;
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
