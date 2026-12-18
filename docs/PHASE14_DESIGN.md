# Phase 14 실시간 모의 운용과 과거 재생 대조

- P1401 인증 없는 공개 시세로 모의 경로를 구동하고 재시작과 대조 기록, 거래일지와 보고서를 제공한다.
- P1402 세 종목의 마지막 확정 15분봉을 묶어 여섯 모의 계좌를 갱신한다. 중복·누락을 차단하고 저장한 입력으로 재생 결과를 검증한다.
- P1403 인증 주문 없이 재생과 모의 환경에서 검증한다. 기존 운영 기본값을 유지한다.

## 실행과 확인

프로젝트 루트에서 가상 환경을 활성화한다. 아래 모듈은 거래소 주문 권한을 요구하지 않는다.

```sh
python -m research.forward_split --db data/observation.sqlite --polls 4
python -m research.forward_split --db data/observation.sqlite --audit
```

기본 1회, 최대 96회다. 현재 시점에 확정된 마지막 15분 구간을 5분봉으로 재생한다. 아직 진행 중인 봉에는 진입하지 않는다. 각 전략은 공용 계좌와 동적 예산을 사용하고 조건부 기대값 필터는 별도 비교용으로 둔다. 같은 구간의 동일 입력은 무시한다. 누락·변경·검증 실패 시 중단하며 기존 DB를 보관하고 새 관찰은 다른 경로에서 시작한다. 감사는 동일 엔진의 저장 입력과 결과 및 최종 상태를 대조한다.

## 보고서 재현

기존 Phase 7·8의 data/quarter 시세·준비 구간 및 기준 거래일지 캐시가 필요하다. 장기 자료는 별도 공개 아카이브를 사용한다.

```sh
python -m research.scale_out
python -m research.split_study
python -m research.archive14
python -m research.prep14
python -m research.walk_stress
python -m research.split_export
```

data/quarter/split에 전략별 실행, 조건별 비교, 거래 및 청산 내역과 분기별 결과가 생성된다. [분석 보고서](phase14/Report.md)의 거래일지 발췌와 같은 조건이다. 대용량 입력 파일 및 로컬 계좌 DB는 버전 관리에서 제외한다.
