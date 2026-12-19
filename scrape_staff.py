import csv
import json
import sys
from datetime import datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

URL = "https://physics.fen.comu.edu.tr/personel/akademik-personel-r2.html"
DIR = Path(__file__).parent
CSV_PATH = DIR / "akademik_personel.csv"
JSON_PATH = DIR / "site_data.json"

# 3B haritadaki 27 akademik oda kodu (A-101..A-109, A-201..A-209, A-301..A-309)
HARITA_ODALARI = [f"A-{kat * 100 + no}" for kat in (1, 2, 3) for no in range(1, 10)]


def cek_personel() -> list[dict[str, str]]:
    r = requests.get(URL, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    r.encoding = "utf-8"

    soup = BeautifulSoup(r.text, "html.parser")
    kayitlar = []

    for tr in soup.select("table tr")[2:]:
        tds = tr.find_all("td")
        if len(tds) < 7:
            continue

        # <i class="fa fa-at"></i> etiketini "@" işaretine çevir
        for icon in tds[6].select("i.fa-at"):
            icon.replace_with("@")

        email = "".join(tds[6].get_text().split())
        ad = tds[1].get_text(" ", strip=True)
        if not ad or "@" not in email:
            continue

        kayitlar.append({
            "harita_oda": HARITA_ODALARI[len(kayitlar)] if len(kayitlar) < len(HARITA_ODALARI) else "",
            "unvan": tds[0].get_text(" ", strip=True),
            "ad": ad,
            "gorev": tds[2].get_text(" ", strip=True),
            "anabilim": tds[3].get_text(" ", strip=True),
            "tel": tds[4].get_text(" ", strip=True),
            "gercek_oda": tds[5].get_text(" ", strip=True),
            "email": email,
        })

    return kayitlar


def main() -> None:
    kayitlar = cek_personel()
    alanlar = ["harita_oda", "unvan", "ad", "gorev", "anabilim", "tel", "gercek_oda", "email"]

    # 1) Önce CSV olarak kaydet (Excel'de Türkçe karakterler düzgün açılsın diye utf-8-sig)
    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=alanlar)
        writer.writeheader()
        writer.writerows(kayitlar)

    # 2) CSV'den okuyup site_data.json içine yaz
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        csv_verisi = list(csv.DictReader(f))

    data = json.loads(JSON_PATH.read_text(encoding="utf-8")) if JSON_PATH.exists() else {}
    data["academic_staff"] = csv_verisi
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    JSON_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Tamamlandı! {len(csv_verisi)} kişi önce {CSV_PATH.name}, sonra {JSON_PATH.name} içine kaydedildi.")


if __name__ == "__main__":
    main()
