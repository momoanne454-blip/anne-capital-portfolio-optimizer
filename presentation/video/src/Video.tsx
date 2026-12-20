import React from 'react';
import {
  AbsoluteFill, Audio, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig, Easing,
} from 'remotion';
import {TransitionSeries, linearTiming} from '@remotion/transitions';
import {fade} from '@remotion/transitions/fade';
import {slide} from '@remotion/transitions/slide';
import {C, HEAD, BODY} from './theme';

export const T = 15; // durée d'une transition (images)

/* ---------- Outils ---------- */
export const useRise = (delay: number, dist = 40) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = spring({frame: f - delay, fps, config: {damping: 200}});
  return {opacity: s, transform: `translateY(${(1 - s) * dist}px)`};
};

export const Backdrop: React.FC<{tint?: string}> = ({tint = C.blue}) => {
  const f = useCurrentFrame();
  const x = interpolate(f, [0, 300], [0, 60]);
  return (
    <AbsoluteFill style={{backgroundColor: C.bg, overflow: 'hidden'}}>
      <AbsoluteFill style={{
        backgroundImage: `linear-gradient(${C.line}55 1px, transparent 1px), linear-gradient(90deg, ${C.line}55 1px, transparent 1px)`,
        backgroundSize: '80px 80px', backgroundPosition: `${x}px ${x / 2}px`, opacity: 0.5,
      }} />
      <div style={{position: 'absolute', width: 1400, height: 1400, borderRadius: '50%', right: -500, top: -600,
        background: `radial-gradient(circle, ${tint}33 0%, transparent 65%)`}} />
      <div style={{position: 'absolute', width: 1200, height: 1200, borderRadius: '50%', left: -500, bottom: -700,
        background: `radial-gradient(circle, ${C.green}22 0%, transparent 65%)`}} />
    </AbsoluteFill>
  );
};

export const Eyebrow: React.FC<{children: React.ReactNode; delay?: number; color?: string}> = ({children, delay = 0, color = C.green}) => (
  <div style={{...useRise(delay, 20), fontFamily: BODY, fontWeight: 600, fontSize: 26, letterSpacing: '0.16em',
    textTransform: 'uppercase', color}}>{children}</div>
);

/* Courbe boursière qui se dessine */
export const StockLine: React.FC<{w: number; h: number; delay?: number; color?: string; seed?: number}> = ({w, h, delay = 0, color = C.green, seed = 1}) => {
  const f = useCurrentFrame();
  const pts: [number, number][] = [];
  let y = h * 0.75;
  for (let i = 0; i <= 60; i++) {
    const n = Math.sin(i * 1.7 + seed) * 0.5 + Math.sin(i * 0.45 + seed * 2) * 0.8;
    y = Math.max(h * 0.08, Math.min(h * 0.92, y - h * 0.008 + n * h * 0.03));
    pts.push([(i / 60) * w, y]);
  }
  const d = pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');
  const p = interpolate(f - delay, [0, 70], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic)});
  return (
    <svg width={w} height={h} style={{overflow: 'visible'}}>
      <defs><linearGradient id={`g${seed}`} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stopColor={color} stopOpacity={0.35} /><stop offset="100%" stopColor={color} stopOpacity={0} /></linearGradient></defs>
      <path d={`${d} L${w},${h} L0,${h} Z`} fill={`url(#g${seed})`} opacity={p} />
      <path d={d} fill="none" stroke={color} strokeWidth={4} pathLength={1} strokeDasharray={1} strokeDashoffset={1 - p} strokeLinecap="round" />
    </svg>
  );
};

