#!/usr/bin/env python3
"""
Zero-dependency Standard MIDI File (SMF Type 0, 1, 2) parser.
Extracts:
- ticks_per_beat (PPQ)
- note events per track/channel: (start_tick, end_tick, pitch, velocity, track_idx, channel)
- tempo map: [(tick, tempo_us_per_beat)]
- time signature map: [(tick, numerator, denominator)]
- track names
- helper functions to convert ticks -> seconds and ticks -> bar numbers (1-indexed float)
"""

import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Tuple, Optional


@dataclass
class NoteEvent:
    start_tick: int
    end_tick: int
    pitch: int
    velocity: int
    track_idx: int
    channel: int

    @property
    def duration_ticks(self) -> int:
        return max(0, self.end_tick - self.start_tick)


@dataclass
class MidiSong:
    path: str
    smf_format: int
    ticks_per_beat: int
    notes: List[NoteEvent] = field(default_factory=list)
    tempos: List[Tuple[int, int]] = field(default_factory=list)  # (tick, us_per_beat)
    time_sigs: List[Tuple[int, int, int]] = field(default_factory=list)  # (tick, num, den)
    track_names: List[str] = field(default_factory=list)
    key_sigs: List[Tuple[int, int]] = field(default_factory=list)  # tick, signed fifths

    def _build_tempo_segments(self):
        tempos = sorted(self.tempos, key=lambda x: x[0])
        if not tempos or tempos[0][0] > 0:
            tempos.insert(0, (0, 500000))  # default 120 BPM
        # Deduplicate same-tick tempos (keep last)
        dedup = []
        for t, us in tempos:
            if dedup and dedup[-1][0] == t:
                dedup[-1] = (t, us)
            else:
                dedup.append((t, us))
        segments = []
        cum_sec = 0.0
        for i, (t, us) in enumerate(dedup):
            segments.append((t, cum_sec, us))
            if i + 1 < len(dedup):
                dt = dedup[i + 1][0] - t
                cum_sec += (dt / self.ticks_per_beat) * (us / 1_000_000.0)
        return segments

    def tick_to_seconds(self, tick: int, _cache=None) -> float:
        segs = _cache if _cache is not None else self._build_tempo_segments()
        # Find last segment with seg_tick <= tick
        lo, hi = 0, len(segs) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if segs[mid][0] <= tick:
                lo = mid
            else:
                hi = mid - 1
        t0, s0, us = segs[lo]
        return s0 + ((tick - t0) / self.ticks_per_beat) * (us / 1_000_000.0)

    def _build_bar_segments(self):
        ts = sorted(self.time_sigs, key=lambda x: x[0])
        if not ts or ts[0][0] > 0:
            ts.insert(0, (0, 4, 4))
        dedup = []
        for t, num, den in ts:
            if num <= 0 or den <= 0:
                continue
            if dedup and dedup[-1][0] == t:
                dedup[-1] = (t, num, den)
            else:
                dedup.append((t, num, den))
        if not dedup:
            dedup = [(0, 4, 4)]
        segments = []
        cum_bars = 0.0
        for i, (t, num, den) in enumerate(dedup):
            ticks_per_bar = self.ticks_per_beat * num * (4.0 / den)
            segments.append((t, cum_bars, ticks_per_bar))
            if i + 1 < len(dedup):
                dt = dedup[i + 1][0] - t
                cum_bars += dt / ticks_per_bar
        return segments

    def tick_to_bar(self, tick: int, _cache=None) -> float:
        """Returns 0-indexed continuous bar position (e.g. 0.0 = start of bar 1)."""
        segs = _cache if _cache is not None else self._build_bar_segments()
        lo, hi = 0, len(segs) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if segs[mid][0] <= tick:
                lo = mid
            else:
                hi = mid - 1
        t0, b0, tpb = segs[lo]
        return b0 + (tick - t0) / tpb


def _read_vlq(data: bytes, pos: int) -> Tuple[int, int]:
    val = 0
    for _ in range(4):
        if pos >= len(data):
            raise ValueError("Unexpected EOF in VLQ")
        b = data[pos]
        pos += 1
        val = (val << 7) | (b & 0x7F)
        if not (b & 0x80):
            return val, pos
    return val, pos


