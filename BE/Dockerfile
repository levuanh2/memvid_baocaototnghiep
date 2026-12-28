# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183

# =========================================================================
# Stage 1 — builder: cài Python deps vào venv + tải sẵn model embedding.
# Toàn bộ thứ "nặng lúc build" (pip, download model) nằm ở stage này và
# KHÔNG đi vào image cuối ngoài venv + model đã build.
# =========================================================================
# Base and frontend are pinned by digest (OCI index; linux/amd64 manifest is
# sha256:807598ca5fc229ee3c3df79960185d05138befcd43ebc337d0a0ac3d19612285, Python 3.11.18,
# Debian trixie). Change them only together with requirements.lock.txt.
FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34 AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

# venv riêng để stage 2 chỉ cần COPY nguyên thư mục.
RUN python -m venv /opt/venv

# Hash-locked install: installer first, then the complete closure, no resolver, no network
# build backends, then a consistency check. requirements.txt is NOT used here.
COPY requirements-bootstrap.lock.txt requirements.lock.txt ./
RUN python -m pip install --require-hashes --no-deps -r requirements-bootstrap.lock.txt \
    && python -m pip install --require-hashes --no-deps --no-build-isolation -r requirements.lock.txt \
    && python -m pip check

# KHÔNG pre-bake model embedding vào image nữa:
# - Bản cũ bake all-MiniLM-L6-v2 (~90MB) — SAI model: runtime (late chunking,
#   mặc định ON) dùng BAAI/bge-m3. MiniLM baked = dead weight, bge-m3 vẫn phải
#   tải lúc boot đầu.
# - Bake bge-m3 (~2.3GB) vào image thì quá nặng (image phình, mỗi rebuild kéo lại).
# → Chiến lược: HF cache trên volume `hf_cache` (docker-compose mount
#   /root/.cache/huggingface cho cả backend/llm-gateway/mindmap-service/rq-worker).
#   bge-m3 tải MỘT lần ở boot đầu rồi tồn tại qua restart/rebuild. Muốn seed
#   trước (offline env): chạy 1 lần
#   docker compose run --rm backend python -c "from app.domains.ingest.late_chunk import get_late_chunk_encoder; get_late_chunk_encoder().warmup()"

# =========================================================================
# Stage 2 — runtime: base slim + chỉ thư viện hệ thống cần khi CHẠY,
# copy venv + model từ builder, copy source, sinh gRPC stub.
# =========================================================================
FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34 AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    DATA_DIR=/app

# Runtime libs: tesseract (OCR ảnh tài liệu), curl (healthcheck).
# libgl/glib/libsm/libxext + ffmpeg đã bỏ cùng lớp lưu trữ QR/video (Phase 0).
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-vie \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Lấy môi trường Python đã cài sẵn từ builder. (Model embedding KHÔNG bake —
# xem chú thích ở builder stage: bge-m3 sống trên volume hf_cache.)
COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY . .

# Sinh gRPC stub trong image (gen/ bị .dockerignore loại khỏi context) + tạo data dirs.
RUN python scripts/build_proto.py \
    && mkdir -p /app/index /app/memory /app/input_docs

EXPOSE 8080

# Mặc định chạy monolith (Flask). docker-compose override `command:` cho
# llm-gateway (python -m services.llm_gateway.server) và mindmap-service.
# `exec` so gunicorn, not sh, is PID 1 and receives docker stop's SIGTERM
# (L-M1-6: with plain `sh -c` the signal never reached gunicorn and every stop
# ended in SIGKILL). Drain hooks live in gunicorn.conf.py; keep compose's
# stop_grace_period above GUNICORN_GRACEFUL_TIMEOUT.
CMD ["sh", "-c", "exec gunicorn -c gunicorn.conf.py -w 1 -k gthread --threads ${GUNICORN_THREADS:-4} -b 0.0.0.0:${PORT:-8080} --timeout ${GUNICORN_TIMEOUT:-300} --graceful-timeout ${GUNICORN_GRACEFUL_TIMEOUT:-30} app.main:app"]