/* ---------- Scènes ---------- */
const Intro: React.FC = () => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = spring({frame: f, fps, config: {damping: 14, mass: 0.8}});
  const glow = interpolate(f, [0, 60, 120], [0, 1, 0.6]);
  return (
    <AbsoluteFill>
      <Backdrop tint={C.green} />
      <AbsoluteFill style={{alignItems: 'center', justifyContent: 'center', flexDirection: 'column', gap: 40}}>
        <Img src={staticFile('logo.png')} style={{width: 220, height: 220, borderRadius: 44, transform: `scale(${s})`,
          boxShadow: `0 0 ${80 * glow}px ${C.green}88`}} />
        <div style={{...useRise(20), fontFamily: HEAD, fontWeight: 700, fontSize: 64, color: C.light, letterSpacing: '0.04em'}}>ANNE CAPITAL ADVISORY</div>
        <Eyebrow delay={35}>présente</Eyebrow>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

const Title: React.FC = () => (
  <AbsoluteFill>
    <Backdrop />
    <div style={{position: 'absolute', left: 140, right: 140, bottom: 90, opacity: 0.9}}>
      <StockLine w={1640} h={360} delay={10} />
    </div>
    <AbsoluteFill style={{padding: '0 140px', justifyContent: 'center'}}>
      <Eyebrow>Gestion quantitative · BRVM · UEMOA</Eyebrow>
      <div style={{...useRise(8), fontFamily: HEAD, fontWeight: 700, fontSize: 132, lineHeight: 1, color: C.light, marginTop: 28}}>ACPO</div>
      <div style={{...useRise(16), fontFamily: HEAD, fontWeight: 500, fontSize: 64, color: C.light, marginTop: 16}}>ANNE CAPITAL PORTFOLIO OPTIMIZER</div>
      <div style={{...useRise(26), fontFamily: BODY, fontSize: 34, color: C.soft, marginTop: 36, width: 1100, lineHeight: 1.4}}>
        Construire, optimiser et contrôler un portefeuille d’actions de la BRVM, avec des mathématiques.
      </div>
    </AbsoluteFill>
  </AbsoluteFill>
);

const Question: React.FC = () => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const pop = spring({frame: f - 12, fps, config: {damping: 9, mass: 0.6}});
  return (
    <AbsoluteFill style={{backgroundColor: C.green, padding: '0 140px', justifyContent: 'center'}}>
      <Eyebrow color="#0F3D22">Une question</Eyebrow>
      <div style={{fontFamily: HEAD, fontWeight: 700, fontSize: 104, lineHeight: 1.05, color: '#0B1628', marginTop: 28, width: 1550}}>
        <span style={useRise(0)}>Vous avez </span>
        <span style={{display: 'inline-block', transform: `scale(${pop})`, background: '#0B1628', color: '#22C55E',
          padding: '0 22px', borderRadius: 16}}>10 millions</span>
        <span> de FCFA.</span>
      </div>
      <div style={{...useRise(45), fontFamily: HEAD, fontWeight: 700, fontSize: 104, lineHeight: 1.05, color: '#0B1628'}}>Comment les répartir ?</div>
      <div style={{...useRise(80), fontFamily: BODY, fontSize: 38, color: '#0F3D22', marginTop: 48}}>
        Au feeling… ou avec les mathématiques.
      </div>
    </AbsoluteFill>
  );
};

