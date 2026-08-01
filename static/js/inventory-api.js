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

    window.inventoryExportCsv = function (filename, headers, rows) {
        function escapeCell(value) {
            var text = value === null || value === undefined ? '' : String(value);
            return '"' + text.replace(/"/g, '""') + '"';
        }

        var lines = [headers.map(escapeCell).join(',')];
        rows.forEach(function (row) {
            lines.push(row.map(escapeCell).join(','));
        });

        var blob = new Blob(['\ufeff' + lines.join('\r\n')], {
            type: 'text/csv;charset=utf-8',
        });
        var link = document.createElement('a');
        link.href = URL.createObjectURL(blob);
        link.download = filename;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(link.href);
    };
})(window.jQuery);
