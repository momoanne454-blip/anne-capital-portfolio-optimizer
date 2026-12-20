# Présentation d'ACPO

- **Diaporama** : créé sur Claude (13 diapositives, notes de l'orateur incluses), exportable en PowerPoint ou PDF.
- **Vidéo** : `video/`, projet [Remotion](https://www.remotion.dev) (1920×1080, 30 i/s, 63 s, sans son).

## Regénérer la vidéo

```bash
cd presentation/video
npm install
npx remotion studio            # aperçu et modifications
npx remotion render src/index.ts ACPO out/ACPO_presentation.mp4 --codec=h264 --crf=18
```

Pour utiliser un Chromium déjà installé : variable d'environnement `REMOTION_CHROME`.
Les captures d'écran viennent de `docs/captures` (mode démonstration, signalé à l'écran).
Polices : Space Grotesk et Inter (licence SIL Open Font License).
