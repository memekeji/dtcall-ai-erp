(() => {
    const options = document.getElementById('deployment-options');
    if (!options) return;
    // 仅当同源顶层窗口已加载同一统计协议弹窗时让位，避免重复弹窗；
    // 跨域嵌入或顶层没有弹窗时，iframe 内仍可独立完成统计确认与授权同步。
    if (window.top !== window && document.getElementById('deployment-consent')) {
        let topHasConsent = false;
        try {
            topHasConsent = Boolean(window.top.document.getElementById('deployment-consent'));
        } catch {
            topHasConsent = false;
        }
        if (topHasConsent) return;
    }
    const statusURL = options.dataset.statusUrl;
    const csrf = options.elements.csrfmiddlewaretoken.value;
    const consent = document.getElementById('deployment-consent');
    const message = document.getElementById('deployment-message');
    const renewalDialog = document.getElementById('deployment-renewal-dialog');
    const renewalOpen = document.getElementById('deployment-renewal-open');
    const statusRenew = document.getElementById('deployment-status-renew');
    const statusVerify = document.getElementById('deployment-status-verify');
    const licenseRefresh = document.getElementById('deployment-license-refresh');
    const licenseRefreshResult = document.getElementById('deployment-license-refresh-result');
    const notice = document.getElementById('deployment-status');
    const statusLabel = document.querySelector('[data-deployment-label]');
    const renewal = document.getElementById('deployment-renewal');
    const renewalPlans = document.getElementById('deployment-renewal-plans');
    const renewalTrials = document.getElementById('deployment-renewal-trials');
    const renewalError = document.getElementById('deployment-renewal-error');
    const renewalProgress = document.getElementById('deployment-renewal-progress');
    const renewalProgressText = document.getElementById('deployment-renewal-progress-text');
    const renewalProgressActions = document.getElementById('deployment-renewal-progress-actions');
    const renewalReloadNow = document.getElementById('deployment-renewal-reload-now');
    const renewalVerifyNow = document.getElementById('deployment-renewal-verify-now');
    const renewalFocusPay = document.getElementById('deployment-renewal-focus-pay');
    const renewalRetry = document.getElementById('deployment-renewal-retry');
    const renewalRetryRow = renewalRetry?.parentElement;
    const renewalTitle = document.getElementById('deployment-renewal-page-title');
    const renewalCloseForm = renewalDialog?.querySelector(':scope > form:last-child');
    const messageText = document.getElementById('deployment-message-text');
    const announcer = document.getElementById('deployment-renewal-announcer');
    const paymentProgress = document.getElementById('deployment-payment-progress');
    const paymentProgressText = document.getElementById('deployment-payment-progress-text');
    const paymentProgressOpen = document.getElementById('deployment-payment-progress-open');
    const paymentProgressVerify = document.getElementById('deployment-payment-progress-verify');

    const modals = { consent, message, renewal: renewalDialog };
    const modalOrder = ['consent', 'message', 'renewal'];
    const readOnlyMessages = {
        expired: '部署授权已到期。请管理员在官网调整有效期限后重新验证，或办理在线续费。',
        commercial_required: '当前部署尚未获得商业写入授权。请管理员在官网确认商业授权与业务写入权限后重新验证，或办理在线续费。',
        revoked: '官网授权已失效。请由管理员联系官网。',
        offline_expired: '超过 10 天未能验证官网授权。恢复联网后将自动重试。',
        clock_rollback: '系统时间异常。校准服务器时间后，请重新验证授权。',
        invalid_license: '本地授权签名不可用，请重新验证。',
    };
    // 无在线续费权限时（含非超管）不出现「在线续费」指引。
    const readOnlyMessagesWithoutRenewal = {
        expired: '部署授权已到期。请管理员在官网调整有效期限后重新验证。',
        commercial_required: '当前部署尚未获得商业写入授权。请管理员在官网确认商业授权与业务写入权限后重新验证。',
    };
    let active = false;
    let verifyInFlight = false;
    let lastNotice = '';
    let lastState = null;
    let renewalPlansLoaded = false;
    let renewalCanPurchase = false;
    let renewalPendingUntil = 0;
    let checkoutWindow = null;
    let checkoutPlanID = '';
    let plansInFlight = null;
    let plansRequestSeq = 0;
    let plansReloadRequested = false;
    let orderBusy = false;
    let paymentPhase = 'idle';
    let consentResolved = !consent;
    let conflictActive = false;
    let pendingReadOnlyText = '';
    let suppressFocusReturn = false;
    let cancellationCheckInFlight = false;
    let announceTimer = 0;
    let offlineActive = !navigator.onLine;
    let restoreTimer = 0;

    function announce(text) {
        if (!announcer || !text) return;
        window.clearTimeout(announceTimer);
        announcer.textContent = '';
        announceTimer = window.setTimeout(() => { announcer.textContent = text; }, 20);
    }
    function messageFor(state) {
        const base = readOnlyMessages[state.status];
        if (!base) return '';
        return state.canRenew ? base : (readOnlyMessagesWithoutRenewal[state.status] || base);
    }
    function syncBuyDescriptions() {
        const ids = [];
        if (renewalError && !renewalError.hidden) ids.push('deployment-renewal-error');
        if (renewalProgress && !renewalProgress.hidden) ids.push('deployment-renewal-progress');
        for (const buy of document.querySelectorAll('.deployment-plan-buy')) {
            if (ids.length) buy.setAttribute('aria-describedby', ids.join(' '));
            else buy.removeAttribute('aria-describedby');
        }
    }
    function setRenewalError(text, tone = 'error') {
        if (!renewalError) return;
        renewalError.textContent = text;
        renewalError.hidden = !text;
        renewalError.dataset.tone = tone;
        renewalError.setAttribute('role', tone === 'error' ? 'alert' : 'status');
        syncBuyDescriptions();
    }
    function setRetryVisible(visible) {
        if (renewalRetry) renewalRetry.hidden = !visible;
        if (renewalRetryRow) renewalRetryRow.hidden = !visible;
    }
    function setProgress(text, actions = [], tone = '') {
        if (!renewalProgress || !renewalProgressText) return;
        renewalProgressText.textContent = text || '';
        renewalProgress.hidden = !text;
        if (tone) renewalProgress.dataset.tone = tone;
        else delete renewalProgress.dataset.tone;
        if (renewalProgressActions) renewalProgressActions.hidden = !actions.length;
        if (renewalReloadNow) renewalReloadNow.hidden = !actions.includes('reload');
        if (renewalVerifyNow) renewalVerifyNow.hidden = !actions.includes('verify');
        if (renewalFocusPay) renewalFocusPay.hidden = !actions.includes('focus-pay');
        syncBuyDescriptions();
    }
    function setPaymentProgress(text, actions = []) {
        if (!paymentProgress || !paymentProgressText) return;
        paymentProgressText.textContent = text || '';
        paymentProgress.hidden = !text;
        if (paymentProgressOpen) paymentProgressOpen.hidden = !actions.includes('open');
        if (paymentProgressVerify) paymentProgressVerify.hidden = !actions.includes('verify');
    }
    function showPersistentPaymentProgress(customText, actions = ['open', 'verify']) {
        const text = customText || (offlineActive
            ? '网络已断开，等待恢复联网后继续核验支付结果…'
            : '支付等待中：完成支付后系统会自动核验并恢复；也可点「立即验证」。');
        setPaymentProgress(text, actions);
    }
    function setOrderBusy(busy, clickedButton) {
        orderBusy = busy;
        if (busy) paymentPhase = 'creating-order';
        else if (paymentPhase === 'creating-order') paymentPhase = 'idle';
        for (const buy of document.querySelectorAll('.deployment-plan-buy')) {
            const isClicked = Boolean(busy && buy === clickedButton);
            if (isClicked) buy.dataset.busy = 'true';
            else delete buy.dataset.busy;
            buy.disabled = busy ? !isClicked : !renewalCanPurchase;
            if (busy && isClicked) {
                if (!buy.dataset.originalLabel) buy.dataset.originalLabel = buy.textContent;
                buy.textContent = '正在创建订单…';
                buy.setAttribute('aria-busy', 'true');
            } else if (!busy && buy.dataset.originalLabel) {
                buy.textContent = buy.dataset.originalLabel;
                delete buy.dataset.originalLabel;
                buy.removeAttribute('aria-busy');
            }
        }
    }
    function closeModal(name) {
        if (!modals[name]?.open) return;
        suppressFocusReturn = true;
        try { modals[name].close(); } finally { suppressFocusReturn = false; }
    }
    function closeOtherModals(keep) {
        for (const key of modalOrder) {
            if (key !== keep) closeModal(key);
        }
    }
    // 单一 modal 协调器：关闭其他已打开 dialog，优先级 consent > message > renewal。
    function openModal(name) {
        const target = modals[name];
        if (!target) return false;
        if (name !== 'consent' && (!consentResolved || consent?.open)) return false;
        if (name === 'renewal' && renewal?.hidden) return false;
        closeOtherModals(name);
        if (!target.open) target.showModal();
        if (name === 'renewal') {
            renewalTitle?.focus();
            void loadRenewalPlans();
        } else if (name === 'message' && pendingReadOnlyText) {
            messageText.textContent = pendingReadOnlyText;
        }
        return true;
    }
    function returnRenewalFocus() {
        const target = renewalOpen && !renewalOpen.hidden ? renewalOpen : statusRenew;
        target?.focus();
    }
    function planFeatures(description, durationDays) {
        const term = `${durationDays} 天授权`;
        const seen = new Set();
        const features = [];
        for (const raw of String(description || '').split(/[\r\n;；|｜]+/)) {
            const full = raw.trim();
            if (!full || full === term || seen.has(full)) continue;
            seen.add(full);
            const truncated = full.length > 36;
            features.push({ text: truncated ? `${full.slice(0, 35)}…` : full, title: truncated ? full : '' });
            if (features.length >= 4) break;
        }
        return features;
    }
    function isTrialPlan(plan) {
        const days = Number(plan.durationDays);
        return (Number.isFinite(days) && days <= 30) ||
            /test|trial|体验|试用/i.test(`${plan.id || ''} ${plan.name || ''}`);
    }
    function baselineLabelFor(days) {
        if (days === 365) return '1 年';
        if (days === 1095) return '3 年';
        if (days === 3650) return '10 年';
        return `${days} 天`;
    }
    // 全部营销数字来自后端 priceCents / durationDays，零虚构折扣。
    function planMetrics(plan, baseline) {
        const days = Number(plan.durationDays);
        const cents = Number(plan.priceCents);
        const dailyText = `¥${(Math.round(cents / days) / 100).toFixed(2)}/天`;
        let savingText = '';
        let savingSpoken = '';
        if (baseline && baseline.plan !== plan) {
            const baselineEquivalent = baseline.cents * days / baseline.days;
            const savingCents = Math.max(0, Math.round(baselineEquivalent) - cents);
            const savingRatio = savingCents / baselineEquivalent;
            if (savingCents >= 100 && savingRatio >= 0.01) {
                savingText = `较按 ${baselineLabelFor(baseline.days)}累计省 ¥${(savingCents / 100).toFixed(2)}`;
                savingSpoken = savingText;
            } else if (days >= 365) {
                savingText = `一次锁定 ${baselineLabelFor(days)}`;
            }
        }
        return { dailyText, savingText, savingSpoken };
    }
    function setPlansLoading(text) {
        if (!renewalPlans) return;
        const loading = document.createElement('div');
        loading.className = 'deployment-plans-loading';
        loading.setAttribute('aria-hidden', 'true');
        for (let i = 0; i < 3; i += 1) {
            const skeleton = document.createElement('div');
            skeleton.className = 'deployment-plan-skeleton';
            for (const bar of ['is-head', 'is-price', 'is-term', 'is-rule', 'is-line', 'is-line short', 'is-line', 'is-cta']) {
                const node = document.createElement('span');
                node.className = `deployment-skeleton-bar ${bar}`;
                skeleton.append(node);
            }
            loading.append(skeleton);
        }
        const label = document.createElement('span');
        label.className = 'deployment-visually-hidden';
        label.textContent = text;
        loading.append(label);
        renewalPlans.replaceChildren(loading);
        renewalPlans.dataset.planCount = '0';
        renewalTrials?.replaceChildren();
        if (renewalTrials) renewalTrials.hidden = true;
    }
    function createBuyButton(plan, extraClass, context = {}) {
        const priceText = (Number(plan.priceCents) / 100).toFixed(2);
        const dailyText = context.dailyText || `¥${(Math.round(Number(plan.priceCents) / Number(plan.durationDays)) / 100).toFixed(2)}/天`;
        const buy = document.createElement('button');
        buy.type = 'button';
        buy.className = `layui-btn deployment-plan-buy${extraClass ? ` ${extraClass}` : ''}`;
        buy.textContent = renewalCanPurchase ? '立即购买' : '暂不可购买';
        buy.disabled = !renewalCanPurchase;
        const spoken = [
            `购买${plan.name}`,
            `${priceText} 元`,
            `${plan.durationDays} 天授权`,
            `日均 ${dailyText}`,
            context.featured ? '单日成本最低' : '',
            context.savingSpoken ? context.savingSpoken : '',
        ].filter(Boolean).join('，');
        buy.setAttribute('aria-label', spoken);
        buy.addEventListener('click', () => { void purchasePlan(plan, buy); });
        return buy;
    }
    function renderTrialRow(plan) {
        const row = document.createElement('div');
        row.className = 'deployment-renewal-trial-card';
        const info = document.createElement('div');
        info.className = 'deployment-trial-info';
        const badge = document.createElement('span');
        badge.className = 'deployment-trial-badge';
        badge.textContent = '体验套餐';
        const name = document.createElement('strong');
        name.className = 'deployment-plan-name';
        name.textContent = plan.name;
        const term = document.createElement('span');
        term.className = 'deployment-plan-term';
        term.textContent = `${plan.durationDays} 天授权`;
        info.append(badge, name, term);
        const price = document.createElement('span');
        price.className = 'deployment-plan-price deployment-trial-price';
        price.textContent = `¥${(Number(plan.priceCents) / 100).toFixed(2)}`;
        row.append(info, price, createBuyButton(plan, 'deployment-trial-buy'));
        return row;
    }
    // 记忆化在途 Promise + 请求序号防过期响应；支持 {preserveError:true} 与 409 合并状态带。
    function loadRenewalPlans(options = {}) {
        if (!renewal || !renewalPlans) return Promise.resolve();
        if (plansInFlight) return plansInFlight;
        const preserveError = Boolean(options.preserveError);
        const reload = Boolean(options.reload || plansReloadRequested);
        plansReloadRequested = false;
        const seq = ++plansRequestSeq;
        renewalPlansLoaded = false;
        setRetryVisible(conflictActive);
        if (!preserveError) setRenewalError('');
        const loadingText = reload ? '正在重新加载续费套餐…' : '正在读取续费套餐…';
        setPlansLoading(loadingText);
        announce(loadingText);
        plansInFlight = (async () => {
            try {
                const response = await fetch(renewal.dataset.plansUrl, { cache: 'no-store', signal: AbortSignal.timeout(6000) });
                const result = await response.json();
                if (seq !== plansRequestSeq) return;
                if (!response.ok || !Array.isArray(result.plans)) throw new Error(result.msg || '暂时无法读取续费套餐。');
                renewalCanPurchase = result.canPurchase !== false;
                if (renewalDialog) renewalDialog.dataset.canPurchase = renewalCanPurchase ? 'true' : 'false';
                renewalPlans.replaceChildren();
                renewalTrials?.replaceChildren();
                if (renewalTrials) renewalTrials.hidden = true;
                if (!result.plans.length) {
                    renewalPlans.dataset.planCount = '0';
                    renewalPlansLoaded = false;
                    setRetryVisible(true);
                    if (!preserveError) setRenewalError(result.availabilityMessage || '官网尚未配置已启用的续费套餐。', 'neutral');
                    return;
                }
                const formal = result.plans.filter(plan => !isTrialPlan(plan));
                const trials = result.plans.filter(isTrialPlan);
                // 正式套餐按未四舍五入日均比较最优单价，体验套餐不参与候选。
                let bestIndex = -1;
                let bestUnit = Infinity;
                formal.forEach((plan, index) => {
                    const days = Number(plan.durationDays);
                    const cents = Number(plan.priceCents);
                    const unit = days > 0 && Number.isFinite(cents) ? cents / days : Infinity;
                    if (unit < bestUnit - 1e-9) { bestUnit = unit; bestIndex = index; }
                });
                // 基准方案 = 正式方案中单价最高者，用交叉相乘避免浮点误差。
                let baseline = null;
                for (const plan of formal) {
                    const days = Number(plan.durationDays);
                    const cents = Number(plan.priceCents);
                    if (!(days > 0) || !Number.isFinite(cents)) continue;
                    if (!baseline || cents * baseline.days > baseline.cents * days) baseline = { plan, days, cents };
                }
                const showBadge = formal.length > 1 && bestIndex >= 0 && Number.isFinite(bestUnit);
                renewalPlans.dataset.planCount = String(Math.min(formal.length, 8));
                for (const [index, plan] of formal.entries()) {
                    const featured = showBadge && index === bestIndex;
                    const metrics = planMetrics(plan, baseline?.plan === plan ? null : baseline);
                    const card = document.createElement('article');
                    card.className = `deployment-plan-card${featured ? ' deployment-plan-card-featured' : ''}`;
                    const head = document.createElement('div');
                    head.className = 'deployment-plan-card-head';
                    const name = document.createElement('strong');
                    name.className = 'deployment-plan-name';
                    name.textContent = plan.name;
                    head.append(name);
                    if (featured) {
                        const badge = document.createElement('span');
                        badge.className = 'deployment-plan-badge';
                        badge.textContent = '单日成本最低';
                        head.append(badge);
                    }
                    const price = document.createElement('span');
                    price.className = 'deployment-plan-price';
                    price.textContent = `¥${(Number(plan.priceCents) / 100).toFixed(2)}`;
                    const term = document.createElement('span');
                    term.className = 'deployment-plan-term';
                    term.textContent = `${plan.durationDays} 天授权`;
                    card.append(head, price, term);
                    const metricRow = document.createElement('div');
                    metricRow.className = 'deployment-plan-metrics';
                    const daily = document.createElement('span');
                    daily.className = 'deployment-plan-daily';
                    daily.textContent = metrics.dailyText;
                    metricRow.append(daily);
                    if (metrics.savingText) {
                        const saving = document.createElement('span');
                        saving.className = 'deployment-plan-saving';
                        saving.textContent = metrics.savingText;
                        metricRow.append(saving);
                    }
                    card.append(metricRow);
                    const features = planFeatures(plan.description, plan.durationDays);
                    if (features.length) {
                        const list = document.createElement('ul');
                        list.className = 'deployment-plan-features';
                        for (const feature of features) {
                            const item = document.createElement('li');
                            item.className = 'deployment-plan-feature';
                            const icon = document.createElement('i');
                            icon.className = 'layui-icon layui-icon-ok';
                            icon.setAttribute('aria-hidden', 'true');
                            const text = document.createElement('span');
                            text.textContent = feature.text;
                            if (feature.title) text.title = feature.title;
                            item.append(icon, text);
                            list.append(item);
                        }
                        card.append(list);
                    }
                    card.append(createBuyButton(plan, '', { featured, dailyText: metrics.dailyText, savingSpoken: metrics.savingSpoken }));
                    renewalPlans.append(card);
                }
                if (trials.length && renewalTrials) {
                    for (const plan of trials) renewalTrials.append(renderTrialRow(plan));
                    renewalTrials.hidden = false;
                }
                renewalPlansLoaded = true;
                // 409 冲突时由合并状态带提供「重新加载套餐」，避免双按钮。
                setRetryVisible(!conflictActive && !renewalCanPurchase);
                if (!renewalCanPurchase) {
                    renewalPlansLoaded = false;
                    if (!preserveError) setRenewalError(result.availabilityMessage || '官网支付配置暂不可用，请稍后重试。', 'neutral');
                }
                syncBuyDescriptions();
            } catch (error) {
                if (seq !== plansRequestSeq) return;
                renewalPlansLoaded = false;
                renewalPlans.replaceChildren();
                renewalPlans.dataset.planCount = '0';
                renewalTrials?.replaceChildren();
                if (renewalTrials) renewalTrials.hidden = true;
                setRetryVisible(true);
                if (!preserveError) setRenewalError(error instanceof Error ? error.message : '暂时无法获取续费套餐。', 'error');
            } finally {
                if (seq === plansRequestSeq) plansInFlight = null;
            }
        })();
        return plansInFlight;
    }
    function reloadPlansFromConflict() {
        conflictActive = false;
        setRenewalError('');
        setProgress('');
        void loadRenewalPlans({ reload: true });
    }
    renewalRetry?.addEventListener('click', reloadPlansFromConflict);
    renewalReloadNow?.addEventListener('click', reloadPlansFromConflict);

    function showStatus(state) {
        lastState = state;
        if (!state.needsChoice) consentResolved = true;
        const text = messageFor(state);
        if (notice) notice.hidden = !text;
        if (statusLabel) statusLabel.textContent = text || (state.status === 'active' ? '授权有效' : '首次验证等待中');
        const canRenew = Boolean(state.canRenew && text);
        if (renewalOpen) renewalOpen.hidden = !canRenew;
        if (statusRenew) statusRenew.hidden = !canRenew;
        if (licenseRefresh) licenseRefresh.hidden = !state.canVerify;
        if (statusVerify) statusVerify.hidden = !state.canVerify;
        if (!canRenew && renewalDialog?.open) closeModal('renewal');
        if (renewal) renewal.hidden = !canRenew;
        if (state.status === 'active' && renewalPendingUntil) {
            conflictActive = false;
            renewalPendingUntil = 0;
            paymentPhase = 'idle';
            setPaymentProgress('');
            const restoreText = '支付已核验，正在恢复完整使用…';
            setProgress(restoreText, [], 'success');
            announce(restoreText);
            closeOtherModals('');
            window.clearTimeout(restoreTimer);
            restoreTimer = window.setTimeout(() => window.location.reload(), 700);
            return;
        }
        if (text) {
            pendingReadOnlyText = text;
            if (message && message.open) {
                messageText.textContent = text;
            } else if (text !== lastNotice && consentResolved && !consent?.open) {
                openModal('message');
                lastNotice = text;
            }
        } else {
            pendingReadOnlyText = '';
            lastNotice = '';
            closeModal('message');
            setPaymentProgress('');
        }
        const uuid = document.querySelector('[data-deployment-uuid]');
        if (uuid && state.uuid) uuid.textContent = state.uuid;
        const syncPanel = document.querySelector('[data-deployment-sync]');
        if (syncPanel) {
            const sync = state.sync || {};
            const reported = document.querySelector('[data-sync-reported]');
            const error = document.querySelector('[data-sync-error]');
            if (reported) reported.textContent = sync.reported_at ? new Date(sync.reported_at).toLocaleString('zh-CN') : '尚未上报';
            if (error) error.textContent = sync.telemetry_last_error || sync.license_last_error || '无';
            syncPanel.hidden = false;
        }
        if (state.needsChoice && consent && !consent.open) openModal('consent');
    }

    renewalOpen?.addEventListener('click', () => { openModal('renewal'); });
    statusRenew?.addEventListener('click', () => { openModal('renewal'); });
    statusVerify?.addEventListener('click', () => { void verifyLicense(statusVerify); });
    renewalDialog?.addEventListener('cancel', event => {
        // creating-order 阶段阻止 ESC 关闭弹窗，并给读屏与用户明确反馈。
        if (orderBusy) {
            event.preventDefault();
            announce('正在创建订单，暂不能关闭弹窗，请稍候');
        }
    });
    renewalCloseForm?.addEventListener('submit', event => {
        if (orderBusy) {
            event.preventDefault();
            announce('正在创建订单，暂不能关闭弹窗，请稍候');
        }
    });
    renewalDialog?.addEventListener('close', () => {
        if (paymentPhase === 'awaiting-payment' || renewalPendingUntil > Date.now()) showPersistentPaymentProgress();
        if (!suppressFocusReturn) returnRenewalFocus();
    });
    renewalVerifyNow?.addEventListener('click', () => { void verifyLicense(renewalVerifyNow); });
    paymentProgressVerify?.addEventListener('click', () => { void verifyLicense(paymentProgressVerify); });
    paymentProgressOpen?.addEventListener('click', () => {
        setPaymentProgress('');
        if (openModal('renewal')) void check(true);
    });
    renewalFocusPay?.addEventListener('click', () => {
        if (checkoutWindow && !checkoutWindow.closed) {
            checkoutWindow.focus();
            conflictActive = false;
            setRenewalError('');
            announce('已切回支付页');
        } else {
            setRenewalError('当前没有可切回的支付页，请重新选择套餐下单。', 'neutral');
        }
    });

    async function verifyLicense(button, resultNode) {
        if (verifyInFlight || button?.disabled) return;
        verifyInFlight = true;
        if (button) { button.disabled = true; button.setAttribute('aria-busy', 'true'); }
        if (resultNode) {
            resultNode.hidden = false;
            resultNode.textContent = '正在向官网重新验证授权…';
        }
        announce('正在向官网重新验证授权…');
        try {
            const deadline = Date.now() + 15_000;
            while (active && Date.now() < deadline) await new Promise(resolve => setTimeout(resolve, 100));
            const state = await check(true);
            if (state?.verified && state.status === 'active') {
                window.location.reload();
                return;
            }
            if (resultNode) {
                resultNode.textContent = !state?.verified && state?.status === 'active'
                    ? '本次未能连接官网，仍在使用本地已验证授权；系统会继续自动重试。'
                    : state?.status === 'commercial_required'
                    ? '验证完成：官网记录仍未启用商业授权或业务写入权限。请先在官网保存授权，再重新验证。'
                    : state?.verified ? `官网已响应：${readOnlyMessages[state.status] || '授权仍不可用。'}`
                    : state ? `官网核验未完成：${messageFor(state) || '授权仍不可用。'}`
                    : '暂时无法连接官网或验证失败，请检查网络后重试。';
            }
            if (!state && renewalPendingUntil) {
                setProgress('暂时无法连接官网核验支付结果，请检查网络后点「立即验证」。', ['verify']);
            }
        } finally {
            verifyInFlight = false;
            if (button) { button.disabled = false; button.removeAttribute('aria-busy'); }
        }
    }
    licenseRefresh?.addEventListener('click', () => { void verifyLicense(licenseRefresh, licenseRefreshResult); });

    async function purchasePlan(plan, button) {
        if (!renewalCanPurchase || orderBusy || button.disabled) return;
        if (checkoutWindow && !checkoutWindow.closed) {
            checkoutWindow.focus();
            if (checkoutPlanID === String(plan.id)) {
                setProgress('该套餐的支付页已打开，请在该窗口完成支付；完成后可点「立即验证」。', ['verify', 'focus-pay']);
                announce('已聚焦当前支付页');
            } else {
                setRenewalError('已有其他套餐的支付页打开，请先完成或关闭当前订单。', 'neutral');
                announce('已有其他套餐的支付页打开');
            }
            return;
        }
        const popup = window.open('about:blank', '_blank');
        if (!popup) {
            setRenewalError('浏览器拦截了支付页面，请允许新窗口后重试。', 'error');
            announce('浏览器拦截了支付页面，请允许新窗口后重试');
            return;
        }
        checkoutWindow = popup;
        checkoutPlanID = String(plan.id);
        checkoutWindow.opener = null;
        setOrderBusy(true, button);
        setRenewalError('');
        setProgress('正在创建支付宝订单…', []);
        announce('正在创建支付宝订单…');
        let preserveConflict = false;
        try {
            const response = await fetch(renewal.dataset.orderUrl, {
                method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf, 'X-Requested-With': 'XMLHttpRequest' },
                credentials: 'same-origin', cache: 'no-store', signal: AbortSignal.timeout(12000),
                body: JSON.stringify({ planId: plan.id, priceCents: Number(plan.priceCents), durationDays: Number(plan.durationDays) }),
            });
            const result = await response.json();
            if (response.status === 409) {
                preserveConflict = true;
                conflictActive = true;
                renewalPlansLoaded = false;
                plansReloadRequested = true;
                // 409 合并为单条状态带，不叠加红色错误带。
                const conflictText = `${result.msg || '套餐或订单状态已变化。'} 可重新加载套餐，或切回已打开的支付页。`;
                setRenewalError('');
                setProgress(conflictText, ['reload', 'focus-pay']);
                setRetryVisible(false);
                announce('订单状态已变化，请重新加载套餐或切回支付页');
                void loadRenewalPlans({ preserveError: true, reload: true }).finally(() => {
                    if (conflictActive) setRetryVisible(false);
                });
                return;
            }
            if (!response.ok || typeof result.checkoutUrl !== 'string') throw new Error(result.msg || '无法创建续费订单。');
            let checkout;
            try {
                checkout = new URL(result.checkoutUrl);
                if (checkout.protocol !== 'https:' || !checkout.hash) throw new Error('unsafe');
            } catch {
                throw new Error('官网返回的支付地址不安全或格式不正确，请联系管理员。');
            }
            checkoutWindow.location.replace(checkout.href);
            conflictActive = false;
            renewalPendingUntil = Date.now() + 20 * 60 * 1000;
            paymentPhase = 'awaiting-payment';
            setProgress('已打开支付宝支付页面。支付完成后本系统会自动验证并恢复。', ['focus-pay', 'verify']);
            announce('已打开支付宝支付页面，等待支付核验');
        } catch (error) {
            checkoutWindow?.close();
            checkoutWindow = null;
            checkoutPlanID = '';
            const messageTextValue = error instanceof Error ? error.message : '创建订单失败，请重试。';
            setRenewalError(messageTextValue, 'error');
            setProgress('');
            announce(messageTextValue);
        } finally {
            setOrderBusy(false, button);
            if (!renewalPlansLoaded && !preserveConflict) void loadRenewalPlans({ reload: true });
        }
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
                const raw = await response.text();
                let result = {};
                try { result = JSON.parse(raw); } catch { result = { msg: raw.trim() }; }
                if (!response.ok || !result.ok) throw new Error(String(result.msg || '保存失败').slice(0, 160));
                consentResolved = true;
                if (lastState) lastState = { ...lastState, needsChoice: false };
                closeModal('consent');
                void check();
            } catch (err) {
                const detail = err instanceof Error && err.name === 'Error' ? err.message : '';
                error.textContent = detail ? `未能保存选择：${detail}` : '未能保存选择，请检查网络后重试。';
                error.hidden = false;
            } finally {
                buttons.forEach(button => { button.disabled = false; });
            }
        });
    }
    window.addEventListener('offline', () => {
        offlineActive = true;
        if (renewalPendingUntil > Date.now()) {
            const offlineText = '网络已断开，等待恢复联网后继续核验支付结果…';
            setProgress(offlineText, ['verify']);
            showPersistentPaymentProgress(offlineText);
            announce(offlineText);
        }
    });
    window.addEventListener('online', () => {
        offlineActive = false;
        void check(true);
    });
    window.addEventListener('focus', () => { if (renewalPendingUntil) void check(); });
    // 支付页关闭检测（2s）
    window.setInterval(() => {
        if (paymentPhase !== 'awaiting-payment' || !checkoutWindow || !checkoutWindow.closed || cancellationCheckInFlight) return;
        cancellationCheckInFlight = true;
        void (async () => {
            try {
                const state = await check(true);
                if (state?.status === 'active') return;
                paymentPhase = 'idle';
                renewalPendingUntil = 0;
                checkoutWindow = null;
                checkoutPlanID = '';
                const cancelledText = '支付页已关闭，订单未完成。如已完成付款请点「立即验证」；也可重新选择套餐下单。';
                setRenewalError('');
                setProgress(cancelledText, ['verify']);
                setPaymentProgress('');
                announce(cancelledText);
            } finally {
                cancellationCheckInFlight = false;
            }
        })();
    }, 2000);
    window.setInterval(() => {
        if (Date.now() < renewalPendingUntil && !document.hidden) void check();
        if (renewalPendingUntil && Date.now() >= renewalPendingUntil && paymentPhase === 'awaiting-payment') {
            renewalPendingUntil = 0;
            paymentPhase = 'idle';
            const timeoutText = '等待支付核验已超过 20 分钟，支付页可能仍已打开。请点「立即验证」确认结果，或「切回支付页」后重新下单。';
            setProgress(timeoutText, ['focus-pay', 'verify']);
            showPersistentPaymentProgress('等待支付核验已超过 20 分钟，请点「立即验证」或切回支付页重新下单。');
            announce(timeoutText);
        }
    }, 15000);
    window.setInterval(check, 5 * 60 * 1000);
    void check();
})();
