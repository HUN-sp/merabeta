# Session 5 of 6: Noise testing and hardening

Follow CLAUDE.md Section 7.1: no blockers, no slowing down. Read docs/PROGRESS.md and docs/API_CONTRACT.md first. This session needs nothing from the user and makes NO live Gnani or Groq calls.

## GOAL
Build the household noise test for the Noise Canceller award and make the app reliable enough for a live demo.

## BUILD
1. Household noise sources: ceiling fan, pressure cooker whistle, and TV-style background voices. Generate them in code (numpy), so there are no licence problems. Do not use copyrighted TV audio or real recordings.
2. A live noise toggle in the demo panel. It mixes the chosen noise into the microphone audio BEFORE it goes to speech-to-text, plays it audibly, and has a level control. No ffmpeg: mix in the browser with Web Audio, or in the backend with numpy on WAV.
3. A benchmark tool that:
   - mixes test clips with each noise type at several signal-to-noise levels
   - sends them to speech-to-text
   - scores word accuracy and intent accuracy
   - writes a results table
   It has a dry-run mode that prints how many API calls it would make, and needs an explicit `--live` flag to spend credits. In this session run only dry-run and mock mode.
4. Optional audio cleanup (such as a high-pass filter or noise gate), implemented as a switch that is OFF by default. It cannot be measured without real speech-to-text, so Session 6 decides whether to turn it on.
5. A credit guard: a live-call counter with a configurable limit and a warning before the limit.
6. Hardening:
   - timeouts and friendly fallbacks for Gnani and Groq failures
   - fallback from cloned voice to Timbre
   - automatic WebSocket reconnect that keeps session state
   - safe handling of empty audio, clips over 30 seconds, and microphone permission refused
7. An offline demo mode: once audio is cached (mock-generated is fine), the whole story runs with the network off.
8. A review of the three invariants, the synthetic data rule and secret handling. Fix what you find and list it in docs/PROGRESS.md.

## RULES
Never invent benchmark numbers. Report only that the tool works in dry-run or mock mode. Any number in a results table must come from a real run, labelled with its date and settings.

## DONE WHEN
- `pytest` passes, including simulated Gnani and Groq failures.
- Noise can be heard and toggled in the browser (check with Playwright where possible).
- The benchmark dry run prints the planned number of calls.
- The full demo completes with the network disabled, using cached audio.

## FINISH
In docs/PROGRESS.md, add a "Needed for Session 6" list with exactly what the user must provide. Commit, and end with: `SESSION 5 COMPLETE. Next: provide the Session 6 inputs, then start Session 6.`
