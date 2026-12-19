# Phase 20 다종목 복리 계좌와 노출 제어

- P2001 동시 위험과 상관관계를 제한하고 세 종목 및 확대 계좌의 복리 성과와 거래일지를 비교한다.
- P2002 3,000 USDT 공용 계좌에서 건당 0.15%, 동시 위험 0.5%, 증거금 20%를 적용한다. 진입 전 96개 수익률의 상관과 방향을 반영하며 직전 정보로 주문을 먼저 예약한다.
- P2003 연구용 재생에만 적용한다. 운영 기본값과 인증 주문 경로는 유지한다.

## 재생과 검산

기존 Phase 7의 data/quarter 캐시, Phase 13의 data/walk14 기본 3종목 JSONL과 Phase 17의 기존 성과 CSV가 필요하다. 추가 종목은 Binance 공개 월별·일별 5분봉과 펀딩 이력을 사용한다. 인증 주문과 별개로 아래 순서로 실행한다.

```sh
python -m research.fetch20
python -m research.prep20
python -m research.exit_study
python -m research.multi_study
python -m research.shared_stress
python -m research.verify_compound
```

결과는 data/walk14/phase20에 생성된다. [분석 보고서](phase20/Report.md)와 함께 해석한다.

- independent.csv와 shared.csv는 각각 독립 및 공용 계좌다. ret는 연결 복리 수익률, dd는 15분 종가 평가액 최대 낙폭의 절댓값, stop_pct는 최종 사유가 stop인 비율이다. Q1~Q12는 2023년 9월부터 UTC 3개월 단위다. 91D의 Q1은 비교 기간 전체다.
- 각 _journal.csv는 period, strategy, number 조합으로 구별한다. side 1은 롱, -1은 숏이다. 시각은 체결을 판정한 하위 봉 시작 KST다. entry와 price는 진입과 청산 가격, before는 진입 예산 산정 기준, loss는 초기 손절 폭(%), roi는 증거금 순수익률(%), cash는 청산 후 분기 내 실현 잔고다. gross에서 entry_fee, exit_fee, slip, funding을 빼면 pnl이다.
- by_coin.csv는 분기 초기화 기준 단순 합산이다. stress.csv는 공용 3종목의 비용 25% 추가(costly), 5bp 추가 관통(deep), 복합(combined) 결과다.
- 손절 외의 사유는 guard(단계 보호), trail(추적), shock(급변), target(횡보 목표), timeout(시간), break(추세 이탈), end(구간 종료)다. 원장별 분기, 종목 및 시간순 잔고와 수수료를 검산한다.
- 공용 계좌는 전 봉 평가액과 잔고 중 작은 값으로 크기를 정한다. 동시에 나온 주문은 진입 전 추정 순기대값 순서로 예약하고 동률이면 종목명 순이다. 횡보 전용 주문은 별도 추정치가 없어 후순위다. 과거 상관 자료가 부족하면 동시 보유하지 않는다.
- 추가 종목은 ETH의 손절과 추적 폭을 공통 적용한다. 분기 첫 16봉의 고저점 자료가 부족하면 기본 손절을 유지하고 횡보 전략은 첫 96봉을 대기한다. 91일 필터용 직전 분기 말부터 최근 구간 시작까지는 추가 표본이 없다.
