# 시나리오 실행 결과

`scripts/run_scenarios.py`가 남기는 결과다. 한 번 돌릴 때마다 `<날짜-시각>-<label>.json`(전체 기록)과 `.md`(사람이 읽는 표 · 답)가 생긴다.

```bash
# 모델 주소 · 키 · 이름은 환경 변수로(키는 기록에 남지 않는다)
SCENARIO_BASE_URL=… SCENARIO_API_KEY=… SCENARIO_MODEL=… \
  uv run --no-project --with pyyaml --with fastapi --with openai --with python-dotenv --with httpx \
  python scripts/run_scenarios.py --label <모델-설명>
```

- 채점: 의도 · 노드 · 승인 카드 여부 · 반드시 들어갈 말 · 나오면 안 되는 말. 코드로 못 재는 것은 각 시나리오의 «사람이 볼 것»을 `.md`에서 확인한다
- 같은 시나리오를 바꾸기 전 · 후로 돌려 비교한다(`--flow legacy`는 예전 흐름)
