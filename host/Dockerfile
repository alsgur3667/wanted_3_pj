# 서버 호스트(팀 채팅) — server/compose.yml 의 host 서비스가 이 폴더로 빌드한다(배포 묶음 안 server/host/).
# 이미지 OCR(paddle, 약 1GB)은 넣지 않는다: 서버 호스트는 PC 파일 정리를 켜지 않는다
FROM python:3.12-slim
# 회의 녹음 받아쓰기: 녹음을 30초 조각(16kHz wav)으로 자른다
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
# sherpa-onnx: 회의 녹음 화자 구분(CPU). 모델은 compose 가 /models/diarize 로 붙인다
RUN pip install --no-cache-dir "fastapi==0.146.0" "uvicorn==0.54.0" "openai==3.35.1" "pyyaml==6.0.3" \
    "python-dotenv==1.2.4" "httpx==0.28.1" "pymupdf==2.0" "defusedxml==0.7.1" "sherpa-onnx==2.0.1" "numpy==2.3.5"
WORKDIR /app/host
COPY . /app/host
EXPOSE 8000
CMD ["python", "-m", "agent_host"]
