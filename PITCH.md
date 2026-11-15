# MeraBeta: Solution Pitch

**A voice helper that guides an elderly parent through a phone task in their child's own cloned voice. It never taps for them, and it calls the family when they get stuck.**

## The problem
Millions of Indian parents in their late 50s are capable, but were never taught smartphone UI. A college approval link in an SMS, an OTP, an English insurance email or a bill payment leaves them stuck. Today the fix is a video call: *"tap the green icon… now the blue link…"*. That is how MeraBeta started: my mother could not find the SMS app to approve my college leave.

Existing AI agents would simply tap for her. On a phone with banking, UPI and OTPs, parents do not trust that, and they are right not to.

## The solution
MeraBeta automates the child's guidance call, not the phone.
- **Guides, never acts.** A pulsing ring points at the next button, and the child's cloned voice explains it in the family's language. Only her own tap moves the task forward. "Beta, tum hi daba do" ("just press it for me") is refused kindly. This rule is enforced by the code structure, not by trusting an LLM.
- **Infinite patience.** Wrong taps, repeated questions and distress phrases raise a struggle score. The ring grows and the explanation gets simpler.
- **Safe escalation.** If she stays stuck, or hesitates on an OTP, PIN or payment screen, her screen freezes safely. Family members are called in order, and anyone who misses the call gets a WhatsApp handover packet before the next person is called. The packet holds the task, the stuck button, a screen snapshot and her last words, with OTPs and PINs masked.
- **The family takes over.** Whoever answers sees a redacted view of her screen and moves the ring remotely. She still taps herself.
- **Scam protection.** Tasks are sent by the child, risky steps need the child's OK, and "Read this message to me" flags suspicious links, codes and urgency.

## How Gnani.ai is used
| Model | Role |
|---|---|
| `prisma-v3.0` STT | Understands Hindi and Hinglish using per-language keyterms and substitution rules |
| `vachana-vc-v1` voice cloning | Every line is spoken in the child's own voice, from a 29-second sample |
| `timbre-v2.5` TTS | Automatic fallback voice |

TTS calls go through one request at a time behind a lock, and the audio is cached, so repeat demos cost zero credits. Groq `gpt-oss-120b` classifies intent as JSON only, with no tools. Safety phrases are matched by keyword before the LLM is called.

## Evidence (real Gnani calls, 14 Hindi clips)
- Word accuracy is **78.6% on clean audio**. Under synthetic household noise at 0 dB it is **64–77%**:
  - ceiling fan 64.3%
  - pressure cooker 77.1%
  - TV-style voices 67.1%
- **Over a simulated 8 kHz phone line**, accuracy drops to 44% only in the hardest case, TV voices at 0 dB.
- **Groq** returned valid JSON on every call in about 1.5–1.8 s, and the OTP was masked before Groq saw it.
- **Test suites:** 387 backend tests and 57 browser tests check zero agency, escalation order and redaction.

## Status
A working end-to-end prototype on a **simulated** Android phone with five tasks. Speech, voice and LLM calls are real. Calls and WhatsApp are simulated behind `place_call()` / `send_whatsapp()`, ready for real providers.

**Next steps:** an Android accessibility helper (built, untested on a device), native-speaker review of dialect packs such as Marwadi, and a larger holdout benchmark.

**Repository:** https://github.com/HUN-sp/merabeta