def parse_midi(path: str | Path) -> MidiSong:
    path = Path(path)
    data = path.read_bytes()
    if len(data) < 14 or data[:4] != b"MThd":
        raise ValueError(f"Not a valid MIDI file (missing MThd): {path}")

    header_len = struct.unpack(">I", data[4:8])[0]
    smf_format, num_tracks, division = struct.unpack(">HHH", data[8:14])
    if division & 0x8000:
        # SMPTE timecode fallback
        fps = -(struct.unpack(">b", bytes([division >> 8]))[0])
        ticks_per_frame = division & 0xFF
        ticks_per_beat = max(1, fps * ticks_per_frame)
    else:
        ticks_per_beat = max(1, division)

    pos = 8 + header_len
    song = MidiSong(
        path=str(path),
        smf_format=smf_format,
        ticks_per_beat=ticks_per_beat,
    )

    track_idx = 0
    while pos + 8 <= len(data):
        chunk_id = data[pos : pos + 4]
        chunk_len = struct.unpack(">I", data[pos + 4 : pos + 8])[0]
        pos += 8
        chunk_end = min(len(data), pos + chunk_len)

        if chunk_id != b"MTrk":
            pos = chunk_end
            continue

        tick = 0
        running_status = 0
        active_notes = {}  # (channel, pitch) -> list of (start_tick, velocity)
        track_name = ""

        p = pos
        while p < chunk_end:
            try:
                delta, p = _read_vlq(data, p)
            except ValueError:
                break
            tick += delta
            if p >= chunk_end:
                break

            status = data[p]
            if status & 0x80:
                p += 1
                if status < 0xF0:
                    running_status = status
            else:
                if running_status == 0:
                    break
                status = running_status

            if status == 0xFF:
                # Meta event
                if p >= chunk_end:
                    break
                meta_type = data[p]
                p += 1
                length, p = _read_vlq(data, p)
                meta_data = data[p : p + length]
                p += length
                if meta_type == 0x2F:
                    break  # End of track
                elif meta_type == 0x51 and len(meta_data) == 3:
                    tempo = (meta_data[0] << 16) | (meta_data[1] << 8) | meta_data[2]
                    if tempo > 0:
                        song.tempos.append((tick, tempo))
                elif meta_type == 0x58 and len(meta_data) >= 2:
                    num = meta_data[0]
                    den = 1 << meta_data[1]
                    if num > 0:
                        song.time_sigs.append((tick, num, den))
                elif meta_type == 0x59 and len(meta_data) == 2:
                    fifths = int.from_bytes(meta_data[:1], "big", signed=True)
                    if -7 <= fifths <= 7:
                        song.key_sigs.append((tick, fifths))
                elif meta_type == 0x03:
                    try:
                        track_name = meta_data.decode("latin-1", errors="ignore").strip()
                    except Exception:
                        pass
            elif status in (0xF0, 0xF7):
                # SysEx
                length, p = _read_vlq(data, p)
                p += length
            else:
                msg_type = status & 0xF0
                channel = status & 0x0F
                if msg_type in (0xC0, 0xD0):
                    p += 1  # 1 data byte
                elif msg_type in (0x80, 0x90, 0xA0, 0xB0, 0xE0):
                    if p + 2 > chunk_end:
                        break
                    d1 = data[p]
                    d2 = data[p + 1]
                    p += 2
                    if msg_type == 0x90 and d2 > 0:
                        # Note On
                        key = (channel, d1)
                        active_notes.setdefault(key, []).append((tick, d2))
                    elif msg_type == 0x80 or (msg_type == 0x90 and d2 == 0):
                        # Note Off
                        key = (channel, d1)
                        stack = active_notes.get(key)
                        if stack:
                            st, vel = stack.pop(0)
                            song.notes.append(
                                NoteEvent(
                                    start_tick=st,
                                    end_tick=max(st, tick),
                                    pitch=d1,
                                    velocity=vel,
                                    track_idx=track_idx,
                                    channel=channel,
                                )
                            )
                else:
                    # Unknown system common
                    break

        # Close any unclosed notes at track end
        for (channel, pitch), stack in active_notes.items():
            for st, vel in stack:
                song.notes.append(
                    NoteEvent(
                        start_tick=st,
                        end_tick=max(st, tick),
                        pitch=pitch,
                        velocity=vel,
                        track_idx=track_idx,
                        channel=channel,
                    )
                )

        song.track_names.append(track_name)
        track_idx += 1
        pos = chunk_end

    return song


if __name__ == "__main__":
    import sys
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/midi")
    files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in (".mid", ".midi"))
    ok = 0
    errs = []
    total_notes = 0
    for f in files:
        try:
            s = parse_midi(f)
            ok += 1
            total_notes += len(s.notes)
        except Exception as e:
            errs.append((str(f), str(e)))
    print(f"Parsed {ok}/{len(files)} MIDI files successfully ({total_notes:,} total notes).")
    if errs:
        print(f"Errors ({len(errs)}):")
        for f, e in errs[:10]:
            print(f"  {f}: {e}")
