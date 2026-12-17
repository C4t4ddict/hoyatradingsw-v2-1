# Phase 7 거래 경로 검증

- EXC01 기존 908건을 원래 펀딩·비용과 대조한다. 진입 전·종료 후 가격 혼입을 줄이기 위해 양 경계 봉을 보수적으로 다룬다. 중복은 종목·진입 시각·방향으로 집계한다.
- EXC02 같은 진입 심사와 0.25% 위험 예산에서 손절 3·5·7·10%, 고정 익절 5·7·10·12·15%와 10% 활성화 후 고점 대비 0.5·1·2%p 추적을 비교한다. 최초 60일 수익률에서 최대 낙폭을 뺀 점수로 후보를 정하고 마지막 31일을 따로 평가한다.
- EXC03 보유 중 가장 불리한 수익률과 유리한 수익률을 거래별로 남기고 손절 후 24시간 반등은 별도 진단으로만 쓴다.

```mermaid
flowchart LR
 A[거래 원장] --> B[보유 구간 MAE와 MFE]
 B --> C[60일 후보 선정]
 C --> D[31일 후반 평가]
 D --> E[종목별 손절과 수익 추적 비교]
```

## 재현

저장소 루트에서 기존 data/quarter 시세와 ../Stops-20261217 종목별 원장을 준비하고 아래 명령을 순서대로 실행한다.

```sh
python -m research.phase7_prices
python -m research.phase7
python -m research.phase7_refine
```

결과 CSV는 data/quarter/phase7에 생성된다. [분석 보고서](phase7/Phase7.md) · [Word](phase7/Phase7.docx)
