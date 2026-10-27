# 시나리오 실행 결과

`scripts/run_scenarios.py`가 남기는 결과다. 한 번 돌릴 때마다 `<날짜-시각>-<label>.json`(전체 기록)과 `.md`(사람이 읽는 표 · 답)가 생긴다.

```bash
# 모델 주소 · 키 · 이름은 환경 변수로(키는 기록에 남지 않는다)
SCENARIO_BASE_URL=… SCENARIO_API_KEY=… SCENARIO_MODEL=… \
  uv run --no-project --with pyyaml --with fastapi --with openai --with python-dotenv --with httpx \
  --with pymupdf --with defusedxml python scripts/run_scenarios.py --label <모델-설명> [--upload http://127.0.0.1:8240]
```

- 채점: 의도 · 노드 · 승인 카드 여부 · 결과(되물음 · 오류 · 무응답) · 반드시 들어갈 말 · 나오면 안 되는 말. 코드로 못 재는 것은 각 시나리오의 «사람이 볼 것»을 `.md`에서 확인한다
- 같은 시나리오를 바꾸기 전 · 후로 돌려 비교한다(`--flow legacy`는 흐름 끔). 결과에 노드 지시문 판(`node@판`)이 남는다
- `--upload`: 터널로 연 운영 대시보드에 결과를 올린다(«시나리오» 화면)
- 받아쓰기 엔진 비교(`scripts/compare_stt.py`)의 결과도 여기에 `stt-<날짜-시각>.json · .md` 로 남는다. 방법 · 지표는 [docs/tests/stt/README.md](../stt/README.md), 대시보드는 «받아쓰기» 화면
