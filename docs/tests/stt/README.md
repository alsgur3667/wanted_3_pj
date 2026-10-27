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
