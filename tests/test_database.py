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
