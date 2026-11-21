"""Conservative spectral noise reduction after synthesis, with unchanged timing."""

from __future__ import annotations


def _noise_interval(audio, sample_rate):
    """Find a quiet interior interval; never treat a steady voiced sound as noise."""
    import numpy as np

    if audio.size < sample_rate // 2:
        return None
    frame = max(1, round(sample_rate * 0.02))
    count = audio.size // frame
    power = np.mean(audio[: count * frame].reshape(count, frame) ** 2, axis=1)
    width, edge = 8, 5
    windows = np.convolve(power, np.ones(width) / width, mode="valid")
    start_frame = edge + int(np.argmin(windows[edge : len(windows) - edge]))
    start, end = start_frame * frame, (start_frame + width) * frame
    quiet = float(np.mean(audio[start:end] ** 2))
    speech = float(np.quantile(power, 0.9))
    if quiet < 1e-6 or speech < quiet * 10 ** (12 / 10):
        return None
    return start, end


def _filter_with_profile(audio, noise, sample_rate):
    import noisereduce
    import numpy as np

    cleaned = noisereduce.reduce_noise(
        y=audio,
        sr=sample_rate,
        y_noise=noise,
        stationary=True,
        prop_decrease=0.7,
        n_std_thresh_stationary=1.5,
        n_fft=512,
        win_length=512,
        hop_length=128,
        freq_mask_smooth_hz=150,
        time_mask_smooth_ms=40,
        use_tqdm=False,
        n_jobs=1,
    )
    cleaned = np.asarray(cleaned, dtype=np.float32)
    if cleaned.shape != audio.shape or not np.isfinite(cleaned).all():
        raise RuntimeError("Rauschminderung hat ungültiges Audio erzeugt.")
    return cleaned


def reduce_speech_noise(audio, sample_rate: int, *, strength: float = 0.7):
    """Estimate a quiet interior noise sample and return audio plus measured changes.

    This is an audio postprocess, not a parameter of the TTS model. The reference
    and the generated voice prompt remain unchanged. No speed/pitch processing.
    """
    import numpy as np

    if not 0 <= strength <= 1 or sample_rate <= 0:
        raise ValueError("Ungültige Stärke oder Abtastrate für die Rauschminderung.")
    original = np.asarray(audio, dtype=np.float32)
    if original.ndim != 1 or not np.isfinite(original).all():
        raise ValueError("Rauschminderung erwartet endliches Mono-Audio.")
    info = {"applied": False, "strength": strength, "method": "stationary_spectral_gate"}
    if strength == 0 or original.size < sample_rate // 2:
        return original.copy(), {**info, "reason": "disabled_or_short_audio"}

    frame = max(1, round(sample_rate * 0.02))
    count = original.size // frame
    power = np.mean(original[: count * frame].reshape(count, frame) ** 2, axis=1)
    width = 8  # 160 ms; skip the first/last 100 ms to avoid padding and end silence.
    edge = 5
    windows = np.convolve(power, np.ones(width) / width, mode="valid")
    start_frame = edge + int(np.argmin(windows[edge : len(windows) - edge]))
    start, end = start_frame * frame, (start_frame + width) * frame
    quiet_power = float(np.mean(original[start:end] ** 2))
    speech_power = float(np.quantile(power, 0.9))
    if quiet_power < 1e-6:  # Below -60 dBFS: avoid processing already quiet audio.
        return original.copy(), {**info, "reason": "noise_already_low"}
    if speech_power < quiet_power * 10 ** (12 / 10):
        return original.copy(), {**info, "reason": "no_reliable_quiet_interval"}

    import noisereduce

    cleaned = noisereduce.reduce_noise(
        y=original,
        sr=sample_rate,
        y_noise=original[start:end],
        stationary=True,
        prop_decrease=strength,
        n_std_thresh_stationary=1.5,
        n_fft=512,
        win_length=512,
        hop_length=128,
        freq_mask_smooth_hz=150,
        time_mask_smooth_ms=40,
        use_tqdm=False,
        n_jobs=1,
    )
    cleaned = np.asarray(cleaned, dtype=np.float32)
    if cleaned.shape != original.shape or not np.isfinite(cleaned).all():
        raise RuntimeError("Rauschminderung hat ungültiges Audio erzeugt.")
    active = np.repeat(power >= np.quantile(power, 0.6), frame)
    active = np.pad(active, (0, original.size - active.size))

    def ratio_db(before, after):
        return round(float(10 * np.log10(max(float(after), 1e-20) / max(float(before), 1e-20))), 2)

    info.update(
        {
            "applied": True,
            "noise_interval_seconds": [start / sample_rate, end / sample_rate],
            "quiet_level_before_dbfs": round(float(10 * np.log10(quiet_power)), 2),
            "quiet_level_after_dbfs": round(
                float(10 * np.log10(max(float(np.mean(cleaned[start:end] ** 2)), 1e-20))), 2
            ),
            "quiet_change_db": ratio_db(quiet_power, np.mean(cleaned[start:end] ** 2)),
            "active_speech_change_db": ratio_db(
                np.mean(original[active] ** 2), np.mean(cleaned[active] ** 2)
            ),
            "waveform_correlation": round(float(np.corrcoef(original, cleaned)[0, 1]), 6),
        }
    )
    return cleaned, info


