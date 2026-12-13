# Pigeon Head-Bobbing 3D Explainer (GitHub Actions Renderer)

This repository renders a **720×1280 (9:16) 30fps MP4** explainer video in the style of your reference clip, with a **reworded script**, **3D Three.js scene** (articulated pigeon with hold-and-snap head-bobbing vs. steady treadmill walking, park bench, mascot, and hedges), **HUD tracking overlays**, **eye-view schematic callout**, **highlighted subtitles**, and **AI voiceover (`edge-tts`)**.

## Render on GitHub (Zero Local Setup)

1. **Create a new GitHub repository** and upload/push all files from this folder (make sure `.github/workflows/render.yml` is included).
2. Open your repository on GitHub and click the **Actions** tab.
3. Select **Render Explainer Video** in the left sidebar and click **Run workflow**.
4. Wait ~2–4 minutes for the job to finish, then download **`pigeon-explainer-video`** (`pigeon_explainer.mp4`) from the **Artifacts** section at the bottom of the workflow run.

## Customize Script, Voice, or Mascot Text

Edit `script_config.json`:
- `captions`: Update the `text`, `start`/`end` timestamps, and `highlights` (yellow underlined words).
- `voice`: Any `edge-tts` voice (default: `en-US-AndrewNeural`).
- `mascot_label`: Text printed on the blue character's chest (default: `BRAIN BYTE`).
