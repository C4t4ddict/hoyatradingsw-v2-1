# Phase 22-3 72시간 목표와 위험 예산 전진 검증

- P2231 목표 달성률·손실 확률·최악 구간·낙폭·복리 성과로 위험 예산을 비교하고 원장과 보고서를 검산한다.
- P2232 직전 분기 6개 후보의 수익률 − 최대 낙폭 + 최악의 72시간 수익률 + 목표 달성률 − 0.02 × 손실 구간 비율로 다음 분기 전략을 고른다. 첫 분기는 Hour 0.10%로 시작하고 91일은 직전 6~8월 선택을 고정한다.
- P2233 연구용 재생에만 적용한다. 운영 기본값과 인증 주문 경로는 유지한다.

## 재현과 산출물

프로젝트 가상환경에서 Phase 21의 월간 대상 20개와 5분봉·펀딩·평가액 자료를 유지한 뒤 아래 순서로 실행한다. 비교용 기존 3종목은 Phase 7 및 Phase 13의 캐시도 사용한다.

```sh
python -m research.hour_cost
python -m research.entry_pattern
python -m research.risk_target
```

결과 경로는 data/target72/phase22다. cost는 왕복 거래비용 실험, filter는 신호별 검증, risk는 최종 대조군·기본 위험·가변 위험·스트레스 결과다. filter 거래는 risk의 Hour·Pattern과 중복되므로 제출용 원장은 risk 및 cost로 구분한다. 개별 시나리오를 합쳐 독립 표본으로 해석하지 않는다.

- Hour와 Pattern의 숫자 5와 10은 계좌 위험 0.05%와 0.10%이며 숫자가 없으면 0.15%다. Pattern10bpCost는 계좌 위험 0.15%에 왕복 비용 10bp를 적용한 별도 가정이다.
- 직전 분기 평가 점수의 단위는 %p다. 수익률과 72시간 목표 달성률을 더하고 낙폭 크기와 최악 손실을 반영한 다음 손실 구간 비율에 0.02를 곱해 차감한다. 동일 점수는 같은 유형의 낮은 예산부터 비교한다. 첫 분기는 사전에 지정한 Hour10이다.
- Walk는 선택 당시 이후의 평가액을 보지 않는다. WalkStress는 기본 조건에서 선택한 전략을 동일하게 유지한다. 비용 민감도 비교에서 필터는 원래 비용으로 학습한 예측을 고정한다. 스트레스 조건은 왕복 비용 15bp에 5bp 추가 관통이다.
- journal.csv의 period와 strategy로 구분한다. entry_kst와 exit_kst는 판정 봉 시작 시각이고 side는 1 롱, -1 숏이다. gross에서 entry_fee·exit_fee·slip·funding을 차감하면 pnl이다. cash는 분기 간 연결 실현 잔고다. loss와 activation 및 roi는 증거금 기준 %다.
- summary.csv에서 dd는 양수로 표시한 낙폭 크기다. stop_pct는 종료 사유가 stop인 비율이다. rolling_3Y와 rolling_91D는 15분 간격 72시간 수익률이고 blocks는 비중복 구간별 결과다. 목표는 평가액 기준으로만 사용하며 미달해도 증액하지 않는다.
- [분석 보고서](phase22/Report.md)
