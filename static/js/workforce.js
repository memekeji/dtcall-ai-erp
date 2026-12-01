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