class StreamingNoiseReducer:
    """Keep one noise profile per phrase instead of switching the filter every packet."""

    def __init__(self, sample_rate: int):
        import numpy as np

        if sample_rate <= 0:
            raise ValueError("Die Abtastrate muss positiv sein.")
        self.sample_rate = sample_rate
        self.context_size = round(sample_rate * 1.5)
        self.overlap = round(sample_rate * 0.04)
        self.context = np.empty(0, dtype=np.float32)
        self.pending = np.empty(0, dtype=np.float32)
        self.initial = np.empty(0, dtype=np.float32)
        self.noise = None
        self.started = False
        self.first_output = True
        self.edge_samples = max(1, round(sample_rate * 0.005))
        self.metrics = {
            "applied": False,
            "streaming": True,
            "chunks": 0,
            "stable_profile": True,
            "profile_locked": False,
            "edge_fade_ms": 5,
        }

    def feed(self, samples):
        import numpy as np

        samples = np.asarray(samples, dtype=np.float32)
        if samples.ndim != 1 or not np.isfinite(samples).all():
            raise ValueError("Rauschminderung erwartet endliches Mono-Audio.")
        if not samples.size:
            return samples
        if not self.started:
            self.initial = np.concatenate((self.initial, samples))
            interval = _noise_interval(self.initial, self.sample_rate)
            if interval is None and self.initial.size < self.sample_rate * 1.6:
                return np.empty(0, dtype=np.float32)
            if interval is not None:
                start, end = interval
                self.noise = self.initial[start:end].copy()
                self.metrics.update(
                    {
                        "profile_locked": True,
                        "noise_interval_seconds": [
                            start / self.sample_rate,
                            end / self.sample_rate,
                        ],
                    }
                )
            samples, self.initial = self.initial, np.empty(0, dtype=np.float32)
            self.started = True
            self.metrics["startup_buffer_seconds"] = samples.size / self.sample_rate
        return self._process(samples)

    def _process(self, samples):
        import numpy as np

        context_len = self.context.size
        combined = np.concatenate((self.context, samples))
        if self.noise is None:
            interval = _noise_interval(combined, self.sample_rate)
            if interval is not None:
                self.noise = combined[interval[0] : interval[1]].copy()
                self.metrics["profile_locked"] = True
        cleaned = (
            _filter_with_profile(combined, self.noise, self.sample_rate)
            if self.noise is not None
            else combined.copy()
        )
        self.metrics.update(
            {
                "applied": self.noise is not None,
                "chunks": self.metrics["chunks"] + 1,
            }
        )
        pieces = []
        if self.pending.size:
            replacement = cleaned[context_len - self.pending.size : context_len]
            fade = np.linspace(0, 1, self.pending.size, dtype=np.float32)
            pieces.append(self.pending * (1 - fade) + replacement * fade)
        current = cleaned[context_len:]
        keep = min(self.overlap, current.size)
        pieces.append(current[:-keep] if keep else current)
        self.pending = current[-keep:].copy() if keep else np.empty(0, dtype=np.float32)
        self.context = combined[-self.context_size :].copy()
        result = np.concatenate(pieces)
        if self.first_output and result.size:
            count = min(self.edge_samples, result.size)
            result[:count] *= np.linspace(0, 1, count, dtype=np.float32)
            self.first_output = False
        return result

    def flush(self):
        import numpy as np

        head = np.empty(0, dtype=np.float32)
        if self.initial.size:
            head = self._process(self.initial)
            self.initial = np.empty(0, dtype=np.float32)
        tail = self.pending
        self.pending = np.empty(0, dtype=np.float32)
        result = np.concatenate((head, tail))
        if result.size:
            count = min(self.edge_samples, result.size)
            if count == 1:
                result[-1] = 0
            else:
                result[-count:] *= np.linspace(1, 0, count, dtype=np.float32)
        return result
