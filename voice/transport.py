"""Multiplex text and live PCM into the same bounded NDJSON event stream."""

from __future__ import annotations

import queue
import threading
import time


def voice_events(
    events,
    voice,
    *,
    synthesize: bool = False,
    timeout: float = 900,
    buffer_response: bool | None = None,
):
    if not getattr(voice, "ready", False) or not callable(getattr(voice, "subscribe_audio", None)):
        yield from events
        return
    canceled = threading.Event()
    messages: queue.Queue = queue.Queue(maxsize=512)
    with voice.subscribe_audio() as audio:

        def put(event):
            while not canceled.is_set():
                try:
                    messages.put(event, timeout=0.1)
                    return
                except queue.Full:
                    pass

        def produce():
            request_id = None
            final = {"type": "done"}
            try:
                options = {} if buffer_response is None else {"buffer_response": buffer_response}
                request_id = voice.start_response(**options) if synthesize else None
                for event in events:
                    if canceled.is_set():
                        break
                    if event.get("type") == "done":
                        final = event
                        continue
                    if synthesize and request_id is not None and event.get("type") == "delta":
                        if voice.active_request_id == request_id:
                            voice.feed_text(event.get("text", ""))
                    put(event)
            except Exception as exc:
                put({"type": "error", "error": str(exc)})
            finally:
                if synthesize and request_id is not None and voice.active_request_id == request_id:
                    voice.finish_response()
                put({"type": "_text_done", "final": final})

        producer = threading.Thread(target=produce, daemon=True, name="eva-text-audio")
        producer.start()
        text_done = audio_done = False
        final = {"type": "done"}
        deadline = time.monotonic() + timeout
        prefer_audio = True
        try:
            while not (text_done and audio_done):
                if time.monotonic() >= deadline:
                    yield {
                        "type": "audio_error",
                        "error": "Sprachausgabe hat das Zeitlimit überschritten.",
                    }
                    break
                try:
                    primary, secondary = (audio, messages) if prefer_audio else (messages, audio)
                    try:
                        event = primary.get_nowait()
                    except queue.Empty:
                        event = secondary.get(timeout=0.02)
                    prefer_audio = not prefer_audio
                except queue.Empty:
                    if text_done and voice.active_request_id is None and audio.empty():
                        audio_done = True
                    continue
                kind = event.get("type")
                if kind == "_text_done":
                    text_done, final = True, event["final"]
                else:
                    if kind in {"audio_end", "audio_error", "error"}:
                        audio_done = True
                    yield event
            yield final
        finally:
            canceled.set()
            if not (text_done and audio_done):
                voice.stop()
            producer.join(timeout=2)
