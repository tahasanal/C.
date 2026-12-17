import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

DEFAULT_URL = "http://physics.fen.comu.edu.tr/ogrenci/haftalik-ders-programi-r6.html"
DAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


def fetch_html(url: str, timeout: int = 20) -> str:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }
    resp = requests.get(url, headers=headers, timeout=timeout)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"
    return resp.text


def clean_cell(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def parse_html_tables(html: str) -> list[dict[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    entries: list[dict[str, str]] = []

    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if not rows:
            continue

        # Yatay veya dikey gün başlıklarını kontrol et
        header_cells = [clean_cell(c.get_text()) for c in rows[0].find_all(["th", "td"])]
        matched_day_cols = {
            idx: day
            for idx, cell in enumerate(header_cells)
            for day in DAYS
            if day.lower() in cell.lower()
        }

        if matched_day_cols:
            # Sütunlar gün, satırlar saat dilimi ise
            for row in rows[1:]:
                cells = [clean_cell(c.get_text()) for c in row.find_all(["th", "td"])]
                if not cells:
                    continue
                time_slot = cells[0] if cells else ""
                for col_idx, day_name in matched_day_cols.items():
                    if col_idx < len(cells) and cells[col_idx]:
                        entries.append(
                            {
                                "day": day_name,
                                "time": time_slot,
                                "course": cells[col_idx],
                                "room": "-",
                            }
                        )
        else:
            # Satırlar doğrudan [Gün, Saat, Ders, Derslik] veya benzeri ise
            for row in rows:
                cells = [clean_cell(c.get_text()) for c in row.find_all(["th", "td"])]
                if len(cells) >= 3:
                    day_val = next((d for d in DAYS if d.lower() in cells[0].lower()), cells[0])
                    entries.append(
                        {
                            "day": day_val,
                            "time": cells[1] if len(cells) > 1 else "-",
                            "course": cells[2] if len(cells) > 2 else "-",
                            "room": cells[3] if len(cells) > 3 else "-",
                        }
                    )

    return entries


def find_schedule_files(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    links: list[str] = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        label = clean_cell(a.get_text()).lower()
        full_url = urljoin(base_url, href)
        if re.search(r"\.(pdf|xlsx?|docx?)(\?.*)?$", href, re.IGNORECASE) or any(
            k in label for k in ["ders programı", "ders programi", "haftalık", "haftalik"]
        ):
            if full_url not in links:
                links.append(full_url)
    return links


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
    if entries:
        target["note"] = f"Kaynak: {source_url} (Son güncelleme: {now_str})"
    else:
        target["note"] = (
            f"Sayfada doğrudan HTML tablo bulunamadı; bağlantıları kontrol edin "
            f"({source_url} — {now_str})."
        )

    data["updated_at"] = datetime.now().isoformat(timespec="seconds")

    with json_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def main() -> None:
    parser = argparse.ArgumentParser(description="ÇOMÜ Fizik ders programını site_data.json dosyasına aktarır.")
    parser.add_argument("--url", default=DEFAULT_URL, help="Hedef sayfa URL'si")
    parser.add_argument("--json", default="site_data.json", help="Güncellenecek JSON dosyası")
    args = parser.parse_args()

    html = fetch_html(args.url)
    entries = parse_html_tables(html)
    file_links = find_schedule_files(html, args.url)

    update_site_data(Path(args.json), entries, args.url)

    print(f"İşlem tamamlandı. Eklenen ders kaydı sayısı: {len(entries)}")
    if file_links:
        print("Sayfada bulunan dosya/program bağlantıları:")
        for link in file_links:
            print(f"  - {link}")


if __name__ == "__main__":
    main()