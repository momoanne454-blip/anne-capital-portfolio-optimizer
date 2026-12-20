/* Version verticale (1080×1920) pour TikTok, Reels et Shorts.
   Mêmes durées de scènes que la version horizontale : la musique reste calée.
   Zone utile : x 80–940 (la colonne de boutons TikTok est à droite),
   y 220–1480 (le texte de la publication occupe le bas de l'écran). */
import React from 'react';
import {AbsoluteFill, Audio, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {TransitionSeries, linearTiming} from '@remotion/transitions';
import {fade} from '@remotion/transitions/fade';
import {slide} from '@remotion/transitions/slide';
import {C, HEAD, BODY} from './theme';
import {Backdrop, Counter, Eyebrow, FEATS, Feat, StockLine, T, Window, useRise} from './Video';

const PAD = 80;
const Zone: React.FC<{children: React.ReactNode; center?: boolean}> = ({children, center}) => (
  <div style={{position: 'absolute', left: PAD, width: 860, top: 220, height: 1260, display: 'flex', flexDirection: 'column',
    justifyContent: 'center', alignItems: center ? 'center' : 'flex-start', textAlign: center ? 'center' : 'left'}}>{children}</div>
);

const Intro: React.FC = () => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = spring({frame: f, fps, config: {damping: 14, mass: 0.8}});
  const glow = interpolate(f, [0, 60, 120], [0, 1, 0.6]);
  return (
    <AbsoluteFill>
      <Backdrop tint={C.green} />
      <Zone center>
        <Img src={staticFile('logo.png')} style={{width: 280, height: 280, borderRadius: 56, transform: `scale(${s})`,
          boxShadow: `0 0 ${90 * glow}px ${C.green}88`}} />
        <div style={{...useRise(20), fontFamily: HEAD, fontWeight: 700, fontSize: 84, lineHeight: 1.05, color: C.light, marginTop: 56}}>ANNE CAPITAL<br />ADVISORY</div>
        <div style={{marginTop: 36}}><Eyebrow delay={35}>présente</Eyebrow></div>
      </Zone>
    </AbsoluteFill>
  );
};

const Title: React.FC = () => (
  <AbsoluteFill>
    <Backdrop />
    <div style={{position: 'absolute', left: 0, top: 1060, opacity: 0.9}}><StockLine w={1080} h={420} delay={10} /></div>
    <Zone>
      <Eyebrow>Gestion quantitative · BRVM</Eyebrow>
      <div style={{...useRise(8), fontFamily: HEAD, fontWeight: 700, fontSize: 220, lineHeight: 0.95, color: C.light, marginTop: 32}}>ACPO</div>
      <div style={{...useRise(16), fontFamily: HEAD, fontWeight: 500, fontSize: 60, lineHeight: 1.1, color: C.light, marginTop: 24}}>ANNE CAPITAL<br />PORTFOLIO OPTIMIZER</div>
      <div style={{...useRise(26), fontFamily: BODY, fontSize: 40, color: C.soft, marginTop: 40, lineHeight: 1.4}}>
        Optimiser un portefeuille d’actions de la BRVM avec des mathématiques.
      </div>
    </Zone>
  </AbsoluteFill>
);

const Question: React.FC = () => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const pop = spring({frame: f - 12, fps, config: {damping: 9, mass: 0.6}});
  const big: React.CSSProperties = {fontFamily: HEAD, fontWeight: 700, fontSize: 112, lineHeight: 1.05, color: '#0B1628'};
  return (
    <AbsoluteFill style={{backgroundColor: C.green}}>
      <Zone>
        <Eyebrow color="#0F3D22">Une question</Eyebrow>
        <div style={{...big, ...useRise(0), marginTop: 32}}>Vous avez</div>
        <div style={{...big, display: 'inline-block', transform: `scale(${pop})`, transformOrigin: 'left center', background: '#0B1628',
          color: C.green, padding: '4px 28px', borderRadius: 20, marginTop: 12}}>10 millions</div>
        <div style={{...big, ...useRise(20), marginTop: 12}}>de FCFA.</div>
        <div style={{...big, ...useRise(45), marginTop: 48}}>Comment les répartir ?</div>
        <div style={{...useRise(80), fontFamily: BODY, fontSize: 44, color: '#0F3D22', marginTop: 56}}>Au feeling… ou avec les maths.</div>
      </Zone>
    </AbsoluteFill>
  );
};

