import React from 'react';
import {Composition} from 'remotion';
import {ACPOVideo, TOTAL} from './Video';
import {ACPOVertical, TOTAL_V} from './Vertical';

export const Root: React.FC = () => (
  <>
    <Composition id="ACPO" component={ACPOVideo} durationInFrames={TOTAL} fps={30} width={1920} height={1080} />
    <Composition id="ACPO-Vertical" component={ACPOVertical} durationInFrames={TOTAL_V} fps={30} width={1080} height={1920} />
  </>
);
