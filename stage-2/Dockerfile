FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/data
WORKDIR /app
COPY exposure ./exposure
RUN mkdir -p /data
CMD ["python", "-m", "exposure"]
