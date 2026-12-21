FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/data
# An export is tens of megabytes built in one go: keep freed memory instead of handing it back
# to the system and faulting it in again on the next export.
ENV MALLOC_MMAP_THRESHOLD_=33554432 MALLOC_TRIM_THRESHOLD_=1073741824 MALLOC_TOP_PAD_=134217728
WORKDIR /app
COPY exposure ./exposure
RUN mkdir -p /data
CMD ["python", "-m", "exposure"]
