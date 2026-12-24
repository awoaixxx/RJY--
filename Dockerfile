FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8899 \
    TZ=Asia/Shanghai

WORKDIR /app

# Optional tzdata so TZ=Asia/Shanghai takes effect inside slim image
RUN apt-get update && apt-get install -y --no-install-recommends tzdata \
    && ln -snf "/usr/share/zoneinfo/${TZ}" /etc/localtime \
    && echo "${TZ}" > /etc/timezone \
    && rm -rf /var/lib/apt/lists/*

COPY app.py ./
COPY rjy/ ./rjy/

RUN mkdir -p /app/data/files /app/data/work /app/data/cache

VOLUME ["/app/data"]
EXPOSE 8899

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python3 -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT','8899') + '/login', timeout=4).read()" || exit 1

CMD ["python3", "app.py"]
