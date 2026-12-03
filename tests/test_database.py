import threading

from app.database import MAX_EMAILS_STORED, JsonDB
from tests.conftest import make_emails


def test_add_emails_dedup_and_sort(data_dir):
    db = JsonDB(data_dir / "data.json")
    acc = db.add_account("gmail", "a@gmail.com")
    assert db.add_emails(make_emails(acc["id"], 3)) == 3
    assert db.add_emails(make_emails(acc["id"], 3)) == 0  # duplicados ignorados
    dates = [e["date"] for e in db.emails()]
    assert dates == sorted(dates, reverse=True)
    assert all(e["category"] is None for e in db.emails())


def test_trim_to_max(data_dir):
    db = JsonDB(data_dir / "data.json")
    acc = db.add_account("gmail", "a@gmail.com")
    db.add_emails(make_emails(acc["id"], MAX_EMAILS_STORED + 10))
    assert len(db.emails()) == MAX_EMAILS_STORED


def test_concurrent_reads_never_see_empty_inbox(data_dir):
    """Antes, ordenar la lista "en el sitio" hacía que la interfaz la viera vacía."""
    db = JsonDB(data_dir / "data.json")
    acc = db.add_account("gmail", "a@gmail.com")
    db.add_emails(make_emails(acc["id"], 2000))
    seen, stop = [], threading.Event()

    def reader():
        while not stop.is_set():
            seen.append(len(db.emails()))
            db.stats()
            db.ai_usage_summary()

    t = threading.Thread(target=reader)
    t.start()
    for k in range(20):
        db.add_emails(make_emails(acc["id"], 10, start=10_000 + k * 10))
        db.add_ai_usage("claude-haiku-5-5", 100, 10, 1, 0.0001)
    stop.set()
    t.join()
    assert seen and min(seen) >= 2000


def test_adding_emails_never_mutates_the_list_others_may_be_reading(data_dir):
    """Determinista: la lista anterior no se ordena ni se recorta "en el sitio" (otro hilo podría estar leyéndola)."""
    db = JsonDB(data_dir / "data.json")
    acc = db.add_account("gmail", "a@gmail.com")
    db.add_emails(make_emails(acc["id"], MAX_EMAILS_STORED))
    before = db.data["emails"]
    snapshot = list(before)
    db.add_emails(make_emails(acc["id"], 5, start=50_000))
    assert before == snapshot  # el objeto viejo quedó intacto
    assert db.data["emails"] is not before


def test_emails_returns_copies(data_dir):
    db = JsonDB(data_dir / "data.json")
    acc = db.add_account("gmail", "a@gmail.com")
    db.add_emails(make_emails(acc["id"], 1))
    db.emails()[0]["category"] = "importante"
    assert db.emails()[0]["category"] is None


def test_corrupt_file_is_backed_up(data_dir):
    path = data_dir / "data.json"
    path.write_text("{ esto no es json", encoding="utf-8")
    db = JsonDB(path)
    assert db.accounts() == []
    assert list(data_dir.glob("data.corrupto-*.json"))


def test_usage_averages_ignore_local_models(data_dir):
    db = JsonDB(data_dir / "data.json")
    db.add_ai_usage("claude-haiku-5-5", 1500, 150, 1, 0.0002)
    db.add_ai_usage("ollama:llama3.2:3b", 99999, 9999, 1, 0.0)
    u = db.ai_usage_summary()
    assert u["avg_in_per_email"] == 1500
    assert u["avg_out_per_email"] == 150


def test_learned_rules_and_forget(data_dir):
    db = JsonDB(data_dir / "data.json")
    addr = db.learn_correction({"from": "Tienda <promo@tienda.com>", "subject": "Oferta"}, "no_importante")
    assert addr == "promo@tienda.com"
    assert db.sender_rules() == {"promo@tienda.com": "no_importante"}
    db.learn_correction({"from": "Tienda <promo@tienda.com>", "subject": "Oferta"}, "importante")
    assert db.learned_rules()[0]["count"] == 2
    assert len(db.learned_examples()) == 1  # el mismo correo no se duplica
    db.forget_rule("promo@tienda.com")
    assert db.sender_rules() == {} and db.learned_examples() == []


def test_digests_are_capped(data_dir):
    db = JsonDB(data_dir / "data.json")
    for i in range(db.MAX_DIGESTS + 5):
        db.add_digest({"date": f"d{i}"})
    assert len(db.digests()) == db.MAX_DIGESTS
    assert db.digests()[0]["date"] == f"d{db.MAX_DIGESTS + 4}"


