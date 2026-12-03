(() => {
    const options = document.getElementById('deployment-options');
    if (!options || window.top !== window && document.getElementById('deployment-consent')) return;
    const statusURL = options.dataset.statusUrl;
    const csrf = options.elements.csrfmiddlewaretoken.value;
    const consent = document.getElementById('deployment-consent');
    const message = document.getElementById('deployment-message');
    const notice = document.getElementById('deployment-status');
    const statusLabel = document.querySelector('[data-deployment-label]');
    const readOnlyMessages = {
        expired: '官网授权期限已到。请由管理员使用部署 UUID 办理续期。',
        revoked: '官网授权已失效。请由管理员联系官网。',
        offline_expired: '超过 10 天未能验证官网授权。恢复联网后将自动重试。',
        clock_rollback: '系统时间异常。校准服务器时间后，请重新验证授权。',
        invalid_license: '本地授权签名不可用，请重新验证。',
    };
    let active = false;
    let lastNotice = '';
    function showStatus(state) {
        const text = readOnlyMessages[state.status];
        if (notice) notice.hidden = !text;
        if (statusLabel) statusLabel.textContent = text || (state.status === 'active' ? '授权有效' : '首次验证等待中');
        const uuid = document.querySelector('[data-deployment-uuid]');
        if (uuid && state.uuid) uuid.textContent = state.uuid;
        if (state.needsChoice && consent && !consent.open && !message?.open) consent.showModal();
        if (text && text !== lastNotice && message && !message.open && !consent?.open) {
            document.getElementById('deployment-message-text').textContent = text;
            message.showModal();
            lastNotice = text;
        } else if (!text) {
            lastNotice = '';
            if (message?.open) message.close();
        }
    }
    async function check() {
        if (active) return;
        active = true;
        try {
            const response = await fetch(statusURL, { cache: 'no-store', signal: AbortSignal.timeout(5000) });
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
    window.setInterval(check, 5 * 60 * 1000);
    void check();
})();
