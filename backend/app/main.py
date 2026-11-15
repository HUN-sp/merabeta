"""MeraBeta backend: health, language packs, session WebSocket, speech audio."""
from __future__ import annotations

import json
import logging
import socket
import uuid
from contextlib import asynccontextmanager

from fastapi import Body, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, Response

from . import demo_pages, noise
from .brain import Brain
from .config import Settings
from .credit_guard import CreditGuard
from .errors import ApiError
from .gnani import GnaniClient
from .groq_client import GroqClient
from .languages import load_all, validate_pack_for_workflows
from .recordings import RecordingError, RecordingStore
from .session import Session
from .sessions import SessionRegistry
from .setup_store import SetupError, SetupStore
from .workflow import load_all_workflows

VERSION = "0.5.0"
MAX_SPEECH_REGISTRY = 2000
log = logging.getLogger("merabeta.main")


def lan_ip() -> str | None:
    """This computer's address on the home Wi-Fi (what a phone on the same network can reach). No packet is sent."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))
            return sock.getsockname()[0]
    except OSError:
        return None


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # A broken pack, workflow or family file stops startup (fail loudly).
        app.state.packs = load_all(settings.languages_dir)
        app.state.workflows = load_all_workflows(settings.workflows_dir)
        app.state.setup = SetupStore(
            default_circle_path=settings.family_circle_path,
            saved_path=settings.data_dir / "family_setup.json",
            packs=app.state.packs,
            default_pack_id=settings.default_pack_id,
        )
        app.state.family = app.state.setup.circle
        for pack in app.state.packs.values():
            for wf in app.state.workflows.values():
                validate_pack_for_workflows(pack, wf.required_line_ids())
        yield
        await app.state.sessions.close_all()
        await app.state.gnani.aclose()
        await app.state.groq.aclose()

    app = FastAPI(title="MeraBeta", version=VERSION, lifespan=lifespan)
    app.state.settings = settings
    app.state.guard = CreditGuard(settings.live_calls_path, settings.live_call_limit, settings.live_call_warn_fraction)
    app.state.gnani = GnaniClient(settings, guard=app.state.guard)  # ONE client => ONE tts lock for the whole app
    app.state.groq = GroqClient(settings, guard=app.state.guard)
    app.state.sessions = SessionRegistry(settings.session_grace_s)
    app.state.noise_cache = {}
    app.state.recordings = RecordingStore(settings.reference_voice_path, settings.benchmark_dir)
    app.state.brain = Brain(app.state.groq)
    app.state.speech = {}  # speech_id -> text (what GET /api/speech/{id} will say)

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "live_apis": settings.live, "offline_demo": settings.offline_demo,
                "audio_cleanup": settings.audio_cleanup, "version": VERSION}

    @app.get("/api/usage")
    async def usage():
        """Live-call counter (real Gnani/Groq calls only), its limit and whether the warning level is reached."""
        return {**app.state.guard.status(), "live_apis": settings.live, "offline_demo": settings.offline_demo}

    @app.get("/api/noise")
    async def noise_list():
        return noise.noise_info()

    @app.get("/api/noise/{kind}")
    async def noise_wav(kind: str, seconds: float = Query(8.0, ge=1.0, le=noise.MAX_NOISE_SECONDS)):
        """Generated household noise (16 kHz mono WAV, RMS 0.1, loops cleanly). Deterministic, no recordings."""
        if kind not in noise.NOISE_KINDS:
            raise HTTPException(404, "unknown noise kind")
        key = (kind, round(seconds, 2))
        cache: dict = app.state.noise_cache
        if key not in cache:
            if len(cache) > 12:
                cache.clear()
            cache[key] = noise.write_wav(noise.generate(kind, seconds), noise.SAMPLE_RATE)
        return Response(cache[key], media_type="audio/wav", headers={"Cache-Control": "public, max-age=86400"})

    # ---- real-phone testing: the pages the phone's browser opens, and what to type into the Android helper -------
    @app.get("/leave", response_class=HTMLResponse)
    async def leave_page():
        return demo_pages.approval_page()

    @app.get("/leave/otp", response_class=HTMLResponse)
    async def leave_otp_page():
        return demo_pages.otp_page()

    @app.get("/leave/done", response_class=HTMLResponse)
    async def leave_done_page():
        return demo_pages.done_page()

    @app.get("/leave/declined", response_class=HTMLResponse)
    async def leave_declined_page():
        return demo_pages.declined_page()

    @app.get("/api/phone/info")
    async def phone_info(request: Request):
        """Everything needed to pair a real Android phone on the same Wi-Fi. LAN only, synthetic text only."""
        ip = lan_ip()
        base = f"http://{ip}:{request.url.port or 8000}" if ip else None
        wf = app.state.workflows.get(settings.default_workflow_id)
        template = (wf.real_setup.get("sms_template") if wf else None) or ""
        return {
            "server_url": base,
            "leave_url": f"{base}/leave" if base else None,
            "sms_text": template.replace("{leave_url}", f"{base}/leave") if base else None,
            "workflows": [w.workflow_id for w in app.state.workflows.values() if w.real_ready],
            "phone_sessions": [sid for sid, s_ in app.state.sessions._sessions.items() if s_.client == "phone"],
        }

    @app.get("/api/workflows")
    async def workflows():
        """The things Mom can be helped with (scenarios). Titles are the English captions of the default pack."""
        pack = app.state.packs.get(app.state.setup.pack_id) or next(iter(app.state.packs.values()))
        return [
            {
                "workflow_id": w.workflow_id,
                "title": pack.render_caption(w.title_line),
                "steps": len(w.steps),
                "high_risk": any(st.high_risk for st in w.steps),
                "real_ready": w.real_ready,   # true when the Android helper knows how to find every button
            }
            for w in app.state.workflows.values()
        ]

    @app.get("/api/languages")
    async def languages():
        return [
            {
                "pack_id": p.pack_id,
                "display_name": p.display_name,
                "kind": p.kind,
                "relation_words": dict(p.relation_words),
                "lines_needing_review": p.needs_review_count(),
            }
            for p in app.state.packs.values()
        ]

    # ---- family setup: language pack, relation words, trusted contacts (saved by the backend) --------------
    @app.get("/api/setup")
    async def get_setup():
        return app.state.setup.view()

    @app.put("/api/setup")
    async def put_setup(payload: dict = Body(...)):
        try:
            return app.state.setup.update(payload)
        except SetupError as e:
            raise HTTPException(422, detail=e.problems) from e

    @app.delete("/api/setup")
    async def reset_setup():
        """Back to the shipped defaults (also used by the demo operator and the tests)."""
        app.state.setup.reset()
        return app.state.setup.view()

    # ---- Record page: your own reference voice and benchmark sentences (saved on THIS computer only) ----------
    LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}
    MAX_UPLOAD = 40 * 1024 * 1024

    def local_only(request: Request) -> None:
        """These endpoints write files on disk, so they only answer to the computer the app runs on."""
        host = request.client.host if request.client else ""
        if host not in LOCAL_HOSTS:
            raise HTTPException(403, "recordings can only be saved from the computer the app is running on")

    async def upload(request: Request) -> bytes:
        local_only(request)
        if int(request.headers.get("content-length") or 0) > MAX_UPLOAD:
            raise HTTPException(413, "recording is too large")
        data = await request.body()
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "recording is too large")
        return data

    @app.get("/api/recordings")
    async def recordings_overview(request: Request):
        local_only(request)
        return app.state.recordings.overview(embedding_exists=app.state.gnani.load_embedding() is not None)

    @app.get("/api/recordings/suggestions")
    async def recording_suggestions(request: Request, pack: str | None = Query(None)):
        """Sentences to read for the test clips, taken from the language pack (never from app code)."""
        local_only(request)
        chosen = app.state.packs.get(pack or app.state.setup.pack_id) or next(iter(app.state.packs.values()))
        return {
            "pack_id": chosen.pack_id,
            "DELEGATE_ACTION_TO_AI": chosen.delegate_phrases[:6],
            "DISTRESS": chosen.distress_phrases[:6],
            "HELP": [],
        }

    @app.post("/api/recordings/reference")
    async def save_reference(request: Request):
        data = await upload(request)
        try:
            saved = app.state.recordings.save_reference(data)
        except RecordingError as e:
            raise HTTPException(422, str(e)) from e
        return {"saved": True, "seconds": round(saved.seconds, 1), "sample_rate": saved.sample_rate,
                "overview": app.state.recordings.overview(embedding_exists=app.state.gnani.load_embedding() is not None)}

    @app.delete("/api/recordings/reference")
    async def delete_reference(request: Request):
        local_only(request)
        return {"deleted": app.state.recordings.delete_reference()}

    @app.get("/api/recordings/reference.wav")
    async def play_reference(request: Request):
        local_only(request)
        path = app.state.recordings.reference_path
        if not path.is_file():
            raise HTTPException(404, "no reference voice recorded yet")
        return Response(path.read_bytes(), media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.post("/api/recordings/clips")
    async def save_clip(request: Request, intent: str = Query(...), said: str = Query("", max_length=600)):
        data = await upload(request)
        try:
            clip = app.state.recordings.add_clip(data, intent, said)
        except RecordingError as e:
            raise HTTPException(422, str(e)) from e
        return {"saved": True, "clip": clip, "overview": app.state.recordings.overview()}

    @app.get("/api/recordings/clips/{clip_id}.wav")
    async def play_clip(clip_id: str, request: Request):
        local_only(request)
        path = app.state.recordings.clip_path(clip_id)
        if path is None:
            raise HTTPException(404, "unknown clip")
        return Response(path.read_bytes(), media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.delete("/api/recordings/clips/{clip_id}")
    async def delete_clip(clip_id: str, request: Request):
        local_only(request)
        if not app.state.recordings.delete_clip(clip_id):
            raise HTTPException(404, "unknown clip")
        return {"deleted": True, "overview": app.state.recordings.overview()}

    @app.get("/api/speech/{speech_id}")
    async def speech(speech_id: str):
        """WAV of a line the helper spoke, in the cloned voice (Timbre if no embedding yet).
        Synthesis goes through the shared lock + disk cache inside GnaniClient."""
        text = app.state.speech.get(speech_id)
        if text is None:
            raise HTTPException(404, "unknown speech id")
        gnani: GnaniClient = app.state.gnani
        try:
            audio, voice = await gnani.speak(text)
        except ApiError as e:
            raise HTTPException(502, f"speech synthesis failed: {type(e).__name__}") from e
        # Stand-in beeps (mock mode) are never cached by the browser; real speech may be.
        cache = "no-store" if settings.mock_mode else "private, max-age=3600"
        return Response(audio, media_type="audio/wav", headers={"Cache-Control": cache, "X-Voice": voice})

    @app.websocket("/ws/session")
    async def ws_session(
        ws: WebSocket,
        pack: str | None = Query(None),
        workflow: str | None = Query(None),
        resume: str | None = Query(None, alias="session"),
        client: str | None = Query(None),
        observe: str | None = Query(None),
        start: str | None = Query(None),
    ):
        await ws.accept()
        registry: dict[str, str] = app.state.speech
        if len(registry) > MAX_SPEECH_REGISTRY:
            registry.clear()
        sessions: SessionRegistry = app.state.sessions
        token = uuid.uuid4().hex

        if observe:
            await _observe(ws, sessions, observe)
            return

        async def sink(event: dict) -> None:
            try:
                await ws.send_json(event)
            except (RuntimeError, WebSocketDisconnect):
                pass  # client went away; the receive loop will end the session

        session = sessions.get(resume)
        if session is not None:
            # Same browser, dropped connection: continue the same story (no restart).
            session.sink = sink
            sessions.attach(session, token)
            await session.resume_after_reconnect()
        else:
            setup: SetupStore = app.state.setup
            try:
                session = Session(
                    packs=app.state.packs, workflows=app.state.workflows, family=setup.circle,
                    brain=app.state.brain, gnani=app.state.gnani, settings=settings, sink=sink,
                    speech_registry=registry, pack_id=pack or setup.pack_id, workflow_id=workflow,
                    relation_overrides=setup.relation_words if not pack or pack == setup.pack_id else None,
                )
            except KeyError as e:
                await ws.send_json({"type": "error", "seq": 0, "code": "bad_request", "message": str(e)})
                await ws.close(code=4400)
                return
            session.client = "phone" if client == "phone" else "web"
            session.child_mode = start == "child"   # wait until the child sends a task (REVIEW P1 #5)
            session.waiting = session.child_mode
            sessions.add(session)
            sessions.attach(session, token)
            await session.start()
        try:
            while True:
                incoming = await ws.receive()
                if incoming["type"] == "websocket.disconnect":
                    break
                try:
                    if incoming.get("bytes") is not None:
                        await session.handle_audio(incoming["bytes"])
                    elif incoming.get("text") is not None:
                        try:
                            message = json.loads(incoming["text"])
                        except ValueError:
                            message = None
                        if not isinstance(message, dict):
                            await sink({"type": "error", "seq": 0, "code": "bad_json", "message": "send a JSON object"})
                            continue
                        await session.handle(message)
                except WebSocketDisconnect:
                    raise
                except Exception:  # noqa: BLE001 - one bad message must never take the session down
                    log.exception("unexpected error while handling a message")
                    await sink({"type": "error", "seq": 0, "code": "internal", "message": "something went wrong"})
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            sessions.detach(session, token)  # kept for a grace period so a reconnect can continue it

    return app


async def _observe(ws: WebSocket, sessions: SessionRegistry, which: str) -> None:
    """A READ-ONLY connection to a session that a real phone owns (the laptop stage uses it to show the family phones).

    It receives the same events as the phone, except speech for Mom. It can send `ping` and `resume` (the family
    member releasing the freeze) and nothing else: no tap, no utterance, no restart. Mom's phone stays the only
    thing that can move the story forward."""
    session = sessions.latest("phone") if which == "latest" else sessions.get(which)
    if session is None:
        await ws.send_json({"type": "error", "seq": 0, "code": "no_session", "message": "no phone is connected yet"})
        await ws.close(code=4404)
        return

    async def sink(event: dict) -> None:
        if event.get("type") == "speak" and event.get("audience") == "mom":
            return  # her voice plays on her phone only
        await ws.send_json(event)

    try:
        await session.attach_observer(sink)
        while True:
            incoming = await ws.receive()
            if incoming["type"] == "websocket.disconnect":
                break
            text = incoming.get("text")
            if text is None:
                continue
            try:
                message = json.loads(text)
            except ValueError:
                continue
            kind = message.get("type") if isinstance(message, dict) else None
            if kind == "ping":
                await ws.send_json({"type": "pong", "seq": 0, "ts": 0, "caused_by": "ping"})
            elif kind == "resume":
                await session.handle({"type": "resume"})
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        if sink in session.observers:
            session.observers.remove(sink)


app = create_app()
