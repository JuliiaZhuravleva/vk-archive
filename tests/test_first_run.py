"""Первый запуск на чистом клоне и разбор страниц диалога."""
import json

import analyze_participation
import db_import
import pytest
import search


def attachment(kind: str, url: str = "") -> str:
    link = f"<a class='attachment__link' href='{url}'>{url}</a>" if url else ""
    return (f'<div class="attachment"><div class="attachment__description">{kind}</div>'
            f"{link}</div>")


def message(mid: int, *attachments: str, sender: str = "Вы", text: str = "") -> str:
    kludges = f'<div class="kludges">{"".join(attachments)}</div>' if attachments else ""
    return (f'<div class="message" data-id="{mid}"><div class="message__header">{sender}, '
            f"10 мая 2016 в 21:03:04</div><div>{text}{kludges}</div></div>")


# ---------- тип диалога ----------

@pytest.mark.parametrize("peer_id, kind", [
    (2000000001, "chat"),
    (2000001000, "chat"),          # тысячная беседа: на «2000000» не начинается
    (20000001, "user"),            # пользователь: на «2000000» начинается
    (123456789, "user"),
    (-160655342, "community"),
])
def test_dialog_kind(peer_id, kind):
    assert analyze_participation.dialog_kind(peer_id) == kind


# ---------- вложения ----------

def test_every_track_of_a_message_is_kept():
    page = message(1, *[attachment("Аудиозапись")] * 3)
    _, atts = db_import.page_rows(5, page, "messages0.html", set())
    assert [a[2] for a in atts] == ["Аудиозапись"] * 3


def test_message_repeated_on_the_next_page_is_skipped_whole():
    track, photo = attachment("Аудиозапись"), attachment("Фотография", "https://e.com/1.jpg")
    seen = set()
    first, first_atts = db_import.page_rows(
        5, message(1, track, photo) + message(2, text="привет"), "messages0.html", seen)
    second, second_atts = db_import.page_rows(
        5, message(2, text="привет") + message(3, photo), "messages50.html", seen)
    assert [m[1] for m in first + second] == [1, 2, 3]
    assert [a[1] for a in first_atts + second_atts] == [1, 1, 3]


def test_page_rows_reads_the_message():
    (row,), _ = db_import.page_rows(
        5, message(7, sender="Аня &#127800;", text="как дела"), "messages0.html", set())
    peer, mid, sent_at, sender, is_own, text, page_file = row
    assert (peer, mid, sender, is_own, text, page_file) == (
        5, 7, "Аня 🌸", False, "как дела", "messages0.html")
    assert sent_at.year == 2016


# ---------- первый запуск ----------

def test_participation_creates_its_folder(monkeypatch, tmp_path):
    raw = tmp_path / "raw"
    (raw / "2000001000").mkdir(parents=True)
    (raw / "index-messages.html").write_text(
        '<a href="2000001000/messages0.html">Беседа</a>', encoding="cp1251")
    (raw / "2000001000" / "messages0.html").write_text(message(1), encoding="cp1251")
    out = tmp_path / "processed" / "participation.json"
    monkeypatch.setattr(analyze_participation, "RAW", raw)
    monkeypatch.setattr(analyze_participation, "OUT", out)
    analyze_participation.main()
    dialog = json.loads(out.read_text(encoding="utf-8"))["2000001000"]
    assert (dialog["name"], dialog["kind"], dialog["mine"]) == ("Беседа", "chat", 1)


def test_import_names_the_missing_step(monkeypatch, tmp_path):
    monkeypatch.setattr(db_import, "PROC", tmp_path)
    with pytest.raises(SystemExit, match="analyze_participation"):
        db_import.stage_dialogs(conn=None)


# ---------- поиск до нарезки чанков ----------

class FakeConn:
    def __init__(self, has_chunks):
        self.has_chunks = has_chunks

    def execute(self, _sql):
        return self

    def fetchone(self):
        return (self.has_chunks,)


def test_search_explains_an_empty_index():
    assert "build_chunks.py" in search.no_chunks_hint(FakeConn(False))
    assert search.no_chunks_hint(FakeConn(True)) == ""
