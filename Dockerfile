FROM python:3.11-slim

ARG PIP_INDEX_URL=https://pypi.org/simple

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir --index-url "${PIP_INDEX_URL}" -r requirements.txt

COPY start_clean.py ./
COPY system ./system
COPY frontend ./frontend

# 只需读取代码；运行期数据与共享目录由 Compose 挂载。
USER 1000:1000

EXPOSE 8080

CMD ["python", "start_clean.py"]
