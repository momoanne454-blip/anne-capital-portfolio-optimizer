import {Config} from '@remotion/cli/config';
// Chromium local (variable REMOTION_CHROME) ; sinon Remotion télécharge le sien.
Config.setBrowserExecutable(process.env.REMOTION_CHROME ?? null);
Config.setChromiumOpenGlRenderer('swangle');
