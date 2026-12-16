'use client'
import { useEffect, useState } from 'react'
import { fetchJson } from '../../lib/api'
import { DetailTable, MetricStrip } from '../terminal/Terminal'
import '../terminal/terminal.css'

const num = x => x == null ? '—' : x.toLocaleString('ko-KR', {minimumFractionDigits:2, maximumFractionDigits:2})
const time = ts => new Date(ts).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'})
const direction = side => side === 1 ? '롱' : '숏'
const regimes = {range:'횡보', up:'상승', down:'하락', shock:'급변'}
const exits = {...regimes, stop:'손절', target:'익절', timeout:'시간 종료'}
const labels = {baseline:'기본', momentum:'다중 모멘텀', blend:'혼합'}

export default function RangePage(){
  const [data,set] = useState()
  const [failed,error] = useState(false)
  useEffect(()=>{
    let done=false, timer
    async function refresh(){
      try {
        const value=await fetchJson('/api/range')
        if(!done){ set(value); error(false) }
      } catch { if(!done) error(true) }
      if(!done) timer=setTimeout(refresh,15000)
    }
    refresh()
    return ()=>{done=true; clearTimeout(timer)}
  },[])
  const s=data?.status, p=s?.position
  return <div className="terminal">
    <header className="terminal-header"><div><p className="terminal-eyebrow">BTCUSDT · 15분봉 / 모의투자</p>
      <h1>개인 전략</h1></div>
      <span className="terminal-tag">{s ? time(s.ts)+' KST' : '관측 대기'}</span></header>
    {failed && <p role="alert" className="warn">갱신 실패 · 마지막 기록을 확인하세요.</p>}
    {s && Date.now()-s.ts>60000 && <p className="warn">마지막 시세가 1분 이상 지연됐습니다.</p>}
    {!s && !failed && <p>{data ? '모의매매 기록이 없습니다.' : '계좌를 불러오는 중입니다.'}</p>}
    <MetricStrip items={[[ '잔고 (USDT)',num(s?.cash)],['표시가격',num(s?.mark)],
      ['시장',regimes[s?.regime]??'—'],['포지션', p ? direction(p.side)+' '+p.leverage+'배' : '없음'],
      ['당일 연속 손실',(s?.losses??'—')+' / 3']]}/>
    <section className="terminal-panel terminal-context"><h2>위험 한도</h2>
      <dl className="terminal-facts">
      <div><dt>거래당 손실 예산 · 증거금 상한</dt><dd>0.25% · 20%</dd></div>
      <div><dt>일 손실 1% · 고점 대비 5% 차단 잔고</dt><dd>{s ? num(Math.max(s.opening*.99,s.peak*.95)) : '—'} USDT</dd></div>
      <div><dt>진입 · 손절 · 익절</dt><dd>{[p?.entry,p?.stop,p?.target].map(num).join(' / ')}</dd></div>
      <div><dt>최근 진입 판단 · <a href="https://alternative.me/crypto/fear-and-greed-index/">Alternative.me 공포·탐욕</a> / 펀딩</dt>
      <dd>{s?.sentiment_enabled ? (s.sentiment?.fear ?? '—')+' / '+(s.sentiment?.funding ?? '—') : '필터 꺼짐'}</dd></div></dl>
    </section>
    <section className="terminal-panel terminal-context"><h2>최근 종료 거래</h2>
      <DetailTable columns={['시각 (KST)','방향','진입','종료','사유','순손익 (USDT)']}
        rows={(data?.trades??[]).map(t=>({id:t.ts,cells:[time(t.ts),direction(t.side),num(t.entry),num(t.exit),exits[t.reason],num(t.pnl)]}))}/></section>
    <section className="terminal-panel terminal-context"><h2>배율별 과거 재생 · 2026.01.01 ~ 12.15 UTC</h2>
      <DetailTable columns={['배율','수익 거래 / 전체','수익률','최대 낙폭','최대 증거금 (USDT)','증거금 부족 / 충격 조건']}
        rows={(data?.history??[]).map(t=>({id:t.leverage,cells:[t.leverage+'배',t.wins+' / '+t.count,num(t.return_pct)+'%',num(t.drawdown_pct)+'%',num(t.peak_margin),t.stress]}))}/>
      <p>충격 조건은 명목 500 USDT와 유지증거금 0.5%를 가정한 별도 실험입니다.</p></section>
    <section className="terminal-panel terminal-context"><h2>현물 모의 계좌 비교</h2>
      <DetailTable columns={['전략','순자산 (USDT)','누적 수익률','마지막 봉 (KST)']}
        rows={(data?.accounts??[]).map(t=>({id:t.name,cells:[labels[t.name],num(t.nav),num(t.nav/10-100)+'%',time(t.ts)]}))}/></section>
  </div>
}
