"""Gộp project + thông tin media thành timeline hoàn chỉnh (dùng cho cả xem trước và render)."""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from fractions import Fraction

from . import planner
from . import speed as speed_mod
from .encoders import resolution_size
from .probe import MediaInfo, frames_at, probe, probe_many
from .project import MAX_DURATION, Project

COMMON_FPS = [Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001),
              Fraction(30), Fraction(50), Fraction(60000, 1001), Fraction(60)]


@dataclass
class Timeline:
    fps: Fraction = Fraction(30)
    width: int = 1920
    height: int = 1080
    clip_infos: dict[int, MediaInfo] = field(default_factory=dict)
    main_info: MediaInfo | None = None  # clip chiếm nhiều thời lượng nhất (gợi ý độ phân giải / fps theo clip gốc)
    frames: dict[int, int] = field(default_factory=dict)
    video: planner.VideoPlan | None = None
    track_infos: dict[int, MediaInfo] = field(default_factory=dict)
    track_durations: dict[int, float] = field(default_factory=dict)
    ambient_infos: dict[int, MediaInfo] = field(default_factory=dict)
    audible: dict[int, bool] = field(default_factory=dict)  # clip nào được giữ tiếng gốc
    offsets: dict[int, int] = field(default_factory=dict)  # số frame bỏ ở đầu mỗi clip (cắt đoạn lấy)
    speeds: dict[int, float] = field(default_factory=dict)  # clip nào phát nhanh / chậm (không có = tốc độ gốc)
    music_items: list[planner.MusicItem] = field(default_factory=list)
    use_music: bool = False
    use_source: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # thông tin (không phải cảnh báo): vd loop 24 fps được lặp khung lên 30
    audio_total: float | None = None  # chế độ xuất riêng nhạc
    version_seeds: list[int] = field(default_factory=list)  # xuất nhiều bản: hạt giống thứ tự của từng bản

    @property
    def total(self) -> float:
        if self.audio_total is not None:
            return self.audio_total
        return self.video.total_seconds if self.video and not self.video.error else 0.0

    @property
    def has_audio(self) -> bool:
        return self.use_music or self.use_source or bool(self.ambient_infos)

    @property
    def ok(self) -> bool:
        return not self.errors

    def estimate_bytes(self) -> float:
        """Ước tính dung lượng file xuất theo bitrate của clip nguồn (khối được lặp lại nên
        dung lượng tỉ lệ thuận với số lần phát)."""
        if not self.video or self.video.error:
            return 0.0
        total = 0.0
        rates: dict[int, float] = {}
        for clip, n, _ in self.video.all_plays():  # bỏ qua phần chồng crossfade (ước tính)
            if clip not in rates:
                info = self.clip_infos[clip]
                try:
                    rates[clip] = 1.0e6 if info.is_image else os.path.getsize(info.path) / max(info.duration, 0.1)
                except OSError:
                    rates[clip] = 1.0e6
            total += n * self.frames[clip] / float(self.fps) * rates[clip] * 1.3
        return total + 192_000 / 8 * self.total


def snap_fps(fps: Fraction) -> Fraction:
    if fps <= 0:
        return Fraction(30)
    best = min(COMMON_FPS, key=lambda c: abs(float(fps) / float(c) - 1))
    if abs(float(fps) / float(best) - 1) < 0.002:
        return best
    return Fraction(min(60, max(1, round(float(fps)))))


