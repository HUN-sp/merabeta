# Session 6 of 6: Real voice, real testing and submission

Follow CLAUDE.md Section 7.1 (no slowing down). This is the only session that uses real credentials and the user's real voice, so it has deliberate stops for the user, marked STOP below. Read docs/PROGRESS.md and docs/API_CONTRACT.md first, including "Needs real testing".

## GOAL
Move from mock mode to the real APIs, find out what actually works, and get the project ready to submit.

## FIRST
Check that these exist: `reference_voice.wav`, `inputs/marwadi_phrases.txt`, `inputs/challenge_rules.txt`. If anything is missing, stop and list exactly what is missing. Read the rules and tell me straight away if anything conflicts with what we built, especially the real cloned voice and the 100% synthetic data rule. Ask me for the current credit balance and agree a spending limit before any live call.

## WORK IN THIS ORDER
1. Create the speaker embedding once and cache it. Synthesise 5 short lines. STOP so I can listen and judge the voice and the Marwadi pronunciation.
2. If the Marwadi voice is poor, try spelling changes first. If still poor, the `hindi` pack is used for spoken replies. I make that decision.
3. Use my phrases to improve the Marwadi pack: keyterms, substitution rules, distress and delegate phrases. Remember the 10-rule limit on `substitution_map` and the "no gloss" rule.
4. Show me every line marked `needs_review` as a simple list. STOP so I can correct them, then remove the flags.
5. Test speech-to-text with real speech from me, in quiet and with noise, including the real microphone path in the browser. Compare language hint settings, including `indic-auto`, and keep the best. Report real results only.
6. Pre-generate and cache every pack line. Report the credits used.
7. Run the noise benchmark within the agreed limit and save the results with date and settings. Decide, using that data, whether the audio cleanup switch goes on.
8. Run the full demo live 3 times and fix what breaks. Measure the time from Mom finishing speaking to the reply starting.

## THEN CREATE
- `README.md`: what it is, how to run it, the architecture, and an honest list of what is simulated (the phone, calls and WhatsApp)
- `docs/DEMO_SCRIPT.md`: a 60 second shot-by-shot demo script
- `docs/SUBMISSION_CHECKLIST.md`: based on the actual rules
- Draft LinkedIn and X posts using #GreatIndianAIInternshipChallenge and #GnaniAI

## RULES
Do not post anything publicly or push to any remote without asking me first. Any accuracy number we publish must come from a real saved run. Before finishing, scan the repo and its git history for secrets and real personal data.

## DONE WHEN
The demo runs live 3 times in a row, the offline backup works, and the checklist shows only items I must do myself.

## FINISH
Update docs/PROGRESS.md, commit, and end with: `SESSION 6 COMPLETE.`