const Problem: React.FC = () => {
  const items = [
    ['01', 'Gagner sans trop risquer', 'Deux objectifs qui s’opposent.'],
    ['02', 'Bien diversifier', 'Des actions qui ne baissent pas ensemble.'],
    ['03', 'Un marché particulier', 'Peu d’échanges, ±7,5 % max par séance.'],
  ];
  return (
    <AbsoluteFill>
      <Backdrop />
      <Zone>
        <Eyebrow>Le problème</Eyebrow>
        <div style={{...useRise(6), fontFamily: HEAD, fontWeight: 700, fontSize: 76, lineHeight: 1.08, color: C.light, marginTop: 24}}>Investir, c’est arbitrer entre gain et risque</div>
        <div style={{display: 'flex', flexDirection: 'column', gap: 28, marginTop: 56, width: '100%'}}>
          {items.map(([n, h, t], i) => (
            <div key={n} style={{...useRise(25 + i * 15, 60), display: 'flex', gap: 36, alignItems: 'center', background: C.panel,
              border: `2px solid ${C.line}`, borderRadius: 28, padding: '36px 40px'}}>
              <div style={{fontFamily: HEAD, fontWeight: 700, fontSize: 96, color: C.blue, lineHeight: 1}}>{n}</div>
              <div>
                <div style={{fontFamily: HEAD, fontWeight: 700, fontSize: 44, color: C.light}}>{h}</div>
                <div style={{fontFamily: BODY, fontSize: 32, color: C.soft, marginTop: 8, lineHeight: 1.35}}>{t}</div>
              </div>
            </div>
          ))}
        </div>
      </Zone>
    </AbsoluteFill>
  );
};

const Feature: React.FC<Feat> = ({n, eyebrow, title, lines, img, origin, real, extra}) => {
  const f = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const bar = interpolate(f, [0, durationInFrames], [0, 1]);
  return (
    <AbsoluteFill>
      <Backdrop />
      <div style={{position: 'absolute', left: PAD, top: 200, width: 860}}>
        <div style={{display: 'flex', gap: 20, alignItems: 'baseline'}}>
          <div style={{...useRise(0, 20), fontFamily: HEAD, fontWeight: 700, fontSize: 40, color: C.blue}}>{n}</div>
          <Eyebrow delay={4}>{eyebrow}</Eyebrow>
        </div>
        <div style={{...useRise(10), fontFamily: HEAD, fontWeight: 700, fontSize: 76, lineHeight: 1.06, color: C.light, marginTop: 20}}>{title}</div>
      </div>
      <div style={{position: 'absolute', left: PAD - 20, top: 560}}>
        <Window img={img} origin={origin} w={900} h={640} />
      </div>
      {extra && (
        <div style={{position: 'absolute', left: 700, top: 820, ...useRise(30, 80)}}>
          <Img src={staticFile(extra)} style={{width: 230, height: 325, borderRadius: 10, boxShadow: '0 30px 80px rgba(0,0,0,0.6)', transform: 'rotate(5deg)'}} />
        </div>
      )}
      <div style={{position: 'absolute', left: PAD, top: 1250, width: 860, display: 'flex', flexDirection: 'column', gap: 18}}>
        {lines.map((l, i) => (
          <div key={l} style={{...useRise(28 + i * 12), display: 'flex', gap: 20, alignItems: 'flex-start'}}>
            <div style={{width: 14, height: 14, borderRadius: 7, background: C.green, marginTop: 17, flexShrink: 0}} />
            <div style={{fontFamily: BODY, fontSize: 38, color: C.light, lineHeight: 1.35}}>{l}</div>
          </div>
        ))}
        <div style={{...useRise(60, 10), marginTop: 14, alignSelf: 'flex-start', fontFamily: BODY, fontWeight: 600, fontSize: 26,
          padding: '10px 22px', borderRadius: 30, border: `2px solid ${real ? C.green : C.amber}`, color: real ? C.green : C.amber}}>
          {real ? 'Données réelles · brvm.org' : 'Démonstration · sociétés fictives'}
        </div>
      </div>
      <div style={{position: 'absolute', left: 0, top: 0, height: 10, width: 1080 * bar, background: C.green}} />
    </AbsoluteFill>
  );
};

