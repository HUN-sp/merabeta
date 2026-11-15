# 60-second demo video: script and shot list

Rules from the challenge that this script follows: it says plainly that the phone, calls and WhatsApp are **simulated**, it shows the **real** Gnani calls working, and it uses only synthetic data. Record at 1920x1080.

## Before you record (5 minutes)
1. In `.env` set `LIVE_APIS=true` and `ESCALATE_AFTER_SECONDS=8` (so the family call happens quickly).
2. Start: `powershell -File scripts/dev.ps1`
3. Open **http://127.0.0.1:5173/?start=child&pack=hindi** at 1920x1080 and click the page once (browsers need a click before playing audio).
4. Do one dry run of the whole script, then reset with the demo panel (`&panel=1`, "Reset demo"). The voice lines are cached, so the second run is instant.
5. Close other windows, notifications and anything with real names or numbers.
6. Record the screen with Windows Game Bar (Win+G). Use your own voice-over, or captions only.

## Timeline (about 60 seconds)

| Time | On screen | Say (voice-over) | On-screen text |
|---|---|---|---|
| 0-7 s | Your face or a still of an SMS on a phone, then the stage | "Last week my mother couldn't find the SMS app. I had to guide her tap by tap on a video call." | *Real story* |
| 7-17 s | Vinay's phone: click **College leave approval**. Mom's phone shows "Vinay sent you a task"; the helper greets her in the cloned voice | "So I built MeraBeta. I send the task. It guides her in **my own cloned voice**, in Hindi." | *Gnani voice cloning (vachana-vc-v1)* |
| 17-27 s | Mom taps the red ring. Then she holds **Hold to talk** and says "बेटा, तुम ही दबा दो". The helper refuses; the ring grows | "She asks it to just press the button. It **refuses** and shows her where to press. It never taps for her." | *Zero agency: the AI never taps* |
| 27-40 s | Mom taps wrong three times. Screen freezes. Vinay misses the call, then Neha Didi answers. Cut to Neha's phone: Mom's screen, then she taps a button and the ring moves on Mom's phone | "If she's stuck, it freezes her screen and calls the family in order, with a briefing that has no codes in it. The one who answers sees her screen and moves the ring. She still taps herself." | *Family cascade · remote pointer* |
| 40-47 s | Next task reaches the OTP step: Mom's screen says "Checking with Vinay"; Vinay presses **Yes, go ahead** | "Before any OTP or payment, it waits for my OK." | *Child approves risky steps* |
| 47-54 s | The benchmark table from the README (ceiling fan, cooker, TV) | "With fan, cooker and TV noise at 0 dB, Gnani's speech recognition still gets 64 to 77 percent of words right on my Hindi test clips." | *Prisma v3.0 · 14 clips · synthetic noise* |
| 54-60 s | Plain screen with the text below | "This is a prototype: the phone, calls and WhatsApp are simulated. Gnani speech, my cloned voice and the AI are real." | see closing card |

## Closing card (last 6 seconds, text on screen)

> **MeraBeta: the child sends the task. It never taps. The family is pulled in when she's stuck.**
> Prototype: simulated phone, calls and WhatsApp. Real Gnani speech and cloned voice.
> **Next:** a real Android helper that reads on-screen labels, so tasks work across apps and updates.
> #GreatIndianAIInternshipChallenge #GnaniAI

If you have a few spare seconds, the "Beyond the prototype" line in the closing card is the part of the README that answers "would this work on real apps?" (see the README section of the same name).

## Do not say
- Do not say it works on real apps or real phones. It does not yet.
- Do not quote the 97.8% intent figure from the notes. It was tuned on the same clips, so it is not a fair number.
- Do not show `.env`, the API keys, `reference_voice.wav` or the `data/` folder.
- Do not use the real names of family members. Only Vinay and the fictional contacts appear.

## Backup plan if something fails while recording
- **Microphone doesn't work:** type the sentence in the box instead ("Beta tu hi daba de"); the result is the same refusal.
- **No sound:** click the page once, then check the volume. The captions on screen carry the same words.
- **Groq is slow or rate-limited:** the app falls back to a pre-written line. Just continue; do not retry on camera.
- **Family call is too slow:** lower `ESCALATE_AFTER_SECONDS` in `.env` and restart.

## Post text (LinkedIn / X), post it BEFORE you submit
> My mother couldn't find the SMS app when my college needed her approval, so I guided her by video call, tap by tap. I built MeraBeta for the @Gnani.ai Great Indian AI Internship Challenge: it guides parents in the child's own cloned voice, never taps for them, freezes risky screens and calls the family when they're stuck. Prototype with a simulated phone; real Gnani speech and voice cloning. #GreatIndianAIInternshipChallenge #GnaniAI
> [link to video] [link to repo]
