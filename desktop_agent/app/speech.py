"""Play streamed 16-bit PCM on the desktop while the server is still generating."""

from __future__ import annotations

from PySide6.QtCore import QIODevice, QObject


class AudioBuffer(QIODevice):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = bytearray()
        self.finished = False
        self.open(QIODevice.OpenModeFlag.ReadOnly)

    def isSequential(self):
        return True

    def bytesAvailable(self):
        return len(self.data) + super().bytesAvailable()

    def atEnd(self):
        return self.finished and not self.data

    def readData(self, maximum):
        result = bytes(self.data[:maximum])
        del self.data[:maximum]
        return result

    def append(self, pcm):
        if len(self.data) + len(pcm) > 6_000_000:
            raise RuntimeError("Audiopuffer ist voll.")
        self.data.extend(pcm)
        self.readyRead.emit()


class PcmPlayback(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.sink = self.source = None
        self.sample_rate = None

    def push(self, pcm, sample_rate, volume=1.0):
        from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices

        if self.sink is None or self.sample_rate != sample_rate:
            self.stop()
            device = QMediaDevices.defaultAudioOutput()
            format = QAudioFormat()
            format.setSampleRate(sample_rate)
            format.setChannelCount(1)
            format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            if device.isNull() or not device.isFormatSupported(format):
                raise RuntimeError("Der Audioausgang unterstützt die Sprachausgabe nicht.")
            self.source = AudioBuffer(self)
            self.source.append(pcm)
            self.sink = QAudioSink(device, format, self)
            self.sink.setVolume(max(0, min(1, volume)))
            self.sink.setBufferSize(sample_rate)  # Half a second of mono PCM16.
            self.sample_rate = sample_rate
            self.sink.start(self.source)
        else:
            self.source.append(pcm)

    def finish(self):
        if self.source is not None:
            self.source.finished = True

    def stop(self):
        if self.sink is not None:
            self.sink.stop()
            self.sink.deleteLater()
            self.sink = None
        if self.source is not None:
            self.source.close()
            self.source.deleteLater()
            self.source = None
        self.sample_rate = None
