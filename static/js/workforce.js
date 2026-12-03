document.querySelectorAll('a[data-record-editor]').forEach((link) => {
  link.addEventListener('click', (event) => {
    if (!window.layui || !window.DTCallCommon?.openRightPopup || event.button !== 0 ||
        event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const url = new URL(link.href);
    url.searchParams.set('drawer', '1');
    window.layui.use('layer', () => {
      window.DTCallCommon.openRightPopup(window.layui.layer, link.dataset.recordEditor, url.href, {
        width: `${Math.min(720, window.innerWidth)}px`,
        onClose: () => window.location.reload(),
      });
    });
  });
});

function closeRecordEditor() {
  if (window.parent === window) return false;
  try {
    const layer = window.parent.layui?.layer;
    const index = layer?.getFrameIndex(window.name);
    if (!index) return false;
    layer.close(index);
    return true;
  } catch {
    return false;
  }
}

document.querySelectorAll('[data-editor-close]').forEach((link) => {
  link.addEventListener('click', (event) => { if (closeRecordEditor()) event.preventDefault(); });
});
if (document.querySelector('[data-editor-saved]')) closeRecordEditor();

document.querySelectorAll('form[data-locate]').forEach((form) => {
  let ready = false;
  let pending = false;
  form.addEventListener('submit', (event) => {
    if (ready) return;
    event.preventDefault();
    if (pending) return;
    pending = true;
    const feedback = form.querySelector('[role="status"]');
    const submitter = event.submitter;
    function submit(position) {
      const data = {device_at: new Date(position?.timestamp || Date.now()).toISOString()};
      if (position) {
        data.latitude = position.coords.latitude;
        data.longitude = position.coords.longitude;
        data.accuracy = position.coords.accuracy;
      }
      for (const [name, value] of Object.entries(data)) {
        const field = document.createElement('input');
        field.type = 'hidden';
        field.name = name;
        field.value = value;
        form.append(field);
      }
      ready = true;
      form.requestSubmit(submitter || undefined);
    }
    function locationFailed() {
      pending = false;
      if (form.dataset.locate === 'optional') {
        submit(null);
      } else {
        feedback.textContent = '无法获取定位。请使用 HTTPS 并允许此站点定位后重试。';
      }
    }
    feedback.textContent = '正在获取定位…';
    if (navigator.geolocation) {
      navigator.geolocation.getCurrentPosition(submit, locationFailed, {timeout: 10000, enableHighAccuracy: true});
    } else {
      locationFailed();
    }
  });
});
