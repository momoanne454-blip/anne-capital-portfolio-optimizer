# Présentation d'ACPO

- **Diaporama** : créé sur Claude (13 diapositives, notes de l'orateur incluses), exportable en PowerPoint ou PDF.
- **Vidéos** : `video/`, projet [Remotion](https://www.remotion.dev), 63 s avec musique :
  - `ACPO` : horizontale 1920×1080 ;
  - `ACPO-Vertical` : verticale 1080×1920 pour TikTok, Reels et Shorts (zones des boutons et de la légende laissées libres).

## Regénérer la vidéo

```bash
cd presentation/video
npm install
npx remotion studio            # aperçu et modifications
npx remotion render src/index.ts ACPO out/ACPO_presentation.mp4 --codec=h264 --crf=18
npx remotion render src/index.ts ACPO-Vertical out/ACPO_TikTok.mp4 --codec=h264 --crf=18
```

Pour utiliser un Chromium déjà installé : variable d'environnement `REMOTION_CHROME`.
Les captures d'écran viennent de `docs/captures` (mode démonstration, signalé à l'écran).
Polices : Space Grotesk et Inter (licence SIL Open Font License).

## Musique

Composition originale, générée par synthèse avec `music/compose.py` (NumPy et SciPy, aucun échantillon externe) : elle est libre de droits.
110 BPM, la mineur, calée sur le montage (nappe, arpège, basse, percussions, montée avant les écrans, fondu final).

```bash
python presentation/music/compose.py music.wav
ffmpeg -i music.wav -b:a 192k presentation/video/public/music.mp3
```