def build(project: Project) -> Timeline:
    tl = Timeline()
    vs, ms, ex = project.video, project.music, project.export

    # ----- clip -----
    # chỉ các clip thực sự được phát (bật và số lần phát > 0)
    used = [i for i, c in enumerate(vs.clips)
            if c.enabled and (c.count > 0 if c.plays_mode == "fixed" else max(c.min, c.max) > 0)]
    infos = probe_many([vs.clips[i].path for i in used])
    for i, info in zip(used, infos):
        if info.ok and info.has_video:
            tl.clip_infos[i] = info
        else:
            name = vs.clips[i].path
            tl.warnings.append(f"Bỏ qua clip lỗi: {name} ({info.error or 'không có hình'})")
    if not tl.clip_infos:
        if vs.clips and not any(c.enabled for c in vs.clips):  # file mới thêm vào chưa tick: người dùng tự chọn
            tl.errors.append("Chưa chọn clip nào — tick ô đầu dòng trong bảng clip hoặc bấm “Chọn tất cả”.")
        else:
            tl.errors.append("Chưa có clip video hợp lệ nào được bật.")
        return tl
    tl.speeds = {i: speed_mod.clamp(vs.clips[i].speed) for i, inf in tl.clip_infos.items()
                 if not inf.is_image and speed_mod.changed(speed_mod.clamp(vs.clips[i].speed))}
    videos = [tl.clip_infos[k] for k in sorted(tl.clip_infos) if not tl.clip_infos[k].is_image]
    first = videos[0] if videos else None
    main = _main_clip(vs, tl.clip_infos)
    tl.main_info = main
    if ex.fps == "main":
        tl.fps = snap_fps(main.fps) if main else Fraction(30)
    elif ex.fps == "source":
        # fps cao nhất trong các clip (không tính intro / outro): không clip nào bị bỏ khung — Content 30 fps xen loop
        # 24 fps → xuất 30 fps, content giữ nguyên, loop chỉ lặp khung (trước đây theo loop → content mất 1/5 số khung)
        tl.fps = max((snap_fps(v.fps) for v in videos), default=Fraction(30))
    else:
        tl.fps = Fraction(int(ex.fps))
    w, h = resolution_size(ex.resolution)
    if not w:  # theo clip đầu tiên (ảnh nếu không có video)
        ref = first or tl.clip_infos[min(tl.clip_infos)]
        w, h = ref.width // 2 * 2, ref.height // 2 * 2
    tl.width, tl.height = max(2, w), max(2, h)
    for key, path, label in ((planner.INTRO, vs.intro, "intro"), (planner.OUTRO, vs.outro, "outro")):
        if not path:
            continue
        info = probe(path)
        if info.ok and info.has_video:
            tl.clip_infos[key] = info
        else:
            tl.warnings.append(f"Bỏ qua {label} lỗi: {path} ({info.error or 'không có hình'})")
    # clip làm chậm: mỗi giây chỉ còn fps × tốc độ khung thật (60 fps phát 0.5x còn 30, xuất 30 fps là vừa đủ)
    slow = {i: float(tl.clip_infos[i].fps) * s for i, s in tl.speeds.items() if s < 1}
    vid_fps = [snap_fps(inf.fps) for i, inf in tl.clip_infos.items()
               if not inf.is_image and not (i in slow and slow[i] <= float(tl.fps) * 1.002)]
    out = f"{float(tl.fps):g}"
    lower = sorted({f"{float(f):g}" for f in vid_fps if f < tl.fps}, key=float)
    higher = sorted({f"{float(f):g}" for f in vid_fps if f > tl.fps}, key=float)
    if higher:
        tl.warnings.append(f"Clip {' / '.join(higher)} fps sẽ bị bỏ bớt khung để về {out} fps (chuyển động kém mượt hơn) "
                           f"— muốn giữ đủ khung: trang Xuất → Khung hình/giây → Giữ đủ khung.")
    elif lower:
        tl.notes.append(f"Clip {' / '.join(lower)} fps được lặp khung lên {out} fps — không mất khung nào, "
                       f"clip {out} fps giữ nguyên.")
    stutter = sorted({s for i, s in tl.speeds.items() if s < 1 and slow[i] < float(tl.fps) * 0.998})
    if stutter:
        tl.notes.append(f"Clip làm chậm {' / '.join(speed_mod.label(s) for s in stutter)} không đủ khung hình thật cho "
                       f"{out} fps nên được lặp khung — chuyển động có thể hơi giật.")
    out_r = tl.width / tl.height if tl.height else 1.0
    if vs.fit == "letterbox" and any(inf.width and inf.height and abs(math.log(inf.width / inf.height / out_r)) > 0.08
                                     for inf in tl.clip_infos.values()):
        tl.warnings.append("Có clip khác tỉ lệ khung xuất (vd clip ngang trong khung vuông / dọc) — sẽ có viền đen; nên "
                           "chọn 'Nền mờ' hoặc 'Cắt' ở trang Video › Khung hình (có ảnh xem trước từng cách).")
    if videos and min(tl.width, tl.height) > 1.5 * max(min(i.width, i.height) for i in videos):
        tl.warnings.append(f"Đang phóng to clip lên {tl.width}×{tl.height} — hình không nét hơn, nhưng "
                           "YouTube cấp chất lượng nén tốt hơn cho video 2K/4K.")
    tl.frames = {i: frames_at(inf, tl.fps, vs.image_duration, tl.speeds.get(i, 1.0)) for i, inf in tl.clip_infos.items()}
    _apply_trims(tl, vs)

    if vs.logo and not os.path.isfile(vs.logo):
        tl.warnings.append(f"Không tìm thấy file logo “{Path(vs.logo).name}” — video sẽ xuất KHÔNG có logo. "
                           "Chọn lại logo ở thẻ Màu & Logo.")

    # ----- tiếng gốc -----
    clips_audible = vs.source_audio in ("only", "mix")
    tl.audible = {k: inf.has_audio and (clips_audible if k >= 0 else vs.bookend_audio)
                  for k, inf in tl.clip_infos.items()}
    for i in tl.speeds:  # người dùng chọn tắt tiếng clip đã đổi tốc độ
        if vs.clips[i].speed_mute:
            tl.audible[i] = False
    tl.use_source = any(tl.audible.values())

    # kiểu "Chỉ video": bỏ playlist nhạc (tiếng nền, tiếng gốc vẫn dùng được)
    _probe_audio(tl, ms, want_music=vs.source_audio != "only" and project.output_kind != "video_only")

    # ----- độ dài -----
    target = None
    if vs.length_mode == "target":
        target = vs.target_duration
        if target <= 0:
            tl.errors.append("Thời lượng mục tiêu phải lớn hơn 0.")
            return tl
    elif vs.length_mode == "music" and project.output_kind != "video_only":
        # (kiểu Chỉ video không có nhạc: độ dài theo số lần phát của clip, như "Thủ công")
        if not tl.use_music:
            # tắt hết bài (dễ gặp khi bấm "Chọn tất cả" ở playlist): không báo lỗi làm mất cả dòng thời gian — tạm tính
            # độ dài theo số lần phát của clip như "Thủ công", và nói rõ cách sửa
            tl.warnings.append("Độ dài “Theo độ dài nhạc” nhưng chưa bật bài nhạc nào — video tạm dài theo số lần phát "
                               "của clip. Bật lại bài ở trang Nhạc, hoặc đổi Độ dài ở thẻ Độ dài.")
        else:
            target = planner.first_round_seconds(ms, tl.track_durations)

    if target is not None and target > MAX_DURATION:
        tl.errors.append(f"Thời lượng {_hours(target)} quá dài — tối đa {MAX_DURATION // 3600} giờ.")
        return tl
    vs_plan = _resolve_durations(tl, vs)
    if target is None:  # thủ công: ước độ dài trước khi tính (số lần phát quá lớn làm app treo)
        est = 0
        for i, c in enumerate(vs_plan.clips):
            if c.enabled and i in tl.frames:
                est += (c.max if c.plays_mode == "random" else c.count) * tl.frames[i]
        est_s = est / float(tl.fps) if tl.fps else 0
        if est_s > MAX_DURATION:
            tl.errors.append(f"Video sẽ dài khoảng {_hours(est_s)} — quá dài (tối đa {MAX_DURATION // 3600} giờ). "
                             "Giảm số lần phát của clip.")
            return tl
    tl.video = planner.plan_video(vs_plan, tl.frames, tl.fps, target)
    if tl.video.error:
        tl.errors.append(tl.video.error)
        return tl
    tl.warnings += tl.video.warnings
    if tl.use_music and not tl.errors:
        if ms.start_clip or ms.end_clip or ms.first_track:  # "♪ Nhạc chạy từ clip … tới … · bài đầu …"
            wins = range_windows(tl, ms)
        else:  # dự án cũ chưa quy đổi (hàng đợi, xuất hàng loạt): nhạc theo từng clip / Nhạc vào lúc như trước
            wins = legacy_windows(tl, vs, ms)
        tl.music_items = planner.plan_music_windows(ms, tl.track_durations, wins, tl.total)
    return tl


