import { useState } from 'react'
import LetterSwap from './components/letter-swap'
import SiteCursor from './components/SiteCursor'
import Arrow from './components/ui/Arrow'

function Brand() {
  return <a className="brand" href="/" aria-label="CoGame 首页"><span className="brand-symbol" aria-hidden="true"><i /><i /><i /><i /></span><span>CoGame<span className="brand-period">.</span></span></a>
}

function CollaborationMap() {
  return <div className="diagram" role="img" aria-label="协作关系示意图：规划方、执行方、资源方和协作方通过共享任务连接。仅为概念示意，不是实验结果。">
    <div className="diagram-orbit orbit-one" /><div className="diagram-orbit orbit-two" />
    <div className="diagram-axis axis-horizontal" /><div className="diagram-axis axis-vertical" />
    <svg viewBox="0 0 520 430" className="connections" aria-hidden="true">
      <path d="M120 112L260 215L407 102M260 215L405 322M260 215L111 322M120 112L407 102L405 322L111 322Z" />
      <circle r="3" cx="190" cy="164" /><circle r="3" cx="333" cy="159" /><circle r="3" cx="335" cy="270" /><circle r="3" cx="185" cy="270" />
    </svg>
    <span className="diagram-caption">A SHARED SPACE FOR BETTER DECISIONS</span>
    <div className="actor actor-one"><span className="actor-icon">01</span><span>规划方<small>目标与方向</small></span><span className="actor-dot" /></div>
    <div className="actor actor-two"><span className="actor-icon">02</span><span>执行方<small>行动与约束</small></span><span className="actor-dot" /></div>
    <div className="actor actor-three"><span className="actor-icon">03</span><span>资源方<small>预算与成本</small></span><span className="actor-dot" /></div>
    <div className="actor actor-four"><span className="actor-icon">04</span><span>协作方<small>收益与选择</small></span><span className="actor-dot" /></div>
    <div className="shared-task"><span className="task-glyph" aria-hidden="true">✳</span><span>一个共同任务</span><small>不同视角 · 共同探索</small></div>
    <span className="map-label label-evidence">证据</span><span className="map-label label-action">行动</span><span className="map-label label-outcome">结果</span>
    <span className="diagram-coordinate">FIG. 01 / 协作关系示意</span>
  </div>
}

const steps = [
  { number: '01', title: '从证据出发', text: '让每一个角色与假设，都有可追溯的依据。', icon: 'evidence' },
  { number: '02', title: '让选择可比较', text: '调整资源与激励，观察不同条件下的结果。', icon: 'compare' },
  { number: '03', title: '让过程可复现', text: '保留版本与运行记录，回到每一次决策现场。', icon: 'replay' },
]

export default function App() {
  const [showGuide, setShowGuide] = useState(false)
  return <div className="welcome-page">
    <SiteCursor />
    <a className="skip-link" href="#main">跳转到主要内容</a>
    <header className="site-header">
      <Brand />
      <nav aria-label="主导航"><a href="#approach">探索方法</a><a href="#scenarios">适用场景</a><a className="nav-enter" href="/workbench">进入工作台 <Arrow diagonal /></a></nav>
    </header>

    <main id="main">
      <section className="hero" aria-labelledby="hero-title">
        <div className="hero-copy">
          <div className="eyebrow"><span className="live-dot" /> 多主体协作实验室 <span className="eyebrow-line" /> COOPERATION, EXPLAINED.</div>
          <h1 id="hero-title">让协作，<br /><span className="headline-effect" tabIndex={0} aria-label="有据可循，聚焦或悬停体验文字翻转"><LetterSwap className="hero-swap" staggerInterval={0.045} duration={0.65} respectReducedMotion>有据可循。</LetterSwap></span></h1>
          <p className="hero-description">不同的角色，共同的难题。<br />从证据到实验，探索每一次选择背后的可能，<br className="desktop-break" />找到更好的协作方式。</p>
          <div className="hero-actions"><a className="primary-button" href="/workbench">开启协作实验 <Arrow /></a><button className="text-button" onClick={() => setShowGuide(!showGuide)} aria-expanded={showGuide} aria-controls="getting-started">{showGuide ? '收起使用说明' : '第一次使用？'} <span aria-hidden="true">{showGuide ? '−' : '+'}</span></button></div>
          {showGuide && <div className="getting-started" id="getting-started"><strong>从一个真实问题开始</strong><p>进入工作台后，使用管理员分配的角色凭证连接。填写任务、核对资料，再审阅并冻结任务版本。也可以先载入公共部门或企业的测试案例。</p></div>}
          <div className="hero-note"><span className="note-symbol" aria-hidden="true">↳</span> 基于证据 · 尊重边界 · 结果可追溯</div>
        </div>
        <div className="hero-visual"><div className="visual-heading"><span>THE ART OF WORKING TOGETHER</span><span className="visual-index">[ C / G ]</span></div><CollaborationMap /><div className="visual-footer"><span><i /> 多方视角，一个共同起点</span><span>COGAME LAB</span></div></div>
      </section>

      <section className="approach" id="approach" aria-labelledby="approach-title"><div className="section-label"><span id="approach-title">把复杂协作，变成清晰的探索。</span><span>从问题，到可能性 <span aria-hidden="true">↘</span></span></div><div className="approach-grid">{steps.map(step => <article className="approach-item" key={step.number}><div className={`step-symbol ${step.icon}`} aria-hidden="true"><i /><i /><i /></div><div><span className="step-number">/{step.number}</span><h2>{step.title}</h2><p>{step.text}</p></div></article>)}</div></section>

      <section className="scenarios" id="scenarios" aria-labelledby="scenario-title"><h2 id="scenario-title">为共同决策而设计</h2><p>跨部门的预算协调，业务单元的资源协商，或一次关于合作的研究。</p><a href="/workbench">在工作台探索案例 <Arrow diagonal /></a></section>
    </main>

    <footer className="site-footer"><span>CoGame · 每一次协作，都值得被理解。</span><span>证据 → 选择 → 共识<span className="footer-star" aria-hidden="true">✳</span></span></footer>
  </div>
}
