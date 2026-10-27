# 받아쓰기(STT) 엔진 비교

설계: [회의 서기 설계 «성능 비교»](../../superpowers/specs/2026-10-27-meeting-stt-design.md). 같은 녹음을 엔진마다 받아써서 글자 오류율 · 처리 시간을 나란히 잰다. 기본 엔진(지금 turbo)은 이 결과로 다시 정한다.

| 파일 | 뜻 |
|---|---|
| [engines.yaml](engines.yaml) | 비교할 엔진(이름 · 주소 · 모델). 키는 환경 변수 이름(`api_key_env`)만 적는다 |
| [meetings/](meetings/README.md) | 녹음용 회의 대본 5개 · 받아쓰기 정답 글(`.ref.txt`) · 정답 회의록 |
| `../results/stt-<날짜-시각>.json · .md` | 비교 결과. 실행마다 새로 만들고 덮어쓰지 않는다 |

## 재는 순서

1. 녹음을 `local/stt/` 에 둔다(저장소에 올라가지 않는다). 대본 녹음은 이름을 `01-coupon.m4a` 처럼 대본과 맞춘다.
2. 정답 글은 `local/stt/<이름>.ref.txt` 가 있으면 그것을, 없으면 `meetings/<이름>.ref.txt` 를 쓴다. 대본과 다르게 읽은 곳이 있으면 `local/stt/` 쪽에 고친 정답 글을 둔다.
3. 서버에서 엔진을 켜기 전에 이슈 #97 에 «시작» 댓글을 남긴다. 다른 엔진(large-v3 · speaches)은 같은 `stt` 자리에 바꿔 올리므로 한 번에 하나씩 잰다.
4. 내 PC 에서 터널을 열고(`python server/ops.py tunnel stt`) 잰다.
   ```
   python scripts/compare_stt.py --only turbo --gpu-note "GPU 1 <nvidia-smi 값>" --upload http://127.0.0.1:8240
   ```
5. 끝나면 엔진을 끄고(`python server/ops.py down stt`) #97 에 «종료»를 남긴다.
6. 새로 생긴 `docs/tests/results/stt-*.json · .md` 를 커밋한다. 대시보드 «받아쓰기» 화면에서 실행끼리 비교한다.

## 지표

| 지표 | 뜻 |
|---|---|
| CER(글자 오류율) | 정답 글과 비교해 틀린 · 빠진 · 더한 글자 수 ÷ 정답 글자 수. 공백 · 문장부호는 뺀다. 한국어는 띄어쓰기가 흔들려 단어 대신 글자로 잰다 |
| 처리 시간 비율 | 받아쓰는 데 걸린 시간 ÷ 녹음 길이. 0.05 면 30분 녹음을 1분 30초에 받아쓴다 |
| 실패 조각 | 엔진이 오류로 답한 30초 조각 수. 회의록에서는 «확인 필요»로 남는다 |
| GPU 메모 | 엔진을 올린 뒤 `nvidia-smi` 로 잰 값을 `--gpu-note` 로 적는다 |

결과 파일 머리에 커밋 해시 · 엔진 · 녹음 · GPU 메모가 들어가, 나중에 어떤 조건에서 잰 값인지 다시 볼 수 있다.

## 회의록 자동 채점

받아쓴 글 고정본(`meetings/NN-이름.transcript.yaml`)을 회의 정리 노드에 넣어 정답(`meetings/NN-이름.gold.yaml`)과 비교한다. STT 를 켜지 않고, 실제 이슈를 만들지 않는다(시나리오 실행기의 가짜 GitHub).

```
SCENARIO_API_KEY=… SCENARIO_MODEL=gpt-5.6-luna SCENARIO_REASONING_EFFORT=none \
  python scripts/eval_meeting.py --label <이름> --runs 3            # 녹음 5개 × 3번
python scripts/eval_meeting.py --label <이름> --rescore <결과.json>   # 모델 없이, 저장된 회의록을 지금 규칙으로 다시 채점
```

- 틀린 항목 = 빠짐 + 칸 틀림 + 두 칸에(결정 · 보류) + 담당 틀림 + 지어낸 할 일 + 없던 결정
- 담당: 녹음에서 이름이 불리지 않은 할 일은(`owner_named: false`) «확인 필요» · «화자 N» · 담당 없음도 맞다. 다른 이름이면 틀림
- 결과: `docs/tests/results/meeting-eval-<날짜-시각>-<label>.json · .md`(회의록 · 할 일 원문 포함). 덮어쓰지 않는다
- 사람 판정과의 차이(10/27): 3차 회의록 사람 10 ↔ 채점기 8, 2차 사람 12 ↔ 채점기 11. 차이는 제목 같은 정답 밖 항목이다
- 팀 기준(10/27 결정 A): 일은 정했고 사람만 미룬 것(«담당자 정해지면 하자» · «누가 할지는 다음 회의에서»)은 보류가 아니라 **할 일(담당 확인 필요)**이다. 정답 YAML(02 마케팅 안내 · 05 사례 조사)이 이 기준이고, `minutes.py` 도 그런 보류를 할 일로 옮긴다