def clip_blocks(tl: "Timeline") -> list[tuple[int, float, float]]:
    """Khối trên làn CLIP [(dòng, bắt đầu, kết thúc)]: các lần phát liền nhau của cùng một dòng gộp một khối — đúng
    như dòng thời gian vẽ (Intro / Outro có dòng < 0)."""
    if tl.video is None or tl.video.error:
        return []
    plan, out, pos = tl.video, [], 0
    for j, (clip, _r) in enumerate(plan.plays):
        f = plan.ends.get(j, tl.frames.get(clip, 0))
        a, b = float(Fraction(pos) / tl.fps), float(Fraction(pos + f) / tl.fps)
        if out and out[-1][0] == clip:
            out[-1] = (clip, out[-1][1], b)
        else:
            out.append((clip, a, b))
        if j < len(plan.overlaps):
            pos += f - plan.overlaps[j]
    return out


def numbered_blocks(tl: "Timeline") -> list[tuple[int, float, float]]:
    """Các khối được đánh số "clip 1, 2, 3…" trong dòng chọn nhạc (bỏ Intro / Outro)."""
    return [b for b in clip_blocks(tl) if b[0] >= 0]


def _track_index(tracks: list, path: str, durations: dict) -> int | None:
    if not path:
        return None
    key = os.path.normcase(os.path.abspath(path))
    i = next((k for k, t in enumerate(tracks) if os.path.normcase(os.path.abspath(t.path)) == key), None)
    return i if i is not None and i in durations else None


