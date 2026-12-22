# Phase 37 동적 탐색과 교체 전략 복리 검증

Phase 23 및 26과 3년, 91일 복리 결과를 비교하고 신규 신호와 교체 이력, 손익 원장 및 보고서를 검산한다.

비용과 평가손익을 포함한 연구 전용 경로다. 실거래 주문은 실행하지 않는다. Related to #206

## 재현 절차

Phase 23과 26의 월별 시세, 펀딩, 1분 지정가 자료를 준비한 뒤 저장소 루트에서 실행한다.

```sh
python -c 'from research.carry_replay import run,Book,OUT; from research.carry_limit import LimitBook; run({23:Book,26:LimitBook},(20,),OUT/"ref37")'
python -m research.carry_rotation
python -m research.carry_rotation_audit
```

data/target72/carry/audit37 아래 기본 및 가중 비용 결과를 기록한다. Phase 26은 선물 지정가 주문 당시 수량을 검사한다. 1분 뒤 현물 매수 금액은 가격에 따라 달라진다. Phase 35와 36은 양쪽 모두 검사한다. [보고서](phase37/Report.md)
