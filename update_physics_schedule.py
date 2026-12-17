import csv
import io
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

# Windows terminalinde Türkçe karakter bozulmasını () önler
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

DEFAULT_URL = "http://physics.fen.comu.edu.tr/ogrenci/haftalik-ders-programi-r6.html"
DAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

# Betik sayfada bulamazsa yedek olarak doğrudan kullanılacak linkler
FALLBACK_SHEET_URLS = [
    "https://docs.google.com/spreadsheets/d/e/2PACX-1vTmK9ZPB_HTRNiAF0cXTuJYuviRpH43qqnEGrPeNF1pjsgIQktZWdiZqa_--5a981q97XqrOSNhXMPQ/pubhtml?gid=2070577976&single=true",
    "https://docs.google.com/spreadsheets/d/e/2PACX-1vTmK9ZPB_HTRNiAF0cXTuJYuviRpH43qqnEGrPeNF1pjsgIQktZWdiZqa_--5a981q97XqrOSNhXMPQ/pubhtml?gid=910524141&single=true",
    "https://docs.google.com/spreadsheets/d/e/2PACX-1vTmK9ZPB_HTRNiAF0cXTuJYuviRpH43qqnEGrPeNF1pjsgIQktZWdiZqa_--5a981q97XqrOSNhXMPQ/pubhtml?gid=734314207&single=true",
]


def fetch_text(url: str, timeout: int = 20) -> str:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }
    resp = requests.get(url, headers=headers, timeout=timeout)
    resp.raise_for_status()
    resp.encoding = "utf-8"
    return resp.text


def clean_cell(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def to_csv_url(pubhtml_url: str) -> str:
    """Google Sheets pubhtml linkini doğrudan CSV indirme linkine çevirir."""
    parsed = urlparse(pubhtml_url)
    path = parsed.path.replace("/pubhtml", "/pub")
    qs = parse_qs(parsed.query)
    qs["output"] = ["csv"]
    new_query = urlencode(qs, doseq=True)
    return urlunparse(parsed._replace(path=path, query=new_query))


def find_google_sheet_links(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    links: list[str] = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if "docs.google.com/spreadsheets" in href and href not in links:
            links.append(href)
    return links


def parse_csv_schedule(csv_text: str) -> list[dict[str, str]]:
    """CSV tablosundan gün, saat, ders ve derslik bilgilerini çıkarır."""
    reader = list(csv.reader(io.StringIO(csv_text)))
    if not reader:
        return []

    entries: list[dict[str, str]] = []
    current_day = ""

    # İlk olarak sütun başlıklarında gün adı var mı bak (Yatay tablo)
    header_idx = -1
    day_cols: dict[int, str] = {}
    for i, row in enumerate(reader[:10]):
        found = {}
        for col_idx, cell in enumerate(row):
            c = clean_cell(cell).lower()
            for day in DAYS:
                if day.lower() in c:
                    found[col_idx] = day
        if len(found) >= 3:
            header_idx = i
            day_cols = found
            break

    if header_idx != -1 and day_cols:
        for row in reader[header_idx + 1 :]:
            if not row:
                continue
            time_slot = clean_cell(row[0]) if len(row) > 0 else ""
            if not time_slot:
                continue
            for col_idx, day_name in day_cols.items():
                if col_idx < len(row):
                    course_raw = clean_cell(row[col_idx])
                    if course_raw and course_raw != "-":
                        entries.append(
                            {
                                "day": day_name,
                                "time": time_slot,
                                "course": course_raw,
                                "room": "-",
                            }
                        )
        return entries

    # Dikey tablo yapısı (Gün solda, saat ve ders sağda)
    for row in reader:
        cleaned = [clean_cell(c) for c in row]
        if not any(cleaned):
            continue

        row_day = next((d for c in cleaned[:2] for d in DAYS if d.lower() in c.lower()), None)
        if row_day:
            current_day = row_day

        if not current_day:
            continue

        # Saat formatı (örn: 08:30 - 09:15 veya 09.00) içeren hücreyi bul
        time_idx = next(
            (idx for idx, c in enumerate(cleaned) if re.search(r"\d{1,2}[:.]\d{2}", c)),
            -1,
        )
        if time_idx != -1:
            time_val = cleaned[time_idx]
            rest = [c for idx, c in enumerate(cleaned) if idx > time_idx and c]
            if rest:
                entries.append(
                    {
                        "day": current_day,
                        "time": time_val,
                        "course": rest[0],
                        "room": rest[1] if len(rest) > 1 else "-",
                    }
                )

    return entries


def update_site_data(json_path: Path, entries: list[dict[str, str]], source_url: str) -> None:
    if not json_path.exists():
        raise FileNotFoundError(f"{json_path} bulunamadı.")

    with json_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    departments = data.setdefault("departments", [])
    target = next((d for d in departments if d.get("name") == "Fizik"), None)
    if target is None:
        target = {"name": "Fizik", "timetable": [], "note": ""}
        departments.append(target)

    target["timetable"] = entries
    now_str = datetime.now().strftime("%d.%m.%Y %H:%M")
    target["note"] = f"Kaynak: ÇOMÜ Fizik Google Sheets (Son güncelleme: {now_str})"
    target["timetable_url"] = source_url

    data["updated_at"] = datetime.now().isoformat(timespec="seconds")

    with json_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def main() -> None:
    try:
        html = fetch_text(DEFAULT_URL)
        sheet_links = find_google_sheet_links(html)
    except Exception as exc:
        print(f"Ana sayfa okunamadı ({exc}), kayıtlı Google Sheets linkleri kullanılacak.")
        sheet_links = []

    if not sheet_links:
        sheet_links = FALLBACK_SHEET_URLS

    all_entries: list[dict[str, str]] = []
    for link in sheet_links:
        csv_url = to_csv_url(link)
        print(f"Okunuyor: {csv_url}")
        try:
            csv_text = fetch_text(csv_url)
            parsed = parse_csv_schedule(csv_text)
            print(f"  -> {len(parsed)} ders satırı bulundu.")
            all_entries.extend(parsed)
        except Exception as exc:
            print(f"  -> Hata: {exc}")

    update_site_data(Path("site_data.json"), all_entries, sheet_links[0])
    print(f"\nİşlem tamamlandı! Toplam eklenen ders kaydı: {len(all_entries)}")


if __name__ == "__main__":
    main()
