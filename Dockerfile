FROM docker:27-cli AS docker_cli

FROM python:3.11-slim

# 环境变量设置
ENV PYTHONDONTWRITEBYTECODE 1
ENV PYTHONUNBUFFERED 1
ENV DJANGO_SETTINGS_MODULE dtcall.settings

# 设置工作目录
WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y \
    build-essential \
    libpq-dev \
    postgresql-client \
    default-mysql-client \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Only the internal update-agent receives Docker socket access. Keeping the CLI
# in this image allows that dedicated service to run Docker Compose on the host.
COPY --from=docker_cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker_cli /usr/local/libexec/docker/cli-plugins/docker-compose /usr/local/libexec/docker/cli-plugins/docker-compose

RUN groupadd --system dtcall && \
    useradd --system --gid dtcall --create-home --home-dir /home/dtcall dtcall

# 安装 Python 依赖
COPY requirements.txt /app/
RUN pip install --upgrade pip && \
    pip install -r requirements.txt

# 复制项目代码
COPY . /app/

# 启动脚本
COPY docker-entrypoint.sh /app/
RUN mkdir -p /app/media /app/staticfiles /app/backups && \
    chmod +x /app/docker-entrypoint.sh && \
    chown -R dtcall:dtcall /app

ENV HOME=/home/dtcall
USER dtcall

# 暴露端口
EXPOSE 8000
EXPOSE 9090

# 启动命令
ENTRYPOINT ["/app/docker-entrypoint.sh"]
