"""Ürün sayma mantığının birim testleri (model yüklenmeden, hazır kutularla)."""
from akilli_pos.vision.detector import CountSmoother, Detection, count, iou, select


def D(label, conf, *box):
    return Detection(label, conf, box)


def test_iou():
    assert iou((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0
    assert iou((0, 0, 10, 10), (20, 20, 30, 30)) == 0.0
    assert abs(iou((0, 0, 10, 10), (5, 0, 15, 10)) - 1 / 3) < 1e-9


def test_counts_each_product_separately():
    dets = [D("elma", .9, 0, 0, 10, 10), D("elma", .8, 20, 0, 30, 10), D("elma", .7, 40, 0, 50, 10),
            D("muz", .6, 60, 0, 90, 10)]
    assert count(select(dets)) == {"elma": 3, "muz": 1}


def test_low_confidence_not_counted():
    assert count(select([D("elma", .9, 0, 0, 10, 10), D("elma", .05, 20, 0, 30, 10)])) == {"elma": 1}


def test_same_object_counted_once():
    """Aynı nesneye hem elma hem portakal denirse güveni yüksek olan sayılır."""
    dets = [D("portakal", .4, 1, 0, 11, 10), D("elma", .8, 0, 0, 10, 10)]
    assert count(select(dets)) == {"elma": 1}


def test_touching_objects_counted_separately():
    dets = [D("elma", .9, 0, 0, 10, 10), D("elma", .8, 8, 0, 18, 10)]
    assert count(select(dets)) == {"elma": 2}


def test_group_box_not_counted():
    """Kâsedeki üç portakalı birlikte çevreleyen kutu dördüncü portakal sayılmaz."""
    dets = [D("portakal", .9, 0, 0, 100, 100), D("portakal", .8, 5, 5, 40, 40), D("portakal", .7, 50, 5, 90, 40),
            D("portakal", .6, 30, 50, 70, 95)]
    assert count(select(dets)) == {"portakal": 3}


def test_empty_image():
    assert count(select([])) == {}


def test_camera_count_ignores_single_frame_jump():
    s = CountSmoother(window=5)
    for n in (3, 3, 4, 3):
        out = s.add({"elma": n})
    assert out == {"elma": 3}


def test_camera_count_follows_real_change():
    s = CountSmoother(window=5)
    for n in (2, 2, 2, 5, 5, 5):
        out = s.add({"elma": n} if n else {})
    assert out == {"elma": 5}
    for _ in range(3):
        out = s.add({})
    assert out == {}
