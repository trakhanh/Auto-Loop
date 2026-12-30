"""Bài thử bắt buộc ở mục 7 của WebLive/docs/app-xu-ly-video.md, chạy thật ở đúng cỡ 4K với chuẩn mặc định AV1_4K_ECO,
rồi chạy lại vài tệp với từng bộ mã hoá có trên máy.

    python -m tests.normalize_check <thư mục nháp> [chuẩn]

In từng bài: đưa vào gì, ra gì. Bộ mã hoá không có trên máy thì ghi rõ là chưa thử."""
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
scratch = Path(os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "normalize_check"))
os.environ["KTLS_DATA_DIR"] = str(scratch / "data")
from loopstation.core import ffmpeg_tools as ft  # noqa: E402
from loopstation.core import normalizer as nz  # noqa: E402

for s in (sys.stdout, sys.stderr):
    s.reconfigure(encoding="utf-8", errors="replace")
P = nz.PROFILES[sys.argv[2] if len(sys.argv) > 2 else nz.DEFAULT_PROFILE]
SEC = 2
raw, src, dst, work = (scratch / n for n in ("mau", "Video gốc", "Kho nhận", "tam"))
for d in (raw, src, dst, work):
    shutil.rmtree(d, ignore_errors=True)
for d in (raw, src):
    d.mkdir(parents=True)
ok = True


def check(name: str, good: bool, note: str = "") -> None:
    global ok
    ok = ok and bool(good)
    print(("  OK    " if good else "  LỖI   ") + name + (f"  [{note}]" if note else ""), flush=True)


def ff(*args) -> None:
    r = ft.run([ft.ffmpeg(), "-v", "error", "-y", *map(str, args)])
    assert r.returncode == 0, r.stderr[-1500:]


def pic(size="3840x2160", rate=30, sec=SEC):
    return ["-f", "lavfi", "-i", f"testsrc2=s={size}:r={rate}:d={sec}"]


def tone(sec=SEC):
    return ["-f", "lavfi", "-i", f"sine=440:r=44100:d={sec}"]


AAC = ["-c:a", "aac", "-ar", "44100", "-ac", "2"]
RIGHT = nz.PROFILES["AV1_4K_ECO"]
SVT = next(e for e in nz.ENCODERS if e.id == "libsvtav1")
AV1 = [*nz.video_options(SVT, RIGHT), "-pix_fmt", "yuv420p"]
ONE = [x.replace(":tile-columns=1", ":tile-columns=0") for x in AV1]
SLOW_KEY = ["300" if a == "-g" else b for a, b in zip([""] + AV1, AV1)]
X264 = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "60"]
X265 = ["-c:v", "libx265", "-preset", "ultrafast", "-x265-params", "log-level=error"]
HDR = ["-color_primaries", "bt2020", "-color_trc", "smpte2084", "-colorspace", "bt2020nc"]
BARS = ("red", "green", "blue", "orange")  # bốn dải màu thường, đổi sang HDR10 rồi xem app đưa về có còn đậm không
TO_HDR = ("setparams=color_primaries=bt709:color_trc=bt709:colorspace=gbr:range=pc,zscale=t=linear:npl=203,format=gbrpf32le,"
          "zscale=p=bt2020,zscale=t=smpte2084:m=bt2020nc:r=tv:npl=203,format=yuv420p10le")

t0 = time.time()
print(f"Tạo video mẫu ({P.name})…", flush=True)
ff(*pic(), *tone(), *AV1, *AAC, raw / "dung.mp4")
jobs = [
    (*pic(sec=12), *tone(12), *SLOW_KEY, *AAC, raw / "key10.mp4"),
    (*pic(rate=60), *tone(), *X265, "-pix_fmt", "yuv420p10le", *AAC, raw / "hevc60.mp4"),
    (*pic(), *tone(), *ONE, *AAC, raw / "1cot.mp4"),
    (*pic("1920x1080"), *tone(), *X264, *AAC, raw / "1080.mp4"),
    (*[x for c in BARS for x in ("-f", "lavfi", "-i", f"color={c}:s=960x2160:r=30:d={SEC}")], *tone(), "-filter_complex",
     "".join(f"[{i}:v]format=gbrp[c{i}];" for i in range(4)) + "[c0][c1][c2][c3]hstack=4," + TO_HDR + "[v]", "-map", "[v]",
     "-map", "4:a", *X265, *HDR, *AAC, raw / "hdr.mp4"),
    ("-f", "lavfi", "-i", f"color=black:s=2160x3840:r=30:d={SEC},drawbox=x=680:y=1520:w=800:h=800:color=white:t=fill",
     *tone(), *X264, *AAC, raw / "doc.mp4"),
    ("-f", "lavfi", "-i", f"testsrc2=s=3840x2160:r=30:d={SEC}", *tone(), *X264, *AAC, raw / "goc.mov"),
]
with ThreadPoolExecutor(2) as ex:
    list(ex.map(lambda a: ff(*a), jobs))
