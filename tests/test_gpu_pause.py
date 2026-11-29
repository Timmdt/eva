import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Event, Lock
import unittest
from unittest.mock import Mock, patch

from desktop_agent.gpu_pause import gpu_control
from voice.config import VoiceConfig
from voice.voice_service import VoiceService


@unittest.skipUnless(hasattr(os, "getuid"), "The EVA model control uses a private Unix socket.")
class GPUControlTest(unittest.TestCase):
    def test_lease_prevents_concurrent_companion_work_and_restores_voice(self):
        voice = Mock(ready=True)
        busy = Lock()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "control.sock"
            with gpu_control(path, voice, busy), socket.socket(socket.AF_UNIX) as conn:
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                conn.settimeout(3)
                conn.connect(str(path))
                with conn.makefile("rwb") as protocol:
                    protocol.write(b"pause\n")
                    protocol.flush()
                    self.assertEqual(protocol.readline(), b"paused\n")
                    self.assertTrue(busy.locked())
                    voice.unload.assert_called_once()
                    voice.start.assert_not_called()
                    protocol.write(b"resume\n")
                    protocol.flush()
                    self.assertEqual(protocol.readline(), b"resumed\n")
                self.assertFalse(busy.locked())
                voice.start.assert_called_once_with(wait=False)
            self.assertFalse(path.exists())

    def test_busy_companion_keeps_current_work_and_models(self):
        voice = Mock(ready=True)
        busy = Lock()
        with TemporaryDirectory() as directory, busy:
            path = Path(directory) / "control.sock"
            with gpu_control(path, voice, busy), socket.socket(socket.AF_UNIX) as conn:
                conn.settimeout(3)
                conn.connect(str(path))
                conn.sendall(b"pause\n")
                self.assertEqual(conn.recv(24), b"busy\n")
        voice.unload.assert_not_called()
        voice.start.assert_not_called()

    def test_disappearing_client_releases_the_lease(self):
        restarted = Event()
        voice = Mock(ready=True)
        voice.start.side_effect = lambda **_: restarted.set() or True
        with TemporaryDirectory() as directory, patch("desktop_agent.gpu_pause.ABANDONED_LEASE_DELAY", 0):
            path = Path(directory) / "control.sock"
            with gpu_control(path, voice, Lock()):
                with socket.socket(socket.AF_UNIX) as conn:
                    conn.settimeout(3)
                    conn.connect(str(path))
                    conn.sendall(b"pause\n")
                    self.assertEqual(conn.recv(24), b"paused\n")
                self.assertTrue(restarted.wait(3))
        voice.start.assert_called_once_with(wait=False)

    def test_voice_unload_clears_stale_worker_readiness(self):
        audio = Mock()
        voice = VoiceService(VoiceConfig(enabled=True), audio_player=audio)
        process = Mock()
        process.poll.return_value = None
        voice._process = process
        voice._ready = True
        voice._ready_event.set()
        voice._send = Mock()
        voice.unload()
        voice._send.assert_called_once_with("shutdown")
        process.wait.assert_called_once()
        self.assertIsNone(voice._process)
        self.assertFalse(voice.ready)
        self.assertFalse(voice._ready_event.is_set())
        audio.shutdown.assert_not_called()