const Problem: React.FC = () => {
  const items = [
    ['01', 'Gagner sans trop risquer', 'Deux objectifs qui s’opposent.'],
    ['02', 'Bien diversifier', 'Des actions qui ne baissent pas ensemble.'],
    ['03', 'Un marché particulier', 'Liquidité faible, variation limitée à 7,5 % par séance.'],
  ];
  return (
    <AbsoluteFill>
      <Backdrop />
      <AbsoluteFill style={{padding: '0 140px', justifyContent: 'center'}}>
        <Eyebrow>Le problème</Eyebrow>
        <div style={{...useRise(6), fontFamily: HEAD, fontWeight: 700, fontSize: 80, color: C.light, marginTop: 24}}>Investir, c’est arbitrer entre gain et risque</div>
        <div style={{display: 'flex', gap: 40, marginTop: 80}}>
          {items.map(([n, h, t], i) => (
            <div key={n} style={{...useRise(25 + i * 15, 60), flex: 1, background: C.panel, border: `2px solid ${C.line}`, borderRadius: 24, padding: '48px 44px'}}>
              <div style={{fontFamily: HEAD, fontWeight: 700, fontSize: 96, color: C.blue, lineHeight: 1}}>{n}</div>
              <div style={{fontFamily: HEAD, fontWeight: 700, fontSize: 40, color: C.light, marginTop: 28}}>{h}</div>
              <div style={{fontFamily: BODY, fontSize: 30, color: C.soft, marginTop: 14, lineHeight: 1.4}}>{t}</div>
            </div>
          ))}
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export type Feat = {n: string; eyebrow: string; title: string; lines: string[]; img: string; origin: string;
  real?: boolean; extra?: string};

export const Window: React.FC<{img: string; origin: string; w: number; h: number}> = ({img, origin, w, h}) => {
  const f = useCurrentFrame();
  const {fps, durationInFrames} = useVideoConfig();
  const s = spring({frame: f - 5, fps, config: {damping: 200}});
  const zoom = interpolate(f, [20, durationInFrames], [1, 1.12], {extrapolateLeft: 'clamp', easing: Easing.inOut(Easing.quad)});
  return (
    <div style={{width: w, height: h, borderRadius: 18, overflow: 'hidden', background: C.panel, border: `2px solid ${C.line}`,
      boxShadow: '0 40px 120px rgba(0,0,0,0.55)', opacity: s,
      transform: `perspective(2200px) rotateY(${(1 - s) * -18}deg) translateX(${(1 - s) * 120}px)`}}>
      <div style={{height: 36, background: '#0E1B30', display: 'flex', alignItems: 'center', gap: 10, paddingLeft: 18}}>
        {[C.red, C.amber, C.green].map((c) => <div key={c} style={{width: 13, height: 13, borderRadius: 7, background: c}} />)}
        <div style={{fontFamily: BODY, fontSize: 16, color: C.soft, marginLeft: 16}}>ACPO — ANNE CAPITAL PORTFOLIO OPTIMIZER</div>
      </div>
      <div style={{width: w, height: h - 36, overflow: 'hidden'}}>
        <Img src={staticFile(img)} style={{width: '100%', height: '100%', objectFit: 'cover', objectPosition: 'top',
          transform: `scale(${zoom})`, transformOrigin: origin}} />
      </div>
    </div>
  );
};

const Feature: React.FC<Feat> = ({n, eyebrow, title, lines, img, origin, real, extra}) => {
  const f = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const bar = interpolate(f, [0, durationInFrames], [0, 1]);
  return (
    <AbsoluteFill>
      <Backdrop />
      <div style={{position: 'absolute', left: 120, top: 0, bottom: 0, width: 560, display: 'flex', flexDirection: 'column', justifyContent: 'center'}}>
        <div style={{...useRise(0, 20), fontFamily: HEAD, fontWeight: 700, fontSize: 30, color: C.blue}}>{n}</div>
        <div style={{marginTop: 16}}><Eyebrow delay={4}>{eyebrow}</Eyebrow></div>
        <div style={{...useRise(10), fontFamily: HEAD, fontWeight: 700, fontSize: 64, lineHeight: 1.08, color: C.light, marginTop: 22}}>{title}</div>
        <div style={{marginTop: 40, display: 'flex', flexDirection: 'column', gap: 22}}>
          {lines.map((l, i) => (
            <div key={l} style={{...useRise(28 + i * 12), display: 'flex', gap: 18, alignItems: 'flex-start'}}>
              <div style={{width: 12, height: 12, borderRadius: 6, background: C.green, marginTop: 14, flexShrink: 0}} />
              <div style={{fontFamily: BODY, fontSize: 32, color: C.soft, lineHeight: 1.4}}>{l}</div>
            </div>
          ))}
        </div>
        <div style={{...useRise(60, 10), marginTop: 44, alignSelf: 'flex-start', fontFamily: BODY, fontWeight: 600, fontSize: 22,
          padding: '10px 20px', borderRadius: 30, border: `2px solid ${real ? C.green : C.amber}`, color: real ? C.green : C.amber}}>
          {real ? 'Données réelles · brvm.org' : 'Démonstration · sociétés fictives'}
        </div>
      </div>
      <div style={{position: 'absolute', left: 740, top: 150}}>
        <Window img={img} origin={origin} w={extra ? 820 : 1080} h={780} />
      </div>
      {extra && (
        <div style={{position: 'absolute', left: 1600, top: 230, ...useRise(30, 80)}}>
          <Img src={staticFile(extra)} style={{width: 220 * 1.15, height: 311 * 1.15, borderRadius: 10, boxShadow: '0 30px 80px rgba(0,0,0,0.6)', transform: 'rotate(4deg)'}} />
        </div>
      )}
      <div style={{position: 'absolute', left: 0, bottom: 0, height: 6, width: 1920 * bar, background: C.green}} />
    </AbsoluteFill>
  );
};

export const Counter: React.FC<{to: number; delay: number; label: string}> = ({to, delay, label}) => {
  const f = useCurrentFrame();
  const v = Math.round(interpolate(f - delay, [0, 45], [0, to], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic)}));
  const r = useRise(delay, 40);
  return (
    <div style={{...r, flex: 1, borderTop: `5px solid ${C.green}`, paddingTop: 36}}>
      <div style={{fontFamily: HEAD, fontWeight: 700, fontSize: 168, lineHeight: 1, color: C.light}}>{v}</div>
      <div style={{fontFamily: BODY, fontSize: 30, color: C.soft, marginTop: 20, lineHeight: 1.4}}>{label}</div>
    </div>
  );
};

const Stats: React.FC = () => (
  <AbsoluteFill>
    <Backdrop tint={C.green} />
    <AbsoluteFill style={{padding: '0 140px', justifyContent: 'center'}}>
      <Eyebrow>Rigueur</Eyebrow>
      <div style={{...useRise(6), fontFamily: HEAD, fontWeight: 700, fontSize: 80, color: C.light, marginTop: 24}}>Un outil professionnel, pas un simulateur</div>
      <div style={{display: 'flex', gap: 48, marginTop: 90}}>
        <Counter to={0} delay={20} label="donnée inventée : tout est sourcé et daté" />
        <Counter to={360} delay={32} label="tests automatiques des calculs" />
        <Counter to={7} delay={44} label="méthodes d’optimisation" />
        <Counter to={5} delay={56} label="failles de sécurité corrigées" />
      </div>
    </AbsoluteFill>
  </AbsoluteFill>
);

