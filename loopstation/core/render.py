"""Điều phối một lần render: khối video → âm thanh → ghép → tracklist."""
from __future__ import annotations

import os
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import audio_build, cloud, denoise, encoders, look as look_mod, markers, planner, timeline, tracklist, video_build
from . import ffmpeg_tools as ft
from . import hwdec
from .project import Project

# tỉ trọng tiến trình của từng bước
W_VIDEO, W_SRC, W_LOUD, W_MUX = 0.30, 0.05, 0.10, 0.55
FASTSTART_MAX = 3 * 3600


class RenderError(RuntimeError):
    pass


# dấu hiệu lỗi do card đồ hoạ / driver (đáng thử lại bằng CPU); lỗi khác (clip hỏng, ổ đầy…) thì báo luôn
_HW_ERRORS = ("nvenc", "_qsv", "qsv", "_amf", "amf ", "amf:", "mfx", "cuda", "openencodesession", "could not open encoder",
              "error while opening encoder", "no capable devices", "capable device", "hwaccel", "hw_frames",
              "generic error in an external library", "error initializing output stream", "incorrect parameters",
              "d3d11", "dxva", "driver", "device creation", "unsupported device", "invalid argument")


# card từ chối mở THÊM phiên mã hoá (card phổ thông giới hạn số phiên NVENC cùng lúc): bớt khối song song là chạy.
# Không gồm "No capable devices found" đứng riêng: NVENC báo câu đó cả khi khung hình vượt mức card làm được (vd 8K
# với h264) — lỗi đó bớt phiên cũng không hết, chỉ cần chuyển lượt này sang CPU.
_SESSION_LIMIT = ("openencodesession", "incompatible client key", "out of memory", "too many sessions",
                  "too many concurrent")


def _is_session_limit(e: ft.FFmpegError) -> bool:
    text = (e.stderr or str(e)).lower()
    return any(k in text for k in _SESSION_LIMIT)


def _is_encoder_failure(e: ft.FFmpegError) -> bool:
    text = (e.stderr or str(e)).lower()
    if "no space left" in text or "disk full" in text:
        return False
    return any(k in text for k in _HW_ERRORS)


LOG_KEEP = 200  # giữ log của 200 lượt xuất gần nhất, cũ hơn thì xoá (xuất hàng loạt không làm đầy thư mục)


def _prune_logs(d: Path, keep: int = LOG_KEEP) -> None:
    try:
        logs = sorted(d.glob("render_*.log"), key=lambda f: f.name, reverse=True)  # tên theo giờ → mới nhất trước
    except OSError:
        return
    for f in logs[keep:]:
        try:
            f.unlink()
        except OSError:
            pass


def _disk_full(e: BaseException) -> bool:
    text = (getattr(e, "stderr", "") or str(e)).lower()
    return "no space left" in text or "disk full" in text or "errno 28" in text or "winerror 112" in text


def _finalize(partial: Path, output: Path, log) -> Path:
    """Đổi tên file đang xuất thành file chính. File đích đang mở (VLC, Films & TV) hoặc bị phần mềm diệt virus /
    đồng bộ giữ: thử lại vài lần, vẫn không được thì lưu sang tên khác — KHÔNG bao giờ xoá file đã xuất xong."""
    for k in range(5):  # ~5 giây
        try:
            os.replace(partial, output)
            return output
        except OSError:
            time.sleep(0.5 + k * 0.25)
    for n in range(1, 100):
        alt = output.with_name(f"{output.stem}_moi{'' if n == 1 else n}{output.suffix}")
        if name_used(alt):
            continue
        try:
            os.replace(partial, alt)
            log(f"Cảnh báo: không ghi đè được {output.name} (file đang mở ở chương trình khác?) — "
                f"đã lưu thành {alt.name}.")
            return alt
        except OSError:
            break
    log(f"Cảnh báo: không đổi tên được file — video đầy đủ đang nằm ở {partial}")
    return partial


# ---------- file sẽ ghi, file nguồn ----------
def _tracklist_file(output: Path) -> Path:
    return output.with_name(output.stem + "_tracklist.txt")


def _project_copy(output: Path) -> Path:
    return output.with_name(output.stem + "_project.lsproj")


def side_files(project: Project, output: str | Path, audio_only: bool = False) -> list[Path]:
    """Các file kèm mà lượt xuất này sẽ ghi cạnh `output` (bản sao dự án, mốc thời gian, tracklist)."""
    out, ex = Path(output), project.export
    music = audio_only or (project.output_kind != "video_only" and project.video.source_audio != "only")
    files = [_project_copy(out)] if ex.save_project_copy and not audio_only else []
    files += markers.paths(out) if ex.markers and not audio_only else []
    if ex.tracklist and music and any(t.enabled for t in project.music.tracks):
        files.append(_tracklist_file(out))
    return files


def existing_files(project: Project, output: str | Path, audio_only: bool = False) -> list[Path]:
    """File đã có trên đĩa mà lượt xuất ra `output` sẽ ghi đè: video / nhạc và cả file kèm."""
    return [p for p in (Path(output), *side_files(project, output, audio_only)) if p.exists()]


def name_used(output: Path) -> bool:
    """Tên này đã có video hoặc bất kỳ file kèm nào (tìm tên thay thế thì tránh hết)."""
    return output.exists() or side_mark(output)


