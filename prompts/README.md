# MeraBeta Build Prompts

Open `START_HERE.md`, copy the one line for the session you are on, and paste it into a fresh Claude session in this folder. Each line tells the session what to read and which prompt file to build.

| # | Prompt file | Needs from you |
|---|---|---|
| 1 | `01-foundation.md` | Nothing |
| 2 | `02-brain-and-safety.md` | Nothing |
| 3 | `03-moms-phone.md` | Nothing |
| 4 | `04-family-phones.md` | Nothing |
| 5 | `05-noise-and-hardening.md` | Nothing |
| 6 | `06-real-testing-and-submission.md` | The three inputs below |

Sessions 1–5 run without stopping, in mock mode, using no Gnani credits. A session ends with `SESSION N COMPLETE`, and then you start the next one. Sessions hand over through `docs/PROGRESS.md`.

## Before Session 6
- `reference_voice.wav` in the `MeraBeta` folder: 15–30 seconds of your own voice, recorded fresh in a quiet room
- `inputs/marwadi_phrases.txt`: 20–30 things Mom would really say
- `inputs/challenge_rules.txt`: the submission rules, including whether a real cloned voice is allowed
