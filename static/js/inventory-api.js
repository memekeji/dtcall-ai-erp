// Shared request setup for standalone inventory templates.
(function ($) {
    'use strict';

    if (!$) {
        return;
    }

    function csrfToken() {
        var match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]*)/);
        return match ? decodeURIComponent(match[1]) : '';
    }

    $.ajaxSetup({
        beforeSend: function (xhr, settings) {
            var method = (settings.type || 'GET').toUpperCase();
            if (!/^(GET|HEAD|OPTIONS|TRACE)$/.test(method)) {
                xhr.setRequestHeader('X-CSRFToken', csrfToken());
            }
        }
    });
})(window.jQuery);
