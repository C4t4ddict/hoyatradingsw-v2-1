# Phase 21-5 72시간 순익 목표와 공용 복리 성과 검증

- P2151 공용 위험 한도에서 기간별 5% 달성률과 거래 원장을 검산하고 보고한다.
- P2152 15분 단위 72시간 수익률과 비중복 구간 수익률을 비용 차감 평가액에서 계산한다. 같은 진입 후보군에서 돌파·시간봉·순환·목표 조절을 비교한다.
- P2153 연구용 재생에만 적용한다. 운영 기본값과 인증 주문 경로는 유지한다.

## 재현 순서

기존 대조군은 Phase 13의 BTC·XRP·ETH JSONL 및 Phase 7의 91일 캐시를 사용한다. 프로젝트 가상환경에서 실행한다. 원본 시세와 인증 정보는 커밋하지 않는다.

```sh
python -m research.futures_universe
python -m research.archived_daily
python -m research.universe72
python -m research.target72
python -m research.audit72
```

data/target72에 연구 결과를 저장한다. 거래소 보관 목록과 종목 분류가 변경될 수 있으므로 이번 분석의 월간 대상은 monthly.json으로 고정했다. 재검증할 때 기존 일봉 캐시와 지정 월의 원본 아카이브를 보존한다.

- summary.csv는 전략별 15분 평가액에서 계산한 성과다. dd는 낙폭 크기, hit_pct는 288단계 수익률이 5% 이상인 구간 비율, block_hits는 시작점부터 72시간마다 측정한 달성 건수다.
- journal.csv의 period와 strategy로 시나리오를 구별한다. entry_kst와 exit_kst는 체결을 판정한 봉의 시작 시각이며 side는 롱 1과 숏 -1이다. loss와 activation은 증거금 기준 %다. gross에서 entry_fee, exit_fee, slip, funding을 빼면 pnl이다. cash는 분기 간 연결한 청산 후 실현 잔고다.
- blocks.csv는 비중복 72시간별 평가액과 수익률, coins.csv는 종목별 합산 손익이다. coverage.csv는 지수 제외 후보군별 일봉 수와 선택된 월 수, selection.csv는 UTC 일자별 상위 8개와 해당 월의 거래대금 상위 20개다. day_utc는 유닉스 일수이며 day_kst는 UTC 자정을 한국 시각으로 변환했다.
- T10, EdgeOnly, TrendSwing은 기존 공용 3종목 대조군이다. Breakout, Hour, Rotate, Adaptive, Full의 접미사 3은 같은 신호의 고정 3종목 비교, _stress는 비용 25% 추가와 지정가 5bp 추가 관통 조건이다. 새 전략은 UTC 월말에 포지션을 닫고 위험 제한과 실현 잔고를 같은 분기 안에서 유지한다. 대조군은 이전 분기 정산을 유지한다. 91일은 중간에 위험 제한을 초기화하지 않는다.
- 각 구간의 평가액에는 보유 포지션의 청산 예상 비용을 반영한다. 5%는 계좌 평가 기준이며 목표 미달이나 달성이 주문을 강제하지 않는다.
- [분석 보고서](phase21/Report.md)
