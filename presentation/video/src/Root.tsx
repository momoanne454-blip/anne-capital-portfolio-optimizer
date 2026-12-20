import React from 'react';
import {Composition} from 'remotion';
import {ACPOVideo, TOTAL} from './Video';

export const Root: React.FC = () => (
  <Composition id="ACPO" component={ACPOVideo} durationInFrames={TOTAL} fps={30} width={1920} height={1080} />
);