def side_mark(output: Path) -> bool:
    """Cạnh file này có file kèm do app ghi (bản sao dự án, mốc thời gian, tracklist)."""
    return any(p.exists() for p in (_project_copy(output), *markers.paths(output), _tracklist_file(output)))


def source_clash(project: Project, output: str | Path) -> str:
    """File nguồn của dự án trùng với file đích ("" = không trùng) — xuất đè lên là mất clip / nhạc gốc. Tính cả dòng
    đang bỏ tick; so theo đường dẫn thật, không phân biệt chữ hoa / thường."""
    v, m = project.video, project.music
    out = os.path.normcase(os.path.realpath(output))
    for p in (*(c.path for c in v.clips), v.intro, v.outro, v.logo, *(t.path for t in m.tracks),
              *(a.path for a in m.ambient)):
        if not p or p.startswith("builtin:"):
            continue
        if os.path.normcase(os.path.realpath(p)) == out:
            return p
    return ""


class RenderJob:
    def __init__(
        self,
        project: Project,
        available: dict[str, list[str]],
        output_path: str,
        on_progress: Callable[[float, str], None] | None = None,
        on_log: Callable[[str], None] | None = None,
        audio_only: bool = False,
    ):
        self.audio_only = audio_only
        self.project = project
        self.available = available
        self.output = Path(output_path)
        self.runner = ft.Runner()
        self._on_progress = on_progress or (lambda f, s: None)
        self._on_log = on_log or (lambda s: None)
        self._log_lines: list[str] = []

    # ---------- tiện ích ----------
    def cancel(self) -> None:
        self.runner.cancel()

    def log(self, msg: str) -> None:
        line = f"[{datetime.now():%H:%M:%S}] {msg}"
        self._log_lines.append(line)
        self._on_log(line)

    def progress(self, frac: float, status: str) -> None:
        self._on_progress(max(0.0, min(1.0, frac)), status)

    def _write_log_file(self) -> Path:
        d = ft.data_dir() / "logs"
        d.mkdir(exist_ok=True)
        p = d / f"render_{datetime.now():%Y%m%d_%H%M%S}.log"
        p.write_text("\n".join(self._log_lines), encoding="utf-8")
        _prune_logs(d)
        return p

    # ---------- chạy ----------
    def run(self) -> Path:
        t0 = time.time()
        try:
            src = source_clash(self.project, self.output)
            if src:
                raise RenderError(f"File xuất trùng với file nguồn của dự án:\n{src}\n\nXuất vào đó sẽ làm mất file gốc — "
                                  "đổi tên file hoặc thư mục lưu.")
            out = self._run_audio() if self.audio_only else self._run()
            self.log(f"Hoàn tất sau {_fmt_dur(time.time() - t0)}: {out}")
            return out
        except ft.CancelledError:
            self.log("Đã huỷ.")
            raise
        except Exception as e:  # noqa: BLE001
            self.log(f"LỖI: {e}")
            if _disk_full(e):
                raise RenderError("Ổ đĩa đã đầy trong lúc xuất. Giải phóng chỗ trống (hoặc bấm Xoá bộ nhớ đệm ở trang "
                                  "Cài đặt) rồi xuất lại.\n\nChi tiết: " + str(e)[-600:]) from e
            raise
        finally:
            try:
                self.log(f"Log: {self._write_log_file()}")
            except OSError:
                pass

    def _run(self) -> Path:
        proj = self.project
        vs, ms, ex = proj.video, proj.music, proj.export
        preset = encoders.PRESETS[ex.preset]

        self.progress(0, "Đang phân tích clip và nhạc…")
        tl = timeline.build(proj)
        for w in tl.warnings:
            self.log(f"Cảnh báo: {w}")
        for n in tl.notes:
            self.log(n)
        if not tl.ok:
            raise RenderError("\n".join(tl.errors))
        plan = tl.video
        total = tl.total
        self.log(f"Xuất {tl.width}x{tl.height} @ {float(tl.fps):g} fps, dài {_fmt_dur(total)} "
                 f"({plan.rounds} lượt).")

        out_dir = self.output.parent
        out_dir.mkdir(parents=True, exist_ok=True)
        stage = self._stage_dir(tl)
        est = tl.estimate_bytes()
        free = shutil.disk_usage(stage).free
        if free < est:
            self.log(f"Cảnh báo: ổ đĩa có thể không đủ chỗ (ước tính {_fmt_size(est)}, "
                     f"còn trống {_fmt_size(free)}). Sẽ kiểm tra lại chính xác sau khi chuẩn hoá clip.")

        # ----- 1. khối video -----
        segs = planner.segments(plan, tl.frames)
        paths = {k: inf.path for k, inf in tl.clip_infos.items()}
        self._check_cache_space(segs, est)
        encoder = encoders.pick(preset.codec, ex.encoder, self.available)
        self.strict_cap = ex.bitrate_cap in ("mbps", "size")

        def cap_for(enc: str) -> int:
            return encoders.maxrate_kbps(ex.bitrate_cap, ex.cap_gb if ex.bitrate_cap == "size" else ex.cap_mbps,
                                         tl.width, tl.height, float(tl.fps), total, 320 if ex.audio == "max" else 192,
                                         encoders.cap_blocks(enc, len(segs)))

        self.maxrate = cap_for(encoder)
        if self.maxrate:
            self.log(f"Giới hạn bitrate hình: tối đa {self.maxrate / 1000:.1f} Mbps "
                     f"({encoders.BITRATE_CAPS.get(ex.bitrate_cap, ex.bitrate_cap)}).")
        blocks = None
        while blocks is None:
            try:
                blocks = self._encode_blocks(segs, paths, tl, encoder)
            except ft.FFmpegError as e:
                if ft.OPTIONS.get("hwdec") and hwdec.is_decode_failure(e.stderr or str(e)):
                    # card không GIẢI MÃ được clip này (codec lạ, driver…): giải mã bằng CPU, vẫn mã hoá bằng card.
                    # Tắt tới khi đổi Cài đặt / mở lại app — không thử lại mỗi lần xuất.
                    self.log(f"Card không giải mã được clip ({ft.OPTIONS['hwdec']}) — chuyển sang giải mã bằng CPU, "
                             f"vẫn mã hoá bằng {encoder}.")
                    ft.OPTIONS["hwdec"] = ""
                    continue
                if not encoders.is_hardware(encoder) or not _is_encoder_failure(e):
                    raise  # lỗi không do card đồ hoạ (clip hỏng, ổ đầy…): mã hoá lại bằng CPU cũng hỏng y như vậy
                jobs = gpu_jobs(encoder)
                # NVENC: chỉ lỗi giới hạn phiên mới bớt phiên. AMF / QSV chưa rõ câu báo (chưa thử máy thật) → giữ
                # cách cũ: lỗi card nào cũng thử bớt phiên trước khi sang CPU
                if jobs > 1 and (_is_session_limit(e) or "nvenc" not in encoder):
                    # card / driver cũ chỉ cho 2–3 phiên mã hoá cùng lúc: bớt số khối song song, vẫn dùng card
                    # (khối đã xong nằm trong bộ nhớ đệm, không làm lại). Nhớ mức này cho các lần xuất sau.
                    _GPU_JOBS[encoder] = jobs - 1
                    self.log(f"Card đồ hoạ từ chối {jobs} phiên cùng lúc — thử lại với {jobs - 1} phiên.")
                    continue
                # lỗi card khác (khung hình / tham số card không nhận…): chỉ lượt này dùng CPU, không bớt số phiên
                self.log(f"Encoder {encoder} lỗi, chuyển sang CPU. Chi tiết:\n{e}")
                encoder = encoders.ENCODERS[preset.codec]["cpu"]
                self.maxrate = cap_for(encoder)

        # ----- 2. tiếng gốc -----
        src_blocks = {}
        if tl.use_source:
            if vs.denoise != "off":  # tiếng gốc đã lọc tạp âm (gió, ù nền) thay cho tiếng trong clip
                self.log(f"Lọc tạp âm tiếng gốc — mức {denoise.LABELS.get(vs.denoise, vs.denoise)}:")
                paths = denoise.denoise_paths(
                    self.runner, paths, tl.audible, vs.denoise, self.log,
                    lambda f: self.progress(W_VIDEO, f"Đang lọc tạp âm tiếng gốc… {int(f * 100)}%"))
            sgains = {}
            if vs.source_level:
                self.progress(W_VIDEO, "Đang đo độ to tiếng gốc…")
                sgains = audio_build.source_gains(self.runner, paths, tl.audible, self.project.music.lufs, self.log)
            uniq = list(dict.fromkeys(segs))

            def src_blocks_from(use: dict[int, str]) -> dict:
                return dict(zip(uniq, _parallel(
                    uniq, lambda seg: video_build.source_audio_segment(
                        self.runner, seg, use, tl.audible, tl.fps, vs.fade_out, tl.offsets, sgains, tl.speeds), 4,
                    lambda k: self.progress(W_VIDEO + W_SRC * k / len(uniq), "Đang tách tiếng gốc…"))))
            try:
                src_blocks = src_blocks_from(paths)
            except ft.FFmpegError as e:
                if not audio_build.is_decode_failure(e):
                    raise
                # tiếng gốc của một clip có đoạn dữ liệu rác: tách lại từ bản sạch tiếng gốc (bỏ đoạn hỏng)
                self.log("Tiếng gốc của một clip có đoạn hỏng làm lỗi lượt tách — tạo bản sạch tiếng gốc rồi tách lại.")
                src_blocks = src_blocks_from({k: audio_build.clean_copy(self.runner, p) if tl.audible.get(k) else p
                                              for k, p in paths.items()})

        # ----- 3. đo âm lượng nhạc -----
        used_tracks = sorted({it.track for it in tl.music_items})
        gains = self._measure_gains(tl, used_tracks, W_VIDEO + W_SRC, W_LOUD)

        # ----- 4. danh sách ghép + filtergraph -----
        job_dir = ft.cache_dir("jobs") / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        job_dir.mkdir(parents=True)
        vlist = job_dir / "video.ffconcat"
        v_items = [(blocks[seg], video_build.seconds(seg.frames, tl.fps)) for seg in segs]
        video_build.write_concat(vlist, v_items)

        sizes = {p: os.path.getsize(p) for p in {p for p, _ in v_items}}
        exact = sum(sizes[p] for p, _ in v_items) + 320_000 / 8 * total
        free = shutil.disk_usage(stage).free
        if free < exact * 1.05:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise RenderError(f"Ổ đĩa không đủ chỗ: cần {_fmt_size(exact * 1.05)}, "
                              f"còn trống {_fmt_size(free)}.")
        self.log(f"Dung lượng dự kiến: {_fmt_size(exact)}")

        base_inputs = ["-v", "error", "-f", "concat", "-safe", "0", "-i", str(vlist)]
        source_label = None
        next_in = 1
        if tl.use_source:
            alist = job_dir / "source_audio.ffconcat"
            a_items = [(src_blocks[seg], video_build.seconds(seg.frames, tl.fps)) for seg in segs]
            video_build.write_concat(alist, a_items)
            base_inputs += ["-f", "concat", "-safe", "0", "-i", str(alist)]
            source_label = "1:a"
            next_in = 2
        gpath = job_dir / "graph.txt"
        partial = stage / (self.output.stem + ".dang-xuat.mp4")

        def build_mux_args(force: bool = False) -> tuple[list[str], bool]:
            extra_in: list[str] = []
            g: list[str] = []
            music_label = None
            if tl.use_music and tl.music_items:
                t_paths = {t: tl.track_infos[t].path for t in used_tracks}
                self.progress(W_VIDEO + W_SRC + W_LOUD, "Đang kiểm tra file nhạc…")
                t_paths = audio_build.usable_paths(self.runner, t_paths, self.log, force)  # đoạn hỏng → bản sạch
                if len(tl.music_items) > audio_build.MUSIC_DIRECT_MAX:
                    m_in, m_lines = audio_build.music_concat_graph(
                        self.runner, tl.music_items, t_paths, gains, ms, total, job_dir, next_in)
                    extra_in += m_in
                    g += m_lines
                else:
                    g += audio_build.music_graph(tl.music_items, t_paths, gains, ms, total)
                music_label = "music"
            ambient_labels = []
            if tl.ambient_infos:
                keys = sorted(tl.ambient_infos)
                lines, ambient_labels = audio_build.ambient_graph(
                    self._ambient_paths(tl, keys, force), [ms.ambient[k].volume for k in keys], total,
                    ms.fade_in, ms.fade_out)
                g += lines
                if not force:
                    self.log(f"Lớp tiếng nền: {len(keys)}")
            if music_label or source_label or ambient_labels:
                g += audio_build.master_graph(music_label, source_label, vs.music_volume,
                                              vs.source_volume, total, ambient_labels)
            cmd = [*base_inputs, *extra_in]
            if g:
                gpath.write_text("\n".join(g), encoding="utf-8")
                cmd += ["-/filter_complex", str(gpath), "-map", "0:v", "-map", "[aout]",
                        *encoders.audio_args(ex.audio, self.available), "-ar", "48000", "-ac", "2"]
            else:
                cmd += ["-map", "0:v", "-an"]
            cmd += ["-c:v", "copy"]
            if preset.codec == "hevc":
                cmd += ["-tag:v", "hvc1"]
            cmd += ["-t", f"{total:.6f}"]
            if total <= FASTSTART_MAX:
                # chỉ mục (moov) ở đầu file để xem được ngay trên web. Giữ sẵn chỗ cho nó thay vì +faststart:
                # +faststart ghi lại CẢ file lần nữa (file 4 GB mất thêm 25–50 giây); giữ chỗ thì ghi một lần là xong.
                cmd += ["-moov_size", str(moov_reserve(total, tl.fps))]
            cmd += ["-metadata", f"title={proj.name}", "-f", "mp4", str(partial)]
            return cmd, bool(g)

        # ----- 5. ghép -----
        base = W_VIDEO + W_SRC + W_LOUD
        start = time.time()

        def on_mux(block: dict[str, str]) -> None:
            try:
                t = int(block.get("out_time_us", "0")) / 1e6
            except ValueError:
                return
            frac = min(1.0, t / total) if total else 1.0
            if frac >= 0.999:
                self.progress(base + W_MUX * 0.999, "Đang hoàn tất file…")
                return
            elapsed = time.time() - start
            eta = elapsed / frac * (1 - frac) if frac > 0.01 else 0
            self.progress(base + W_MUX * frac,
                          f"Đang ghép video + âm thanh… {_fmt_dur(t)}/{_fmt_dur(total)}"
                          + (f" — còn ~{_fmt_dur(eta)}" if eta else ""))

        try:
            has_graph = False
            try:
                args, has_graph = build_mux_args(force=False)
                self.log("Đang ghép…")
                start = time.time()
                self.runner.ffmpeg(args, on_progress=on_mux)
            except ft.FFmpegError as e:
                if not ((has_graph or tl.has_audio) and audio_build.is_decode_failure(e)):
                    raise
                # một file nhạc / tiếng nền có gói dữ liệu hỏng lọt qua bước kiểm tra nhanh: dùng bản sạch cho mọi
                # file âm thanh rồi ghép lại (khối hình đã mã hoá xong, chỉ làm lại bước ghép)
                self.log("Một file nhạc / tiếng nền có đoạn hỏng làm lỗi lượt ghép — tạo bản sạch cho mọi file âm "
                         f"thanh rồi ghép lại. Chi tiết:\n{e}")
                partial.unlink(missing_ok=True)
                args, has_graph = build_mux_args(force=True)
                start = time.time()
                self.runner.ffmpeg(args, on_progress=on_mux)
        except BaseException:
            partial.unlink(missing_ok=True)
            shutil.rmtree(job_dir, ignore_errors=True)
            raise
        shutil.rmtree(job_dir, ignore_errors=True)
        self.output = self._deliver(partial)

        # ----- 6. file kèm (lỗi ở đây chỉ cảnh báo: video đã xuất xong) -----
        if ex.tracklist and tl.music_items:
            def write_tracklist() -> None:
                t_paths = {t: tl.track_infos[t].path for t in used_tracks}
                text, warns = tracklist.build(tl.music_items, t_paths, total)
                tpath = _tracklist_file(self.output)
                tpath.write_text(text, encoding="utf-8")
                self.log(f"Tracklist: {tpath}")
                for w in warns:
                    self.log(f"Cảnh báo tracklist: {w}")
            self._side_file("tracklist", write_tracklist)
        if ex.markers:
            def write_markers() -> None:
                names = [Path(c.path).name for c in vs.clips]
                marks = markers.build(tl, names, vs.intro, vs.outro)
                files = markers.write_all(marks, tl.fps, self.output, (tl.width, tl.height), total)
                n_norm = sum(1 for m in marks if m.kind == "THƯỜNG")
                self.log(f"Mốc thời gian cho editor: {len(marks)} đoạn ({n_norm} đoạn thường) → {files[0].name} "
                         "(+.csv .srt .edl)")
            self._side_file("mốc thời gian", write_markers)
        if ex.save_project_copy:
            self._side_file("bản sao dự án", lambda: proj.save(str(_project_copy(self.output))))
        self.progress(1.0, "Xong!")
        return self.output

    def _ambient_paths(self, tl: timeline.Timeline, keys: list[int], force: bool = False) -> list[str]:
        """Bản lặp liền mạch (hoà đuôi vào đầu) của từng lớp tiếng nền; file có đoạn hỏng → dùng bản sạch."""
        clean = audio_build.usable_paths(self.runner, {k: tl.ambient_infos[k].path for k in keys}, self.log, force)
        out = []
        for k in keys:
            info = tl.ambient_infos[k]
            p = audio_build.seamless_loop(self.runner, clean[k], info.duration)
            if p != info.path and not force:
                self.log(f"  Tiếng nền {Path(info.path).name}: tạo bản lặp liền mạch")
            out.append(p)
        return out

    def _measure_gains(self, tl: timeline.Timeline, used_tracks: list[int], p0: float, w: float) -> dict:
        if not tl.use_music:
            return {}
        return audio_build.track_gains(
            self.runner, self.project.music, {t: tl.track_infos[t].path for t in used_tracks}, self.log,
            lambda k, n: self.progress(p0 + w * k / max(1, n), f"Đang đo âm lượng nhạc ({k + 1}/{n})…"))

    def _run_audio(self) -> Path:
        """Chế độ xuất riêng nhạc: playlist lặp tới đủ thời lượng, kèm tiếng nền + tracklist."""
        proj = self.project
        ms, ex = proj.music, proj.export
        fmt = encoders.AUDIO_FORMATS[ms.export_format]
        self.progress(0, "Đang phân tích nhạc…")
        tl = timeline.build_audio(proj)
        for w in tl.warnings:
            self.log(f"Cảnh báo: {w}")
        if not tl.ok:
            raise RenderError("\n".join(tl.errors))
        total = tl.total
        self.log(f"Xuất riêng nhạc {fmt.label}, dài {_fmt_dur(total)}, {len(tl.music_items)} lượt bài.")
        self.output.parent.mkdir(parents=True, exist_ok=True)

        used_tracks = sorted({it.track for it in tl.music_items})
        gains = self._measure_gains(tl, used_tracks, 0.0, 0.2)
        t_paths = {t: tl.track_infos[t].path for t in used_tracks}

        job_dir = ft.cache_dir("jobs") / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        job_dir.mkdir(parents=True)
        gpath = job_dir / "graph.txt"
        partial = self._stage_dir(tl) / (self.output.stem + ".dang-xuat" + self.output.suffix)

        def build_audio_args(force: bool = False) -> list[str]:
            paths = audio_build.usable_paths(self.runner, t_paths, self.log, force)  # đoạn hỏng → bản sạch
            extra_in: list[str] = []
            # chỉ có tiếng nền (không bài nhạc nào): xuất âm thanh môi trường / ASMR
            if tl.music_items:
                if len(tl.music_items) > audio_build.MUSIC_DIRECT_MAX:
                    extra_in, g = audio_build.music_concat_graph(
                        self.runner, tl.music_items, paths, gains, ms, total, job_dir, 0)
                else:
                    g = audio_build.music_graph(tl.music_items, paths, gains, ms, total)
            else:
                g = []
            ambient_labels = []
            if tl.ambient_infos:
                keys = sorted(tl.ambient_infos)
                lines, ambient_labels = audio_build.ambient_graph(
                    self._ambient_paths(tl, keys, force), [ms.ambient[k].volume for k in keys], total,
                    ms.fade_in, ms.fade_out)
                g += lines
                if not force:
                    self.log(f"Lớp tiếng nền: {len(keys)}")
            # âm lượng nhạc của Bảng trộn âm (dùng chung mọi chế độ)
            g += audio_build.master_graph("music" if tl.music_items else None, None, proj.video.music_volume, 0,
                                          total, ambient_labels)
            gpath.write_text("\n".join(g), encoding="utf-8")
            return ["-v", "error", *extra_in, "-/filter_complex", str(gpath), "-map", "[aout]",
                    *fmt.args(self.available), "-ar", "48000", "-ac", "2", "-t", f"{total:.6f}",
                    "-metadata", f"title={proj.name}", str(partial)]

        start = time.time()

        def on_prog(block: dict[str, str]) -> None:
            try:
                t = int(block.get("out_time_us", "0")) / 1e6
            except ValueError:
                return
            frac = min(1.0, t / total) if total else 1.0
            eta = (time.time() - start) / frac * (1 - frac) if frac > 0.01 else 0
            self.progress(0.2 + 0.8 * frac, f"Đang dựng nhạc… {_fmt_dur(t)}/{_fmt_dur(total)}"
                          + (f" — còn ~{_fmt_dur(eta)}" if eta else ""))

        try:
            try:
                args = build_audio_args(force=False)
                self.log("Đang dựng nhạc…")
                start = time.time()
                self.runner.ffmpeg(args, on_progress=on_prog)
            except ft.FFmpegError as e:
                if not audio_build.is_decode_failure(e):
                    raise
                self.log("Một file nhạc / tiếng nền có đoạn hỏng làm lỗi lượt dựng — tạo bản sạch cho mọi file âm "
                         f"thanh rồi dựng lại. Chi tiết:\n{e}")
                partial.unlink(missing_ok=True)
                args = build_audio_args(force=True)
                start = time.time()
                self.runner.ffmpeg(args, on_progress=on_prog)
        except BaseException:
            partial.unlink(missing_ok=True)
            shutil.rmtree(job_dir, ignore_errors=True)
            raise
        shutil.rmtree(job_dir, ignore_errors=True)
        self.output = self._deliver(partial)
        if ex.tracklist and tl.music_items:
            def write_tracklist() -> None:
                text, _warns = tracklist.build(tl.music_items, t_paths, total)
                tpath = _tracklist_file(self.output)
                tpath.write_text(text, encoding="utf-8")
                self.log(f"Tracklist: {tpath}")
            self._side_file("tracklist", write_tracklist)
        self.progress(1.0, "Xong!")
        return self.output

    def _stage_dir(self, tl) -> Path:
        """Nơi ghi file đang xuất: cạnh file đích như thường; thư mục lưu nằm trên Google Drive / OneDrive thì ghi ra
        máy trước (bộ nhớ đệm) rồi chép sang khi xong — Drive chỉ thấy và tải lên file đã hoàn chỉnh."""
        self._cloud = cloud.provider(str(self.output.parent))
        sources = [inf.path for inf in tl.clip_infos.values()] if getattr(tl, "clip_infos", None) else []
        sources += [inf.path for inf in tl.track_infos.values()] if getattr(tl, "track_infos", None) else []
        remote = {cloud.provider(p) for p in sources} - {""}
        if remote:
            self.log(f"Mẹo: có file nguồn nằm trên {', '.join(sorted(remote))} — chuột phải thư mục đó → “Có sẵn khi "
                     "không có mạng” (Available offline) để không bị lỗi file chưa tải hết về máy.")
        if self._cloud and not ft.OPTIONS.get("cloud_stage", "1"):
            self.log(f"Thư mục lưu nằm trên {self._cloud} — ghi thẳng lên đó (đã tắt “xuất ra máy trước” trong Cài đặt).")
            self._cloud = ""
        if not self._cloud:
            return self.output.parent
        stage = ft.cache_dir("xuat-tam")
        self.log(f"Thư mục lưu nằm trên {self._cloud} — xuất ra máy trước ({stage.drive or stage}) rồi tự chép lên khi "
                 "xong, để Drive chỉ tải lên file đã hoàn chỉnh.")
        return stage

    def _deliver(self, done: Path) -> Path:
        """File đã xuất xong (`done`) → file đích. Thư mục đám mây: chép thẳng một lượt vào tên cuối (Drive chỉ tải lên
        sau khi file đóng; không đổi tên trên Drive — Drive hay giữ file vừa ghi nên đổi tên dễ hỏng). Riêng khi file
        đích đã có: chép ra tên tạm cạnh đó, đủ rồi mới thay — bấm Huỷ hay Drive lỗi giữa chừng thì bản cũ còn nguyên.
        Chép không được (mạng / Drive lỗi, ổ đầy…) thì KHÔNG mất video: chuyển vào thư mục Videos và báo chỗ."""
        if not getattr(self, "_cloud", ""):
            return _finalize(done, self.output, self.log)
        size = max(1, done.stat().st_size)
        copied, last = 0, -1
        tmp, made, replace = self.output, False, False
        try:
            dst = None
            for n in range(0, 100):  # file cùng tên đang mở ở chương trình khác: lưu sang tên khác
                tmp = self.output if n == 0 else self.output.with_name(
                    f"{self.output.stem}_moi{'' if n == 1 else n}{self.output.suffix}")
                if n and name_used(tmp):
                    continue
                try:
                    if n == 0 and tmp.exists():
                        open(tmp, "r+b").close()  # đang mở ở chương trình khác → PermissionError → tên khác
                        tmp, replace = self._drive_temp(), True
                    dst = open(tmp, "wb")
                    made = True
                    break
                except PermissionError:
                    replace = False
                    continue
            if dst is None:
                raise PermissionError(f"không ghi được {self.output}")
            if tmp != self.output and not replace:
                self.log(f"Cảnh báo: không ghi đè được {self.output.name} (file đang mở ở chương trình khác?) — "
                         f"lưu thành {tmp.name}.")
            with open(done, "rb") as src, dst:
                while chunk := src.read(8 * 1024 * 1024):
                    self.runner.check()
                    dst.write(chunk)
                    copied += len(chunk)
                    pct = copied * 100 // size
                    if pct != last:
                        last = pct
                        self.progress(0.999, f"Đang chép lên {self._cloud}… {pct}% ({_fmt_size(copied)}/"
                                             f"{_fmt_size(size)})")
            out = _finalize(tmp, self.output, self.log) if replace else tmp
        except ft.CancelledError:
            if made:
                tmp.unlink(missing_ok=True)
            done.unlink(missing_ok=True)
            raise
        except OSError as e:
            if made:  # bản chép dở trên Drive (file app vừa tạo, không phải bản cũ): xoá, đừng để ai mở nhầm
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
            keep = Path.home() / "Videos" / "KT Loop Station - chưa chép lên Drive"
            try:
                keep.mkdir(parents=True, exist_ok=True)
                spot, n = keep / self.output.name, 2
                while name_used(spot):  # bản cứu của lần lỗi trước cùng tên: giữ cả hai
                    spot = keep / f"{self.output.stem}_{n}{self.output.suffix}"
                    n += 1
                out = Path(shutil.move(str(done), str(spot)))
            except OSError:
                out = done
            self.log(f"Cảnh báo: không chép được lên {self._cloud} ({e}). Video đầy đủ đang nằm ở {out} — chép "
                     "sang Drive bằng tay.")
            return out
        done.unlink(missing_ok=True)
        self.log(f"Đã chép lên {self._cloud}: {out}")
        return out

    def _drive_temp(self) -> Path:
        """Tên tạm chưa dùng cạnh file đích (có ".dang-xuat." nên quét thư mục hàng loạt bỏ qua)."""
        n = 1
        while True:
            tmp = self.output.with_name(f"{self.output.stem}.dang-xuat{'' if n == 1 else n}{self.output.suffix}")
            if not tmp.exists():
                return tmp
            n += 1

    def _side_file(self, what: str, fn) -> None:
        try:
            fn()
        except OSError as e:
            self.log(f"Cảnh báo: không ghi được file kèm ({what}): {e}. Video vẫn đã xuất xong.")

    def _check_cache_space(self, segs, est: float) -> None:
        """Khối video lưu ở bộ nhớ đệm (ổ của %LOCALAPPDATA%, thường là C:). Thiếu chỗ thì tự xoá khối cũ nhất."""
        uniq = sum(s.frames for s in set(segs))
        allf = sum(s.frames for s in segs) or 1
        need = int(est * uniq / allf * 1.2) + 1024 ** 3
        try:
            free = shutil.disk_usage(ft.cache_dir("blocks")).free
        except OSError:
            return
        if free >= need:
            return
        freed = ft.prune_cache(need_free=need)
        if freed:
            self.log(f"Ổ chứa bộ nhớ đệm sắp đầy — đã tự xoá {_fmt_size(freed)} khối cũ.")
        free = shutil.disk_usage(ft.cache_dir("blocks")).free
        if free < need:
            self.log(f"Cảnh báo: ổ chứa bộ nhớ đệm ({ft.cache_dir('blocks').anchor}) chỉ còn {_fmt_size(free)}, "
                     f"lượt xuất này có thể cần khoảng {_fmt_size(need)}.")

    def _encode_blocks(self, segs, paths, tl: timeline.Timeline, encoder: str) -> dict:
        vs, ex = self.project.video, self.project.export
        uniq = list(dict.fromkeys(segs))
        n_x = sum(1 for s in uniq if s.kind == "xfade")
        look = look_mod.from_settings(vs)
        if look is not None:
            parts = ([f"màu {look_mod.COLOR_PRESETS[look.color][0]} {look.strength}%"] if look.has_color else []) \
                + ([f"logo {Path(look.logo).name} ({look.logo_opacity}%)"] if look.has_logo else [])
            self.log("Màu & Logo: " + ", ".join(parts))
        self.log(f"Encoder: {encoder} — {len(uniq)} khối video khác nhau ({n_x} đoạn crossfade), "
                 f"ghép thành {len(segs)} khối.")
        jobs = gpu_jobs(encoder)
        if jobs > 1 and len(uniq) > 1:
            self.log(f"Chuẩn hoá {jobs} khối cùng lúc")

        def one(seg):
            return video_build.encode_segment(
                self.runner, seg, paths, tl.fps, tl.width, tl.height, vs.fit, encoder, ex.quality,
                vs.fade_out, tl.offsets, getattr(self, "maxrate", 0), look, vs.look_bookends,
                getattr(self, "strict_cap", False), tl.speeds)

        def step(done: int) -> None:
            self.progress(W_VIDEO * done / len(uniq), f"Đang chuẩn hoá {done + 1}/{len(uniq)} khối bằng {encoder}"
                          + (f" ({jobs} khối cùng lúc)…" if jobs > 1 else "…"))

        blocks = dict(zip(uniq, _parallel(uniq, one, jobs, step)))
        self.progress(W_VIDEO, "Đã chuẩn hoá xong video.")
        return blocks