const Stats: React.FC = () => (
  <AbsoluteFill>
    <Backdrop tint={C.green} />
    <Zone>
      <Eyebrow>Rigueur</Eyebrow>
      <div style={{...useRise(6), fontFamily: HEAD, fontWeight: 700, fontSize: 76, lineHeight: 1.08, color: C.light, marginTop: 24}}>Un outil pro, pas un simulateur</div>
      <div style={{display: 'grid', gridTemplateColumns: '1fr 1fr', columnGap: 48, rowGap: 64, marginTop: 72, width: '100%'}}>
        <Counter to={0} delay={20} label="donnée inventée" />
        <Counter to={360} delay={32} label="tests automatiques" />
        <Counter to={7} delay={44} label="méthodes d’optimisation" />
        <Counter to={5} delay={56} label="failles de sécurité corrigées" />
      </div>
    </Zone>
  </AbsoluteFill>
);

const Outro: React.FC = () => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = spring({frame: f, fps, config: {damping: 200}});
  return (
    <AbsoluteFill>
      <Backdrop tint={C.green} />
      <div style={{position: 'absolute', left: 0, top: 1300, opacity: 0.35}}><StockLine w={1080} h={500} seed={4} /></div>
      <Zone center>
        <Img src={staticFile('logo.png')} style={{width: 200, height: 200, borderRadius: 44, transform: `scale(${s})`}} />
        <div style={{...useRise(10), fontFamily: HEAD, fontWeight: 700, fontSize: 180, color: C.light, marginTop: 40, lineHeight: 1}}>ACPO</div>
        <div style={{...useRise(20), fontFamily: HEAD, fontWeight: 500, fontSize: 64, lineHeight: 1.2, color: C.light, marginTop: 36}}>
          Analyser.<br /><span style={{color: C.green}}>Optimiser.</span><br />Contrôler.
        </div>
        <div style={{...useRise(34), fontFamily: BODY, fontSize: 34, color: C.soft, marginTop: 48, lineHeight: 1.4}}>
          ANNE CAPITAL ADVISORY<br />Gestion quantitative d’actifs · UEMOA
        </div>
      </Zone>
    </AbsoluteFill>
  );
};

const SCENES: {c: React.ReactNode; d: number}[] = [
  {c: <Intro />, d: 120},
  {c: <Title />, d: 165},
  {c: <Question />, d: 150},
  {c: <Problem />, d: 180},
  ...FEATS.map((p) => ({c: <Feature {...p} />, d: 180})),
  {c: <Stats />, d: 180},
  {c: <Outro />, d: 180},
];

export const TOTAL_V = SCENES.reduce((a, s) => a + s.d, 0) - T * (SCENES.length - 1);

export const ACPOVertical: React.FC = () => (
  <AbsoluteFill style={{backgroundColor: C.bg}}>
    <Audio src={staticFile('music.mp3')} volume={0.9} />
    <TransitionSeries>
      {SCENES.map((s, i) => (
        <React.Fragment key={i}>
          {i > 0 && (
            <TransitionSeries.Transition
              presentation={i >= 4 && i <= 9 ? slide({direction: 'from-bottom'}) : fade()}
              timing={linearTiming({durationInFrames: T})} />
          )}
          <TransitionSeries.Sequence durationInFrames={s.d}>{s.c}</TransitionSeries.Sequence>
        </React.Fragment>
      ))}
    </TransitionSeries>
  </AbsoluteFill>
);