def range_windows(tl: "Timeline", ms) -> list[tuple]:
    """Đoạn có nhạc theo dòng "♪ Nhạc chạy từ clip N tới M · bài đầu": từ đầu khối N (0 = đầu video) tới cuối khối M
    (0 = hết video), mở đầu bằng bài đã chọn (rồi tiếp playlist)."""
    total = tl.total
    blocks = numbered_blocks(tl)
    a = blocks[min(ms.start_clip, len(blocks)) - 1][1] if ms.start_clip >= 1 and blocks else 0.0
    b = blocks[min(ms.end_clip, len(blocks)) - 1][2] if ms.end_clip >= 1 and blocks else total
    if b - a <= 0.05:
        return []
    return [(a, b, _track_index(ms.tracks, ms.first_track, tl.track_durations))]


def legacy_windows(tl: "Timeline", vs, ms) -> list[tuple]:
    """Cách cũ (1.9.6–2.0.1): nhạc theo từng clip + "Nhạc vào lúc"."""
    wins = music_windows(tl, vs, ms.tracks)
    if ms.start_at > 0:  # trước mốc này không có nhạc
        wins = [(max(w[0], ms.start_at), w[1], w[2] if w[0] >= ms.start_at - 1e-6 else None)
                for w in wins if w[1] > ms.start_at + 0.05]
    return wins