_GPU_JOBS: dict[str, int] = {}  # encoder → số phiên song song đã giảm (card từ chối nhiều phiên), nhớ tới khi tắt app


def gpu_jobs(encoder: str) -> int:
    """Số khối chuẩn hoá cùng lúc cho encoder này: mức mặc định, hoặc mức đã giảm sau khi card từ chối."""
    return min(encoders.parallel_jobs(encoder), _GPU_JOBS.get(encoder, 99))


def moov_reserve(total: float, fps) -> int:
    """Byte giữ sẵn ở đầu file cho chỉ mục: mỗi khung hình / khung âm thanh tốn ≤ ~24 byte (kích thước, vị trí, thời
    điểm…) → giữ 40 byte mỗi khung + 512 KB cho chắc (thiếu chỗ là ffmpeg báo lỗi). Thừa vài MB không đáng kể."""
    frames = total * float(fps) + total * 48000 / 1024
    return int(frames * 40) + 512 * 1024


def _parallel(items: list, fn, jobs: int, on_step=None) -> list:
    """Chạy fn(item) cho từng item, tối đa `jobs` việc cùng lúc, trả kết quả đúng thứ tự. Lỗi ở một việc: huỷ các
    việc chưa chạy, đợi việc đang chạy xong rồi báo lỗi đó (để xuất lại bằng CPU nếu card đồ hoạ lỗi)."""
    if jobs <= 1 or len(items) <= 1:
        out = []
        for k, it in enumerate(items):
            if on_step:
                on_step(k)
            out.append(fn(it))
        return out
    from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
    results: list = [None] * len(items)
    done = 0
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futs = {pool.submit(fn, it): k for k, it in enumerate(items)}
        pending = set(futs)
        if on_step:
            on_step(0)
        while pending:
            finished, pending = wait(pending, return_when=FIRST_EXCEPTION)
            for f in finished:
                if f.exception() is not None:
                    for p in pending:
                        p.cancel()
                    wait(pending)
                    raise f.exception()
                results[futs[f]] = f.result()
                done += 1
            if on_step and done < len(items):
                on_step(done)
    return results


