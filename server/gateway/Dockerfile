# 게이트웨이(모델 호출 기록) — compose 의 gateway 서비스가 이 폴더로 빌드한다
FROM python:3.12-slim
RUN pip install --no-cache-dir "fastapi==0.115.6" "uvicorn==0.34.0" "httpx==0.28.1"
WORKDIR /app
COPY __init__.py app.py /app/gateway/
ENV GATEWAY_DB=/logs/gateway.db GATEWAY_UPSTREAM=http://llm:8000
EXPOSE 8000
CMD ["uvicorn", "gateway.app:from_env", "--factory", "--host", "0.0.0.0", "--port", "8000"]
