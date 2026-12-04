"""0.9.17: a value glued to its label or unit in a document is read like the spaced one."""

from app.services.answer_check import values


def keys(text: str, passage: bool = False) -> list[tuple[str, str]]:
    return [(v.kind, v.key) for v in values.extract(text, passage=passage)]


def test_a_phone_glued_to_its_label_is_read():
    assert ("phone", "302241022469") in keys("PINK ELEPHANT Pension (Tel0030-22410 22469). E", passage=True)
    assert ("phone", "2241027126") in keys("VICTORIA HOTEL, tel.2241 0 27126, fax 34474", passage=True)
    assert ("phone", "2241022741") in keys("Leontos Str.25 Tel.2241022741", passage=True)
    assert keys("Tel. 2241022741") == keys("Tel.2241022741")


def test_a_number_glued_to_its_unit_is_read():
    assert ("number", "3") in keys("il tutto a 3km dal centro di Faliraki", passage=True)
    assert keys("512GB") == keys("512 GB")


def test_words_and_hashes_are_left_alone():
    assert values.normalize("hotel5 tel:+39 02 1234") == "hotel5 tel:+39 02 1234"
    h = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
    assert keys(f"sha256 {h}") == [("hash", h)]
