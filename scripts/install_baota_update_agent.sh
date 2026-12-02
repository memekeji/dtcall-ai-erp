#!/usr/bin/env bash
set -euo pipefail

fail() { printf '%s\n' "$*" >&2; exit 1; }
[[ $# == 6 ]] || fail 'Usage: install_baota_update_agent.sh PROJECT_ROOT PYTHON WEB_USER GUNICORN_PID_FILE HOST PORT'
[[ $EUID == 0 ]] || fail 'Run once as the host administrator.'
project=$1 python=$2 web_user=$3 pid_file=$4 host=$5 port=$6
for path in "$project" "$python" "$pid_file"; do
    [[ $path =~ ^/[A-Za-z0-9_./-]+$ ]] || fail 'Paths must be absolute and contain no spaces or special characters.'
done
[[ $web_user =~ ^[a-z_][a-z0-9_-]*$ ]] || fail 'Invalid Web user.'
[[ $(id -u "$web_user") != 0 ]] || fail 'The update executor must run as the non-root Web user.'
[[ $host =~ ^[A-Za-z0-9.-]+(:[0-9]{1,5})?$ ]] || fail 'Invalid health check Host.'
[[ $port =~ ^[0-9]{1,5}$ ]] && (( 10#$port > 0 && 10#$port <= 65535 )) || fail 'Invalid health check port.'
project=$(realpath -e -- "$project")
[[ $project =~ ^/[A-Za-z0-9_./-]+$ && $project != / && -f $project/manage.py && -x $python ]] || fail 'Project or Python does not exist.'
socket="$project/runtime/updater/baota/agent.sock"
[[ ${#socket} -lt 108 ]] || fail 'Project path is too long for its private Unix socket.'
command -v rsync >/dev/null || fail 'Install rsync on the host first.'
[[ -f $project/apps/system/management/commands/run_baota_update_agent.py ]] || fail 'Install a DTCall source release containing the Baota executor first.'
sudo -u "$web_user" -- test -r "$project/.env" || fail 'The Web user cannot read this project .env.'
sudo -u "$web_user" -- test -w "$project" || fail 'The Web user cannot write this project directory.'
sudo -u "$web_user" -- test -r "$pid_file" || fail 'Configure the Gunicorn master pidfile in Baota and start the project first.'
(
    cd "$project"
    sudo -u "$web_user" -- "$python" "$project/manage.py" run_baota_update_agent \
        --pid-file "$pid_file" --health-host "$host" --health-port "$port" --check-target
)

key=$(printf '%s' "$project" | sha256sum | cut -c 1-16)
unit="dtcall-baota-update-${key}.service"
install -m 0644 /dev/stdin "/etc/systemd/system/$unit" <<EOF
[Unit]
Description=DTCall Baota update executor ($project)
After=network.target

[Service]
Type=simple
User=$web_user
WorkingDirectory=$project
ExecStart=$python $project/manage.py run_baota_update_agent --pid-file $pid_file --health-host $host --health-port $port
Restart=always
RestartSec=5
UMask=0077
NoNewPrivileges=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable "$unit"
systemctl restart "$unit"
for (( attempt=0; attempt<20; attempt++ )); do
    if [[ -S $project/runtime/updater/baota/agent.sock ]] && systemctl is-active --quiet "$unit"; then
        printf '%s\n' "Enabled $unit"
        exit 0
    fi
    sleep 1
done
fail "Executor not ready. Check: journalctl -u $unit -n 80 --no-pager"
