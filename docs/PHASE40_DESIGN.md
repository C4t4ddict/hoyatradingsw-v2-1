# Phase 40 가격 괴리 수렴과 복리 비교

괴리 수렴을 분리 검증하고 Phase 23, 26, 36과 단계별 복리 원장 및 보고서를 검산한다.

비용과 평가손익을 포함한 연구 전용 경로다. 실거래 주문은 실행하지 않는다. Related to #212

## 공동 계좌와 독립 실험

가격 괴리 수렴은 기존 4개 슬롯 중 1개만 사용한다. 직전 종가와 현재 시가에서 선물 프리미엄이 양쪽 왕복비와 15bp의 합 이상이고 3% 이하인 경우에만 평가한다. 7일 펀딩과 최신 정산은 음수가 아니어야 하며 유동성, 변동성, 중단, 대기 필터를 유지한다. 빈 슬롯에서 현물과 선물을 동일 수량으로 동시 체결한다고 가정한다. 한쪽 최대 1%, 복귀 시 0.5%다. 괴리가 5bp 이하가 되거나 24시간이 지나면 종료하고 기존 위험 종료가 우선한다. 교체 대기 중에는 수렴 포지션을 추가하지 않는다.

비교군 401은 수렴만 실행하는 독립 계좌다. 합산 수익으로 집계하지 않는다. 신규 지정가 기능은 연구 재생용이다. 공개 자료에 실제 대기열이나 양쪽 체결 동기화 기록은 없다.

## 재현

월별 시세와 Phase 26 자료를 먼저 준비한다. --fetch는 누락된 공개 호가 및 1분봉을 보충한다.

```sh
python -c 'from research.carry_replay import run,Book,OUT; from research.carry_limit import LimitBook; from research.carry_rotation import Rotation; run({23:Book,26:LimitBook,36:Rotation},(20,),OUT/"ref40")'
python -m research.carry_maker --fetch
python -m research.carry_value --fetch
python -m research.carry_convergence --fetch
python -m research.carry_convergence_audit
```

[단계별 비교 보고서](phase40/Report.md)