def _fmt_dur(sec: float) -> str:
    s = int(sec)
    if s >= 3600:
        return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"
    return f"{s // 60}:{s % 60:02d}"


def _fmt_size(b: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if b < 1024:
            return f"{b:.0f} {unit}"
        b /= 1024
    return f"{b:.1f} TB"


def output_path(out_dir: str, name: str, own_folder: bool, taken: set[str] | None = None,
                project: Project | None = None) -> str:
    """Đường dẫn file xuất. own_folder: <thư mục>/<tên>/<tên>.mp4 — mỗi video một thư mục riêng chứa cả file kèm.
    taken (hàng đợi): tự thêm hậu tố _2, _3… khi trùng trên đĩa hoặc trong hàng đợi, không hỏi. `project`: tính cả
    file kèm sẽ ghi (bản sao dự án, mốc thời gian…) là trùng."""
    p = Path(name)
    stem, ext = p.stem, p.suffix

    def make(s: str) -> Path:
        return Path(out_dir) / s / f"{s}{ext}" if own_folder else Path(out_dir) / f"{s}{ext}"

    if taken is None:
        return str(make(stem))
    cand, n = make(stem), 2
    def on_disk(c: Path) -> bool:
        return bool(existing_files(project, c, project.output_kind == "music_only")) if project else c.exists()

    while str(cand).lower() in taken or on_disk(cand):
        cand = make(f"{stem}_{n}")
        n += 1
    return str(cand)


def version_outputs(out_dir: str, name: str, ext: str, own_folder: bool, n: int,
                    taken: set[str] | None = None) -> list[str]:
    """Đường dẫn cho n bản nhạc: <tên>_ban-1.mp3 … <tên>_ban-n.mp3, chung một thư mục riêng nếu own_folder.
    Tự thêm hậu tố _2, _3… vào tên (cả thư mục) nếu đã có trên đĩa hoặc trong hàng đợi."""
    taken = taken or set()
    stem, k = strip_ext(name, ext), 1
    while True:
        s = stem if k == 1 else f"{stem}_{k}"
        base = Path(out_dir) / s if own_folder else Path(out_dir)
        outs = [base / f"{s}_ban-{i + 1}{ext}" for i in range(n)]
        if not (own_folder and base.exists()) and not any(o.exists() or str(o).lower() in taken for o in outs):
            return [str(o) for o in outs]
        k += 1


MEDIA_EXTS = {".mp4", ".mov", ".mkv", ".m4v", ".webm", ".avi", ".mp3", ".flac", ".wav", ".m4a", ".aac", ".ogg",
              ".opus"}
_BAD_CHARS = set('<>:"/\\|?*')


def strip_ext(name: str, ext: str = "") -> str:
    """Bỏ đuôi file chỉ khi đó thật là đuôi media (“Lofi Vol.1” giữ nguyên, “Lofi.mp3” → “Lofi”)."""
    root, e = os.path.splitext(name)
    return root if e and (e.lower() == ext.lower() or e.lower() in MEDIA_EXTS) else name


def clean_filename(name: str) -> str:
    """Tên file người dùng gõ: bỏ ký tự Windows không cho phép (: ? * " < > | / \\), khoảng trắng / dấu chấm thừa."""
    s = "".join("_" if ch in _BAD_CHARS or ord(ch) < 32 else ch for ch in name).strip().rstrip(". ")
    return s


def default_output_name(project: Project) -> str:
    safe = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in project.name).strip() or "video"
    return f"{safe}_{datetime.now():%Y%m%d_%H%M}.mp4"