ff("-i", raw / "dung.mp4", "-c", "copy", raw / "vo.mkv")
ff("-i", raw / "dung.mp4", *tone(1), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "libmp3lame", raw / "mp3.mp4")
ff("-i", raw / "dung.mp4", "-an", "-c", "copy", raw / "cam.mp4")

FILES = {"01 đúng chuẩn.mp4": "dung.mp4", "02 vỏ khác.mkv": "vo.mkv", "03 tiếng ngắn.mp4": "mp3.mp4", "04 không tiếng.mp4": "cam.mp4",
         "05 keyframe 10 giây.mp4": "key10.mp4", "06 hevc 10-bit 60.mp4": "hevc60.mp4", "07 một cột.mp4": "1cot.mp4",
         "08 nhỏ 1080p.mp4": "1080.mp4", "09 HDR.mp4": "hdr.mp4", "10 dọc.mp4": "doc.mp4", "12/a.mov": "goc.mov",
         "12/a.mkv": "vo.mkv", "13 Thư mục con/Mưa đêm ở Huế.mp4": "dung.mp4"}
for name, from_ in FILES.items():
    (src / name).parent.mkdir(exist_ok=True)
    shutil.copy2(raw / from_, src / name)
whole = (raw / "goc.mov").read_bytes()
(src / "11 cắt cụt.mp4").write_bytes(whole[:len(whole) // 2])
for f in src.rglob("*.*"):
    if f.is_file():
        os.utime(f, (time.time() - 60,) * 2)
print(f"  mẫu xong sau {time.time() - t0:.0f} giây")


def run(profile, encoders=None, only=None, to=dst, runner=None, watch=None):
    ev = []

    def on(e):
        ev.append(e)
        if watch:
            watch(e)
    total = nz.process_folder(src, to, profile, encoders, work_root=work, runner=runner, on_event=on, only=only)
    return total, {e["name"]: e for e in ev if e["type"] in ("done", "failed", "skipped")}


def pixel(file: Path, x: int, y: int) -> tuple[int, int, int]:
    import subprocess
    r = subprocess.run([ft.ffmpeg(), "-v", "error", "-ss", "1", "-i", str(file), "-frames:v", "1", "-vf",
                        f"crop=2:2:{x}:{y},format=rgb24", "-f", "rawvideo", "-"], capture_output=True, check=True)
    return tuple(r.stdout[:3])


runner = ft.Runner(low_priority=True)
encs = nz.find_encoders(P, runner)
print(f"Bộ mã hoá làm được {P.name}: " + ", ".join(f"{e.name} ({e.id})" for e in encs))
t0 = time.time()
total, r = run(P, encs)
print(f"  chạy cả thư mục: {time.time() - t0:.0f} giây · {total}")
right = P.codec == "av1"  # mẫu "đúng chuẩn" là AV1: với chuẩn khác chúng phải được làm lại
if right:
    e = r["01 đúng chuẩn.mp4"]
    check("Video đúng chuẩn → keep, giống hệt", e.get("action") == "keep"
          and Path(e["target"]).read_bytes() == (src / "01 đúng chuẩn.mp4").read_bytes())
    check("Cùng video trong vỏ .mkv → remux", r["02 vỏ khác.mkv"].get("action") == "remux")
    e = r["03 tiếng ngắn.mp4"]
    i = nz.inspect(e["target"], runner)
    check("Tiếng MP3 ngắn hơn hình → audio, dài bằng hình", e["action"] == "audio" and abs(i.audio.seconds - i.video.seconds) < 0.1,
          f"tiếng {i.audio.seconds:.2f} s, hình {i.video.seconds:.2f} s")
    e = r["04 không tiếng.mp4"]
    vol = ft.run([ft.ffmpeg(), "-i", e["target"], "-af", "volumedetect", "-vn", "-f", "null", "-"]).stderr
    check("Không có tiếng → có tiếng im lặng", e["action"] == "audio" and "max_volume: -91" in vol)


def encoded(name: str):
    e = r[name]
    if e.get("action") != "encode":
        return None, str(e.get("message") or e.get("action"))
    i = nz.inspect(e["target"], runner)
    v = i.video
    return i, f"{e['encoder']}: {v.codec} {v.width}×{v.height} {v.fps:g} hình {v.pixels}, {v.tiles} cột, keyframe {v.keyframe_sec:.2f} s"


i, note = encoded("05 keyframe 10 giây.mp4")
check("Keyframe cách 10 giây → encode, còn 2 giây", i and i.video.keyframe_sec <= 2.05, note)
i, note = encoded("06 hevc 10-bit 60.mp4")
check("4K H.265 10-bit 60 hình → đúng chuẩn, 30 hình, 8-bit", i and i.video.codec == P.codec and i.video.fps == 30
      and i.video.pixels == "yuv420p" and i.video.tiles != 1, note)
i, note = encoded("07 một cột.mp4")
check("4K AV1 một cột → encode, có 2 cột", i and i.video.tiles != 1, note)
check("1080p với chuẩn 4K → TOO_SMALL", r["08 nhỏ 1080p.mp4"].get("code") == "TOO_SMALL")
i, note = encoded("09 HDR.mp4")
def depth(file: Path) -> list[float]:
    """Độ đậm từng dải màu, 0–100. Màu gốc đều là 100."""
    px = [pixel(file, 480 + 960 * k, 1080) for k in range(4)]
    return [round(100 * (max(p) - min(p)) / max(1, max(p))) for p in px]


got, plain = depth(Path(r["09 HDR.mp4"]["target"])) if i else [0], depth(src / "09 HDR.mp4")
check("HDR → encode, màu không bị nhợt", i and min(got) >= 90 and min(plain) < 75,
      f"độ đậm đỏ, lục, lam, cam: {got}; không đổi HDR thì chỉ {plain}")
i, note = encoded("10 dọc.mp4")
if i:
    f = Path(r["10 dọc.mp4"]["target"])
    # khung 2160×3840 thu còn 1215×2160, ô vuông 800 → 450, nằm giữa
    inside = [pixel(f, 1920 + dx, 1080 + dy) for dx, dy in ((0, 0), (-214, 0), (214, 0), (0, -214), (0, 214))]
    outside = [pixel(f, 1920 + dx, 1080 + dy) for dx, dy in ((-236, 0), (236, 0), (0, -236), (0, 236), (-1800, 0), (1800, 0))]
    check("Video dọc → viền đen hai bên, hình không méo", min(min(p) for p in inside) > 200 and max(max(p) for p in outside) < 40)
else:
    check("Video dọc", False, note)
check("Tệp cắt cụt → UNREADABLE", r["11 cắt cụt.mp4"].get("code") == "UNREADABLE")
check("Các tệp sau tệp lỗi vẫn chạy", total.failed == 2 and total.done == len(FILES) - 1)
outs = sorted(p.name for p in (dst / "12").glob("*"))
check("a.mov và a.mkv → hai tệp khác tên", outs == ["a (2).mp4", "a.mp4"], ", ".join(outs))
check("Tên tiếng Việt, thư mục con giữ nguyên", (dst / "13 Thư mục con" / "Mưa đêm ở Huế.mp4").is_file())
again, r2 = run(P, encs)
check("Chạy lại lần hai → bỏ qua hết tệp đã làm", (again.done, again.skipped) == (0, total.done), str(again))
stopper = ft.Runner(low_priority=True)
other = scratch / "Kho dừng"
shutil.rmtree(other, ignore_errors=True)
seen_part = []


def stop_now(e):
    if e["type"] == "progress" and e["name"].startswith("06"):
        seen_part.append(e.get("part"))
        stopper.cancel()


try:
    run(P, encs, to=other, runner=stopper, watch=stop_now, only={"01 đúng chuẩn.mp4", "06 hevc 10-bit 60.mp4"} if right
        else {"06 hevc 10-bit 60.mp4"})
    stopped = False
except ft.CancelledError:
    stopped = True
left = sorted(p.name for p in other.rglob("*") if p.is_file())
check("Bấm Dừng giữa chừng → không để lại tệp dở", stopped and seen_part and left == (["01 đúng chuẩn.mp4"] if right else [])
      and not (work.exists() and any(work.iterdir())), ", ".join(left))
bad = [p for p in dst.rglob("*") if p.is_file() and nz.decide(nz.inspect(p, runner), P)[0] != "keep"]
check("Mọi tệp trong kho đọc lại đều đúng chuẩn", not bad, ", ".join(p.name for p in bad))

if len(sys.argv) <= 2:
    print(f"Từng bộ mã hoá ({SEC} giây 4K 60 hình 10-bit):")
    for prof in ("AV1_4K_ECO", "HEVC_4K_ECO", "H264_4K"):
        have = {e.id for e in nz.find_encoders(nz.PROFILES[prof], runner)}
        for e in nz.ENCODERS:
            if e.codec != nz.PROFILES[prof].codec:
                continue
            if e.id not in have:
                print(f"  chưa thử {prof} bằng {e.name} ({e.id}): máy này không có")
                continue
            to = scratch / f"Kho {prof} {e.id}"
            shutil.rmtree(to, ignore_errors=True)
            t0 = time.time()
            _, got = run(nz.PROFILES[prof], [e], only={"06 hevc 10-bit 60.mp4"}, to=to)
            g = got["06 hevc 10-bit 60.mp4"]
            check(f"{prof} bằng {e.name} ({e.id})", g["type"] == "done", f"{time.time() - t0:.0f} giây"
                  + (f" · {g['code']}: {g['detail'][-200:]}" if g["type"] == "failed" else ""))
print("TẤT CẢ OK" if ok else "CÓ LỖI")
sys.exit(0 if ok else 1)
