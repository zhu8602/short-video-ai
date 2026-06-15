FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN set -eux; \
    sed -i \
        -e 's|http://deb.debian.org/debian|http://mirrors.aliyun.com/debian|g' \
        -e 's|http://deb.debian.org/debian-security|http://mirrors.aliyun.com/debian-security|g' \
        -e 's|https://mirrors.tuna.tsinghua.edu.cn/debian|http://mirrors.aliyun.com/debian|g' \
        -e 's|https://mirrors.tuna.tsinghua.edu.cn/debian-security|http://mirrors.aliyun.com/debian-security|g' \
        /etc/apt/sources.list.d/debian.sources; \
    apt-get -o Acquire::Retries=5 -o Acquire::http::Timeout=60 update; \
    apt-get -o Acquire::Retries=5 -o Acquire::http::Timeout=60 install -y --no-install-recommends \
        build-essential \
        curl \
        ffmpeg \
        git \
        libgl1 \
        libglib2.0-0 \
        libgomp1 \
        libsm6 \
        libxext6 \
        libxrender1; \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
# Install CPU-only paddlepaddle first to avoid pulling NVIDIA/CUDA packages
RUN python -m pip install --upgrade pip setuptools wheel \
    && pip install paddlepaddle==2.6.2 -f https://www.paddlepaddle.org.cn/whl/linux/mkl/avx/stable.html \
    && pip install -r requirements.txt

COPY . .

RUN mkdir -p /app/data/input /app/data/qianchuan /app/data/analyzed /app/logs

EXPOSE 9000

CMD ["python", "scripts/start_api.py", "--host", "0.0.0.0", "--port", "9000"]