def legacy_music_range(proj, tl: "Timeline") -> tuple[int, int, str, str] | None:
    """Dự án cũ chỉnh nhạc theo từng clip / Nhạc vào lúc → (start_clip, end_clip, first_track, lời báo). None khi dự
    án không dùng cách cũ. Nhạc ngắt quãng được gộp thành một đoạn (từ đoạn đầu tới hết đoạn cuối) và báo cho biết."""
    vs, ms = proj.video, proj.music
    if not (any(not c.music or c.music_start for c in vs.clips) or ms.start_at > 0):
        return None
    total = tl.total
    wins = legacy_windows(tl, vs, ms)
    blocks = numbered_blocks(tl)
    if not wins or not blocks:
        return 0, 0, "", "Dự án này tắt nhạc ở mọi clip — giờ nhạc chạy cả video (bỏ tick bài ở trang Nhạc nếu không muốn nhạc)."
    a, b, first = wins[0][0], wins[-1][1], wins[0][2]

    def block_at(t: float, end: bool) -> int:
        for k, (_c, s, e) in enumerate(blocks):
            if (s - 0.05 <= t < e - 0.05) if not end else (s + 0.05 < t <= e + 0.05):
                return k + 1
        return len(blocks)
    start = 0 if a <= 0.05 else block_at(a, False)
    end = 0 if b >= total - 0.05 else block_at(b, True)
    first_path = ms.tracks[first].path if first is not None and 0 <= first < len(ms.tracks) else ""
    note = ""
    if len(wins) > 1:
        note = ("Nhạc ngắt quãng của dự án cũ đã được gộp thành một đoạn: "
                f"nhạc chạy từ {'đầu video' if not start else f'clip {start}'} tới {'hết video' if not end else f'clip {end}'}.")
    elif start and abs(blocks[start - 1][1] - a) > 0.05:
        note = f"“Nhạc vào lúc” của dự án cũ đã đổi thành: nhạc chạy từ clip {start}."
    return start, end, first_path, note


def music_windows(tl: "Timeline", vs, tracks: list | None = None) -> list[tuple]:
    """Các đoạn có nhạc [(bắt đầu, kết thúc, bài mở đầu hoặc None)]: thời gian của các clip có nhạc (Intro / Outro
    giữ như cũ), gộp đoạn liền nhau; clip chọn "bắt đầu bằng bài X" mở một đoạn mới bằng đúng bài đó.
    Mọi clip để mặc định → một đoạn phủ cả video."""
    total = tl.total
    starts: dict[int, int] = {}
    if tracks:
        key = {os.path.normcase(os.path.abspath(t.path)): i for i, t in enumerate(tracks)}
        for r, c in enumerate(vs.clips):
            if c.music and c.music_start:
                i = key.get(os.path.normcase(os.path.abspath(c.music_start)))
                if i is not None and i in tl.track_durations:
                    starts[r] = i
    if tl.video is None or (all(c.music for c in vs.clips) and not starts):
        return [(0.0, total, None)]
    plan, out, pos, prev = tl.video, [], 0, None
    for j, (clip, _r) in enumerate(plan.plays):
        f = plan.ends.get(j, tl.frames.get(clip, 0))
        a, b = float(Fraction(pos) / tl.fps), float(Fraction(pos + f) / tl.fps)
        on = clip < 0 or not (0 <= clip < len(vs.clips)) or vs.clips[clip].music
        first = starts.get(clip) if clip != prev else None  # lần lặp kế tiếp của cùng dòng: không mở lại bài
        if on:
            if out and a - out[-1][1] < 0.05 and first is None:  # liền (hoặc chồng crossfade) đoạn trước: gộp
                out[-1] = (out[-1][0], max(out[-1][1], b), out[-1][2])
            else:
                if out and out[-1][1] > a:
                    out[-1] = (out[-1][0], a, out[-1][2])
                out.append((a, b, first))
        prev = clip
        if j < len(plan.overlaps):
            pos += f - plan.overlaps[j]
    if out:
        out[-1] = (out[-1][0], min(total, out[-1][1]), out[-1][2])
    return out


