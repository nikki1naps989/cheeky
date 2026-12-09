# Video Studio

The editing engine behind the upload-and-review workflow. You drop raw footage in one
folder. It comes back as a reviewable draft plus a ready-to-finish project for a human editor.

## What it does to every video

1. **Transcribes** with word-level timing (faster-whisper, runs on your computer).
2. **Plans the edit like an agency editor** (Claude Opus 5.5, prompt in `prompts/editor_system.md`):
   finds the hook anywhere in the take and opens on it, builds hook → context → value → payoff → CTA,
   removes retakes and rambling, splits long footage into up to 3 clips, writes titles, caption and
   hashtags in your brand voice, and flags quality and **therapist-compliance** problems
   (client details, outcome promises, crisis topics without 988).
3. **Renders a draft**: tight cuts (filler and dead air removed), reframe to 9:16, punch-in zooms on
   alternate cuts, voice cleanup (rumble cut, denoise, de-harsh, compression), loudness to -14 LUFS,
   and word-by-word captions in brand colours.
4. **Builds the editor hand-off**: a timeline file that opens in Premiere Pro or DaVinci Resolve with
   every cut, zoom and B-roll marker in place, plus `EDITOR-BRIEF.md` with exactly what to add.

## Output for each clip

| File | For |
| --- | --- |
| `NN-name.mp4` | Full-quality draft (1080x1920) |
| `NN-name.preview.mp4` | Small copy for review in Marketing HQ |
| `NN-name.premiere-resolve.xml` | Editor opens this to finish |
| `EDITOR-BRIEF.md` | Hook, B-roll list, on-screen text, flags, brand rules |
| `NN-name.srt`, `captions.ass` | Captions |
| `manifest.json` (job folder) | What Marketing HQ reads |

## Setup (one time, on your Mac)

Needs Google Drive for Desktop installed and signed in. Then:

```bash
bash setup-mac.sh "$HOME/Library/CloudStorage/GoogleDrive-<you>/My Drive/Video Studio"
```

This installs FFmpeg and the Python packages, creates the folders, signs in to Claude once
(`ant auth login`, or set `ANTHROPIC_API_KEY`), and starts the watcher at every login.

## Use

Watch your synced Google Drive folder (recommended):

```bash
python -m studio watch "~/Google Drive/My Drive/Video Studio"
```

It creates `1 - Drop videos here/` — make one subfolder per brand (`nikki`, `vital-minds`,
`unfiltered-woman`, `maternal-minds`) and drop videos in. Optional: a `.txt` with the same name
as the video tells the editor what you want ("ADHD morning routine, make it funny").
Results appear in `2 - Ready for review/`.

One file by hand:

```bash
python -m studio process take.mov --brand nikki --brief "why you're always tired"
```

## How it connects to Marketing HQ

- The weekday **Marketing Manager daily run** reads new `manifest.json` files from
  `2 - Ready for review` and adds a card to the **Video Studio** board in Marketing HQ.
- Your choice on each card flows back:
  - **Approve** → the daily run schedules it in Blotato.
  - **Send to editor** → the clip folder is shared with your finishing editor; their final file
    comes back as a **Final check** card.
  - **Request changes** → the daily run writes `changes.json` into the job folder; this watcher
    re-edits with your notes and the new draft comes back for review.

## Brands

`brands/*.json` holds voice, audience, CTA, rules and caption style per brand.
**Colours and fonts are placeholders** until the real brand kits are pulled in.

## Tests

```bash
python -m pytest -q tests
```

## Limits (honest)

- The AI plan is a strong rough cut, not a finished edit. B-roll, sound design, colour and final
  pacing are the finishing editor's job — that is where "agency quality" comes from.
- Reframing is a centred crop with headroom, not face tracking. Film with yourself centred.
- No client footage, sessions or identifiable client information, ever.