const Outro: React.FC = () => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = spring({frame: f, fps, config: {damping: 200}});
  return (
    <AbsoluteFill>
      <Backdrop tint={C.green} />
      <div style={{position: 'absolute', left: 0, right: 0, bottom: 0, opacity: 0.35}}><StockLine w={1920} h={420} seed={4} /></div>
      <AbsoluteFill style={{alignItems: 'center', justifyContent: 'center', flexDirection: 'column'}}>
        <Img src={staticFile('logo.png')} style={{width: 150, height: 150, borderRadius: 32, transform: `scale(${s})`}} />
        <div style={{...useRise(10), fontFamily: HEAD, fontWeight: 700, fontSize: 120, color: C.light, marginTop: 40}}>ACPO</div>
        <div style={{...useRise(20), fontFamily: HEAD, fontWeight: 500, fontSize: 52, color: C.light, marginTop: 10}}>
          Analyser. <span style={{color: C.green}}>Optimiser.</span> Contrôler.
        </div>
        <div style={{...useRise(34), fontFamily: BODY, fontSize: 30, color: C.soft, marginTop: 40}}>
          ANNE CAPITAL ADVISORY · Gestion quantitative d’actifs pour l’UEMOA
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

/* ---------- Montage ---------- */
export const FEATS: Feat[] = [
  {n: '01', eyebrow: 'Tableau de bord', title: 'Toute la séance BRVM en un coup d’œil', img: 'c01.jpg', origin: '30% 40%', real: true,
    lines: ['Indices, carte du marché, hausses et baisses', 'Chaque chiffre sourcé et daté']},
  {n: '02', eyebrow: 'Analyse quantitative', title: 'Connaître chaque action', img: 'c08.jpg', origin: '45% 60%',
    lines: ['Rendement, volatilité, VaR, bêta, Sharpe', 'Corrélations pour diversifier vraiment']},
  {n: '03', eyebrow: 'Optimisation', title: 'La meilleure répartition, calculée', img: 'c10.jpg', origin: '30% 55%',
    lines: ['7 méthodes : Markowitz, Sharpe, CVaR…', 'Limites par action, par secteur, frais']},
  {n: '04', eyebrow: 'Frontière efficiente', title: 'Le meilleur rendement pour chaque risque', img: 'c17.jpg', origin: '42% 35%',
    lines: ['Méthode de Markowitz, prix Nobel 1990', 'Un clic sur un point : sa composition']},
  {n: '05', eyebrow: 'Gestion des risques', title: 'Savoir combien on peut perdre', img: 'c16.jpg', origin: '50% 45%',
    lines: ['VaR, CVaR et stress tests', '10 000 scénarios Monte Carlo']},
  {n: '06', eyebrow: 'Backtesting et rapports', title: 'Tester sur le passé, puis rendre compte', img: 'c19.jpg', origin: '40% 40%', extra: '24.jpg',
    lines: ['Aucune donnée future utilisée', 'Rapports PDF et Excel à la marque']},
];

const SCENES: {c: React.ReactNode; d: number}[] = [
  {c: <Intro />, d: 120},
  {c: <Title />, d: 165},
  {c: <Question />, d: 150},
  {c: <Problem />, d: 180},
  ...FEATS.map((p) => ({c: <Feature {...p} />, d: 180})),
  {c: <Stats />, d: 180},
  {c: <Outro />, d: 180},
];

export const TOTAL = SCENES.reduce((a, s) => a + s.d, 0) - T * (SCENES.length - 1);

export const ACPOVideo: React.FC = () => (
  <AbsoluteFill style={{backgroundColor: C.bg}}>
    {/* Musique originale composée par synthèse (music/compose.py), libre de droits */}
    <Audio src={staticFile('music.mp3')} volume={0.9} />
    <TransitionSeries>
      {SCENES.map((s, i) => (
        <React.Fragment key={i}>
          {i > 0 && (
            <TransitionSeries.Transition
              presentation={i >= 4 && i <= 9 ? slide({direction: 'from-right'}) : fade()}
              timing={linearTiming({durationInFrames: T})} />
          )}
          <TransitionSeries.Sequence durationInFrames={s.d}>{s.c}</TransitionSeries.Sequence>
        </React.Fragment>
      ))}
    </TransitionSeries>
  </AbsoluteFill>
);