def _main_clip(vs, infos: dict[int, MediaInfo]) -> MediaInfo | None:
    """Clip video chiếm nhiều thời lượng nhất (số lần phát × độ dài) — fps xuất theo clip này, để phần lớn video
    không bị đổi fps (ví dụ Content 30 fps phát 1 lần + 6 loop 24 fps phát 60 lần → xuất 24 fps, loop không giật)."""
    best, best_w = None, -1.0
    for k in sorted(infos):
        inf = infos[k]
        if inf.is_image or k < 0:
            continue
        c = vs.clips[k]
        if c.plays_mode == "duration":
            weight = c.play_seconds
        else:
            weight = inf.duration / speed_mod.clamp(c.speed) * max(1, c.max if c.plays_mode == "random" else c.count)
        if weight > best_w:
            best, best_w = inf, weight
    return best


def _hours(sec: float) -> str:
    return f"{sec / 3600:,.0f} giờ".replace(",", ".") if sec >= 3600 else f"{sec / 60:.0f} phút"


def _probe_audio(tl: Timeline, ms, want_music: bool) -> None:
    """Đọc lớp tiếng nền và các bài nhạc được bật."""
    import threading
    from . import ambient_lib
    on_ui = threading.current_thread() is threading.main_thread()
    a_used, real = [], []
    for i, a in enumerate(ms.ambient):  # tiếng nền dựng sẵn (builtin:…) → file app tự tạo (tạo nếu chưa có)
        if not (a.enabled and a.volume > 0):
            continue
        key = ambient_lib.key_of(a.path)
        if on_ui and key in ambient_lib.SOUNDS and not ambient_lib.ensure_async(key):
            # luồng giao diện: tạo ở nền vài giây, xong tự tính lại (lúc xuất thật thì tạo trực tiếp)
            tl.warnings.append(f"Đang tạo tiếng nền “{ambient_lib.display_name(a.path)}” (vài giây)…")
            continue
        try:
            real.append(ambient_lib.resolve(a.path))
        except Exception as e:  # noqa: BLE001
            real.append(a.path)
            tl.warnings.append(f"Không tạo được tiếng nền dựng sẵn {a.path}: {e}")
        a_used.append(i)
    for i, info in zip(a_used, probe_many(real)):
        if info.ok and info.has_audio:
            tl.ambient_infos[i] = info
        else:
            tl.warnings.append(f"Bỏ qua lớp tiếng nền lỗi: {ms.ambient[i].path} ({info.error or 'không có tiếng'})")
    t_used = [i for i, t in enumerate(ms.tracks) if t.enabled and t.plays > 0]
    if want_music and t_used:
        for i, info in zip(t_used, probe_many([ms.tracks[i].path for i in t_used])):
            if info.ok and info.has_audio:
                tl.track_infos[i] = info
                t = ms.tracks[i]  # "Đoạn nghe": bỏ đầu / bỏ cuối bài (giữ tối thiểu 1 giây)
                tl.track_durations[i] = max(1.0, info.duration - t.trim_start - t.trim_end)
            else:
                tl.warnings.append(f"Bỏ qua bài lỗi: {ms.tracks[i].path} ({info.error or 'không có tiếng'})")
        tl.use_music = bool(tl.track_durations)
        err = planner.validate_music(ms, tl.track_durations)
        if err:
            tl.errors.append(err)


