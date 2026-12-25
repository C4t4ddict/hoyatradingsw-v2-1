# Phase 46 미국 개장 시간대와 거래량 모멘텀 비교

월별 선물 20종목에서 뉴욕 개장 시간 및 거래량 급증 필터 효과를 분리해 Phase 38과 복리 수익 및 72시간 목표를 검산한다.

비용과 평가손익을 포함한 연구 전용 경로다. 실거래 주문은 실행하지 않는다. Related to #226

## 사전 고정 조건
뉴욕 정규 거래일만 사용하고 단축일은 제외한다. 06시30분과 09시30분부터 각각 30분간 확정 수익률 양수 롱·음수 숏의 차이가 0.5%p 이상일 때 큰 순서로 매칭한다. 직전 24시간 거래대금 1천만 USDT 이상인 양쪽에 직전 24시간의 30분 평균 대비 1.5배 필터 적용 여부를 교차한다. 다음 시가부터 2시간 보유한다. 별도 실험 Close는 개장 필터 신호를 15시30분에 실행해 30분 보유한다. 동일 월내에서만 실행한다.
한쪽 0.5%, 손실 종목 72시간 대기 후 절반, 공통 Pairs 위험 규칙 우선. 왕복 20·30bp 모두 공개한다.

- [NYSE 일정 1](https://ir.theice.com/press/news-details/2022/NYSE-Group-Announces-2023-2024-and-2025-Holiday-and-Early-Closings-Calendar/default.aspx)
- [NYSE 일정 2](https://ir.theice.com/press/news-details/2023/NYSE-Group-Announces-2024-2025-and-2026-Holiday-and-Early-Closings-Calendar/default.aspx)
- [NYSE 일정 3](https://ir.theice.com/press/news-details/2024/The-New-York-Stock-Exchange-Will-Close-Markets-on-January-9-to-Honor-the-Passing-of-Former-President-Jimmy-Carter-on-National-Day-of-Mourning/default.aspx)
