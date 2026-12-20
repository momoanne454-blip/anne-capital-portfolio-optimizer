import {loadFont} from '@remotion/fonts';
import {staticFile} from 'remotion';

// Polices embarquées localement (Space Grotesk et Inter, licence SIL OFL), fichiers variables.
for (const [family, file, weight] of [
  ['Space Grotesk', 'SpaceGrotesk-700-latin.woff2', '300 700'],
  ['Inter', 'Inter-400-latin.woff2', '100 900'],
] as const) {
  loadFont({family, url: staticFile(`fonts/${file}`), weight, format: 'woff2'});
}

export const HEAD = "'Space Grotesk', Arial, sans-serif";
export const BODY = "'Inter', Arial, sans-serif";

export const C = {
  bg: '#0B1628', panel: '#13233D', line: '#22344F', light: '#F4F6F9',
  soft: '#A9B8CF', green: '#22C55E', blue: '#3B82F6', amber: '#F5B83D', red: '#EF4444',
};