def build_audio(project: Project, version: int = 0) -> Timeline:
    """Timeline cho chế độ xuất riêng nhạc: playlist lặp tới đủ thời lượng (hoặc số lượt).
    `version`: xem bản thứ mấy khi xuất nhiều bản (mỗi bản một thứ tự)."""
    tl = Timeline()
    ms = project.music
    _probe_audio(tl, ms, want_music=True)
    if not tl.use_music and not tl.ambient_infos:
        tl.errors.append("Chưa có bài nhạc hoặc lớp tiếng nền nào được bật.")
        return tl
    if not tl.use_music:  # chỉ tiếng nền (âm thanh môi trường / ASMR): độ dài luôn theo thời lượng
        tl.audio_total = ms.export_target
        if tl.audio_total <= 0:
            tl.errors.append("Thời lượng phải lớn hơn 0.")
        elif tl.audio_total > MAX_DURATION:
            tl.errors.append(f"File sẽ dài {_hours(tl.audio_total)} — quá dài (tối đa {MAX_DURATION // 3600} giờ).")
        return tl
    if ms.export_mode == "rounds":
        tl.audio_total = planner.rounds_seconds(ms, tl.track_durations, max(1, ms.export_rounds))
    else:
        tl.audio_total = ms.export_target
    if tl.audio_total <= 0:
        tl.errors.append("Thời lượng nhạc phải lớn hơn 0.")
        return tl
    if tl.audio_total > MAX_DURATION:
        tl.errors.append(f"File nhạc sẽ dài {_hours(tl.audio_total)} — quá dài (tối đa {MAX_DURATION // 3600} giờ).")
        return tl
    if not tl.errors:
        if ms.versions > 1:
            tl.version_seeds, dup = planner.version_seeds(ms, tl.track_durations, tl.audio_total, ms.versions)
            if dup:
                tl.warnings.append(f"Playlist quá ít bài để {ms.versions} bản có thứ tự khác hẳn nhau — "
                                   "một số bản sẽ giống nhau.")
            ms = planner.music_variant(ms, tl.version_seeds[min(version, ms.versions - 1)])
        tl.music_items = planner.plan_music(ms, tl.track_durations, tl.audio_total)
    return tl


MIN_KEEP = 0.5  # giây tối thiểu còn lại sau khi cắt


def _apply_trims(tl: Timeline, vs) -> None:
    """Chỉ lấy đoạn giữa của clip: bỏ `trim_start` giây đầu và `trim_end` giây cuối."""
    for i, inf in tl.clip_infos.items():
        if i < 0 or inf.is_image:
            continue
        c = vs.clips[i]
        if c.trim_start <= 0 and c.trim_end <= 0:
            continue
        n, sp = tl.frames[i], tl.speeds.get(i, 1.0)  # giây của clip gốc → frame trong video xuất
        keep_min = max(2, round(MIN_KEEP / sp * tl.fps))
        start = max(0, round(c.trim_start / sp * tl.fps))
        end_cut = max(0, round(c.trim_end / sp * tl.fps))
        if n - start - end_cut < keep_min:
            # cắt quá tay: giữ lại ít nhất MIN_KEEP giây, ưu tiên giữ điểm bắt đầu đã chọn
            start = min(start, max(0, n - keep_min))
            end_cut = max(0, n - start - keep_min)
            tl.warnings.append(f"Cắt đoạn clip {Path(c.path).stem} dài hơn clip — đã tự giữ lại "
                               f"{float(Fraction(n - start - end_cut) / tl.fps):.1f}s.")
        tl.offsets[i] = start
        tl.frames[i] = n - start - end_cut


def loops_for(seconds: float, clip_frames: int, loop_xfade: float, fps: Fraction) -> int:
    """Số lần phát tối thiểu để clip (đã cắt) loop đủ `seconds` giây, có trừ phần chồng crossfade."""
    target = round(seconds * fps)
    if target <= 0:
        return 0
    if target <= clip_frames:
        return 1
    x = min(max(0, round(loop_xfade * fps)), int(planner.MAX_XF_RATIO * clip_frames))
    step = max(1, clip_frames - x)
    return 1 + math.ceil((target - clip_frames) / step)


def _resolve_durations(tl: Timeline, vs):
    """Clip đặt số lần phát theo thời lượng (ví dụ "10p") → đổi thành số lần cố định cho planner."""
    if not any(c.plays_mode == "duration" for c in vs.clips):
        return vs
    clips = list(vs.clips)
    for i, c in enumerate(clips):
        if c.plays_mode == "duration" and i in tl.frames:
            clips[i] = replace(c, plays_mode="fixed", count=loops_for(c.play_seconds, tl.frames[i], c.loop_xfade,
                                                                       tl.fps))
    return replace(vs, clips=clips)
