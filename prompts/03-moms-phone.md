# Session 3 of 6: Mom's simulated phone

Follow CLAUDE.md Section 7.1: no blockers, no slowing down. Read docs/PROGRESS.md and docs/API_CONTRACT.md first. This session needs nothing from the user.

## GOAL
Build the simulated Android phone Mom uses, fully connected to the backend, so the complete leave-approval journey works in a browser in mock mode.

## BUILD
1. A realistic phone frame with ORIGINAL designs. Do not copy any real company's logos or branding. Screens: home screen with several app icons including decoys (such as a green chat app), Messages list, college SMS, approval page, synthetic OTP screen.
2. Every tap is sent to the backend as a tap event. The backend decides if it was right or wrong.
3. The pointer: a high-contrast pulsing ring and arrow on the target. It grows as struggle increases and stays correctly placed at different window sizes.
4. Speaking: a very large push-to-talk button. The browser records 16 kHz mono WAV itself (no ffmpeg anywhere), sends it to the backend and plays the reply. Audio plays one line at a time, never overlapping.
5. A large caption of what the helper is saying, and a type-instead-of-speak box (the main way to test, and the demo backup).
6. The calm freeze overlay. While it shows, taps must not reach the phone screens.
7. Clear states for listening, thinking and speaking, and a calm message if the connection drops.

## DESIGN
For a 56+ year old user: large text, strong contrast, few things on screen, warm and calm, nothing scary or technical. All user-facing text comes from the active language pack.

## RULES
The frontend must have no code path that taps, clicks or submits for Mom. If message formats must change, update docs/API_CONTRACT.md.

## DONE WHEN
Using Playwright in mock mode, with screenshots saved in `docs/screenshots/`:
- the full journey completes using only simulated taps
- a wrong tap makes the ring bigger
- asking the AI to tap is refused and nothing happens
- three struggles freeze the screen and block taps
Automation cannot test the real microphone: record "microphone path untested" under "Needs real testing" in docs/PROGRESS.md.

## FINISH
Update docs/PROGRESS.md, commit, and end with: `SESSION 3 COMPLETE. Next: start Session 4.`
