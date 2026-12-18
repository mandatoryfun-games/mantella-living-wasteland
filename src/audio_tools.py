"""Sound files read, filtered and written without the ffmpeg program.

The pack builder ran ffmpeg for every conversion, and a player had to install it and put it on the PATH. The
same decoders and filters come with the server's own Python (PyAV, which the speech recogniser brings): this
does what those command lines did - any format in, the filter chain, one sample rate and channel count out.
"""
import wave
from pathlib import Path


class NotSound(ValueError):
    """The file could not be read as sound, or nothing came out of it."""


def convert(source, target, rate: int, channels: int = 1, filters: str = "", max_seconds: float | None = None) -> float:
    """Writes `source` (any sound or video file) to `target` as 16-bit sound at this rate and channel count,
    through an ffmpeg filter chain ("loudnorm=I=-18:TP=-2:LRA=11", "atrim=start=0.2,asetpts=PTS-STARTPTS", ...).
    target ending .flac is written as FLAC, anything else as WAV. Returns the seconds written."""
    import av
    source, target = Path(source), Path(target)
    layout = "mono" if channels == 1 else "stereo"
    chain = [f for f in ([f"atrim=end={max_seconds:.3f}"] if max_seconds else []) + ([filters] if filters else []) if f]
    try:
        with av.open(str(source)) as container:
            stream = next((s for s in container.streams if s.type == "audio"), None)
            if stream is None:
                raise NotSound(f"{source.name} has no sound in it")
            graph = av.filter.Graph()
            last = graph.add_abuffer(template=stream)
            for step in ",".join(chain).split(",") if chain else []:
                name, _, args = step.partition("=")
                node = graph.add(name.strip(), args.strip() or None)
                last.link_to(node)
                last = node
            # one sample format, rate and layout at the end, whatever the filters left (loudnorm leaves 192 kHz)
            shape = graph.add("aformat", f"sample_fmts=s16:sample_rates={int(rate)}:channel_layouts={layout}")
            last.link_to(shape)
            sink = graph.add("abuffersink")
            shape.link_to(sink)
            graph.configure()
            pieces: list[bytes] = []

            def drain():
                while True:
                    try:
                        frame = sink.pull()
                    except (av.error.BlockingIOError, av.error.EOFError):
                        return
                    pieces.append(frame.to_ndarray().tobytes())

            try:
                for frame in container.decode(stream):
                    graph.push(frame)
                    drain()
                graph.push(None)
            except av.error.EOFError:
                pass                    # a filter that cuts the end off (atrim) wants no more: what it gave is all
            drain()
    except NotSound:
        raise
    except Exception as e:
        raise NotSound(f"{source.name} could not be read as sound ({type(e).__name__})") from e
    data = b"".join(pieces)
    if not data:
        raise NotSound(f"nothing came out of {source.name}")
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix.lower() == ".flac":
        import numpy as np
        import soundfile
        samples = np.frombuffer(data, dtype=np.int16).reshape(-1, channels)
        soundfile.write(str(target), samples, int(rate), format="FLAC", subtype="PCM_16")
    else:
        with wave.open(str(target), "wb") as out:
            out.setnchannels(channels)
            out.setsampwidth(2)
            out.setframerate(int(rate))
            out.writeframes(data)
    return len(data) / (2 * channels * int(rate))
