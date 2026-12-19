# Inari 运行镜像：AstrBot 框架 + Inari 自研核心依赖
FROM soulter/astrbot:latest

ARG PIP_INDEX_URL=https://pypi.org/simple

USER root
COPY requirements.txt /tmp/inari-requirements.txt
RUN pip install --no-cache-dir --index-url "${PIP_INDEX_URL}" -r /tmp/inari-requirements.txt

COPY system /app/system
COPY docker/astrbot/entrypoint.sh /app/entrypoint.sh
COPY docker/astrbot/seed_config.py /app/scripts/seed_astrbot_config.py
RUN chmod +x /app/entrypoint.sh

ENV INARI_HOME=/app \
    INARI_HTTP_PORT=8080 \
    PYTHONUNBUFFERED=1

EXPOSE 8080 6185

ENTRYPOINT ["/usr/bin/tini", "-s", "--", "/app/entrypoint.sh"]
CMD ["python", "main.py"]