def test_closed_db_does_not_write(data_dir):
    path = data_dir / "data.json"
    db = JsonDB(path)
    db.close()
    path.unlink()
    db.set_setting("theme", "light")
    assert not path.exists()


# ---------------------------------------------------------------- guardado diferido
def test_many_changes_are_coalesced_into_few_writes(data_dir):
    """Una ráfaga de cambios no debe reescribir el archivo una vez por cambio (eso congelaba la ventana)."""
    import time

    db = JsonDB(data_dir / "data.json")
    writes = []
    original = db._write_text
    db._write_text = lambda text: (writes.append(len(text)), original(text))
    for i in range(200):
        db.set_setting("theme", f"t{i}")
    t = time.perf_counter()
    db.learn_correction({"from": "a@b.com", "subject": "x"}, "importante")
    assert time.perf_counter() - t < 0.05  # el cambio no espera al disco
    time.sleep(db.SAVE_DELAY * 3)
    assert 1 <= len(writes) <= 3
    assert JsonDB(data_dir / "data.json").settings["theme"] == "t199"  # quedó guardado


def test_flush_writes_immediately_and_file_is_valid(data_dir):
    import json

    path = data_dir / "data.json"
    db = JsonDB(path)
    db.add_account("gmail", "a@gmail.com")
    db.flush()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["accounts"][0]["email"] == "a@gmail.com"
    assert "\n" not in path.read_text(encoding="utf-8").strip()  # formato compacto


def test_close_waits_and_never_writes_again(data_dir):
    import time

    path = data_dir / "data.json"
    db = JsonDB(path)
    db.set_setting("theme", "light")
    db.close()
    path.unlink()
    time.sleep(db.SAVE_DELAY * 2)
    db.set_setting("theme", "dark")
    db.flush()
    assert not path.exists()


# ---------------------------------------------------------------- texto de los correos aparte
def test_bodies_live_outside_data_json(data_dir):
    import json

    db = JsonDB(data_dir / "data.json")
    acc = db.add_account("gmail", "a@gmail.com")
    db.add_emails(make_emails(acc["id"], 3, body="TEXTO-LARGO " * 500))
    db.flush()
    main = (data_dir / "data.json").read_text(encoding="utf-8")
    assert "TEXTO-LARGO" not in main  # data.json queda liviano
    assert len((data_dir / "cuerpos.jsonl").read_text(encoding="utf-8").splitlines()) == 3
    again = JsonDB(data_dir / "data.json")
    assert all(e["body"].startswith("TEXTO-LARGO") for e in again.emails())
    assert json.loads(main)["emails"][0].get("body") is None


def test_old_format_is_migrated(data_dir):
    import json

    old = {"version": 1, "accounts": [], "settings": {},
           "emails": [{"key": "a:1", "account_id": "a", "uid": "1", "from": "x", "subject": "s",
                       "date": "2026-12-01T10:00:00", "body": "cuerpo antiguo", "category": "importante"}]}
    (data_dir / "data.json").write_text(json.dumps(old), encoding="utf-8")
    db = JsonDB(data_dir / "data.json")
    assert db.emails()[0]["body"] == "cuerpo antiguo"
    db.flush()
    assert "cuerpo antiguo" not in (data_dir / "data.json").read_text(encoding="utf-8")
    assert JsonDB(data_dir / "data.json").emails()[0]["body"] == "cuerpo antiguo"


def test_truncated_last_line_is_ignored(data_dir):
    db = JsonDB(data_dir / "data.json")
    acc = db.add_account("gmail", "a@gmail.com")
    db.add_emails(make_emails(acc["id"], 2))
    db.flush()
    with open(data_dir / "cuerpos.jsonl", "a", encoding="utf-8") as f:
        f.write('{"k": "roto", "b": "a medi')  # el PC se apagó escribiendo
    again = JsonDB(data_dir / "data.json")
    assert len(again.emails()) == 2 and all(e["body"] == "texto de prueba" for e in again.emails())


def test_removed_account_text_is_compacted_away(data_dir):
    db = JsonDB(data_dir / "data.json")
    a = db.add_account("gmail", "a@gmail.com")
    b = db.add_account("gmail", "b@gmail.com")
    db.add_emails(make_emails(a["id"], 2, body="SECRETO-A"))
    db.add_emails(make_emails(b["id"], 2, start=100, body="texto-b"))
    db.flush()
    db.remove_account(a["id"])
    db.flush()
    text = (data_dir / "cuerpos.jsonl").read_text(encoding="utf-8")
    assert "SECRETO-A" not in text and text.count("texto-b") == 2
