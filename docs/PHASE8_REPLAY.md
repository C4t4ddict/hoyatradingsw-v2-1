# Phase 8 유사 구간 추정과 복리 비교

- P81 직전 7일을 4시간씩 나눈다. 직전 4시간 수익률과 고저폭이 현재와 가장 비슷한 과거 12개 구간의 다음 4시간을 사용한다. 모든 결과는 신호 시점에 확정돼 있어야 한다. 방향별 가격 기준 MAE 중앙값이 MFE 중앙값보다 크면 보류한다.
- P82 기준은 Phase 7 연구 설정이다. BTC와 XRP는 −3%와 0.5%p, ETH는 −5%와 1%p를 쓴다. 추세, 단기 확인, 유사 구간 심사 순으로 누적 비교한다. 수익 추적은 +10%부터 시작하며, 손실 예산 0.25%와 비용을 유지한다.
- P83 동일 기간을 시점별로 합산해 낙폭을 구한다. 기존 정밀 재생의 1분봉 창을 모든 실험에 동일하게 적용하고 추가 돌파가 발생한 경우 추가 검증한다. 거래, 미체결, 필터 판정과 손익을 대조한다.

```mermaid
flowchart LR
 A[기존 신호] --> B[상위 추세와 가격대]
 B --> C[단기 방향 및 유동성]
 C --> D[과거 12개 경로]
 D --> E[지정가 진입]
 E --> F[기존 수익 추적]
```

## 실행과 적용

기존 data/quarter에 Phase 7 원본, 5분봉, phase7/journal.csv와 phase7/minute.csv가 필요하다. 저장소 루트에서 실행한다.

```sh
python -m research.phase8_history
python -m research.phase8
```

data/quarter/phase8에 거래 원장, 전체 신호 심사, 주문, 5분봉 민감도와 평가 곡선이 저장된다. 기존 1분봉이 없으면 공개 시세를 가져온다. 워커의 기본 동작은 바뀌지 않는다. 다음 명령은 각각 별도로 실행하는 BTC 모의 옵션이다.

```sh
python range_worker.py --phase8-stage trend
python range_worker.py --phase8-stage confirm
python range_worker.py --phase8
```

실시간 워커는 기존 ATR 손절과 실시간 펀딩 추정치를 유지한다. 연구 계좌는 Phase 7의 종목별 고정 손절 후보와 당시 알려진 직전 펀딩을 사용한다. 세 종목은 독립 계좌다. [분석 보고서](phase8/Phase8.md) · [Word](phase8/Phase8.docx)
