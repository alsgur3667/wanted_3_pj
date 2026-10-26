# 운영 대시보드 — compose 의 dashboard 서비스가 이 폴더로 빌드한다
FROM python:3.12-slim
RUN pip install --no-cache-dir "fastapi==0.115.6" "uvicorn==0.34.0" "httpx==0.28.1"
WORKDIR /app
COPY __init__.py app.py sources.py /app/dashboard/
COPY static /app/dashboard/static
ENV DASH_LOGS=/logs DASH_GATEWAY=http://gateway:8000
EXPOSE 8000
CMD ["uvicorn", "dashboard.app:from_env", "--factory", "--host", "0.0.0.0", "--port", "8000"]
