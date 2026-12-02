"""Kiểm lõi nhóm theo số cảnh + kịch bản (không Qt)."""
from pathlib import Path

from loopstation.core import scenes as sc


def test_scene_of():
    assert sc.scene_of("01_a.mp4") == 1
    assert sc.scene_of("1-a.png") == 1
    assert sc.scene_of("12.jpg") is None
    assert sc.scene_of("12 a.jpg") is None
    assert sc.scene_of("a_1.mp4") is None


def test_split_scene():
    assert sc.split_scene("5-TakeA") == (5, "TakeA")
    assert sc.split_scene("5_") == (5, "")
    assert sc.split_scene("abc") == (None, "abc")


def test_natural_key_orders_numbers():
    assert sorted(["10_a", "2_a", "1_b"], key=sc.natural_key) == ["1_b", "2_a", "10_a"]
    assert sc.natural_key("A_1") == sc.natural_key("a_1")


def test_media_kinds():
    assert sc.is_media(Path("a.MP4")) and sc.is_video(Path("a.mov"))
    assert sc.is_media(Path("a.png")) and not sc.is_video(Path("a.png"))
    assert not sc.is_media(Path("ghi.txt"))


def test_scan_skips_dot_and_trash(tmp_path):
    (tmp_path / ".chonhinh_rac").mkdir()
    (tmp_path / ".chonhinh_rac" / "5_x.mp4").write_bytes(b"x")
    (tmp_path / ".an.png").write_bytes(b"x")
    (tmp_path / "ghi.txt").write_bytes(b"x")
    (tmp_path / "5_a.mp4").write_bytes(b"x")
    (tmp_path / "con").mkdir()
    (tmp_path / "con" / "6_b.png").write_bytes(b"x")
    assert sc.scan(tmp_path) == [tmp_path / "5_a.mp4"]
    got = sc.scan(tmp_path, recursive=True)
    assert tmp_path / "con" / "6_b.png" in got
    assert tmp_path / "5_a.mp4" in got
    assert len(got) == 2


def test_group_by_scene_merges_leading_zero():
    ps = [Path("01_a.mp4"), Path("1_b.mp4"), Path("2_c.mp4"), Path("x.png")]
    groups, rest = sc.group_by_scene(ps)
    assert groups == {1: [Path("01_a.mp4"), Path("1_b.mp4")], 2: [Path("2_c.mp4")]}
    assert rest == [Path("x.png")]


def test_script_and_missing():
    assert sc.parse_script("Mở đầu\n\n  Cảnh hai \n") == ["Mở đầu", "Cảnh hai"]
    assert sc.expected_scenes(2, 5, None) == 5
    assert sc.expected_scenes(2, 5, 8) == 8
    assert sc.expected_scenes(7, 5, None) == 7
    assert sc.missing_scenes({1, 3}, 4) == [2, 4]


def test_scan_recursive_deterministic_same_name(tmp_path):
    # cùng tên ở hai thư mục con: thứ tự theo tên thư mục cha, không phụ thuộc os.walk
    for d in ("B", "a"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "1_x.mp4").write_bytes(b"x")
    got = sc.scan(tmp_path, recursive=True)
    assert [p.parent.name for p in got] == ["a", "B"]


def test_huge_scene_numbers_are_capped():
    # tên kiểu ngày giờ (20231105_123456.jpg) cho "số cảnh" rất lớn: không dựng range tới số đó
    assert sc.SCENE_MAX == 9999
    assert sc.expected_scenes(3, 20231105, None) == sc.SCENE_MAX
    assert sc.expected_scenes(3, 2, 1733123456) == sc.SCENE_MAX
    assert len(sc.missing_scenes({1}, 1733123456)) == sc.SCENE_MAX - 1
