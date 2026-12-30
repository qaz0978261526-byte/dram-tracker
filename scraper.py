import requests
from bs4 import BeautifulSoup

URL = "https://www.dramexchange.com/"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
}

resp = requests.get(URL, headers=HEADERS, timeout=20)
resp.raise_for_status()
soup = BeautifulSoup(resp.text, "html.parser")

print("=== 檢查包含 DDR4 / DDR5 的表格列（唯讀模式，不修改 prices.json）===")
last_header = None
printed_header = None

for row in soup.find_all("tr"):
    # 略過外層排版用表格，避免重複印出
    if row.find("table"):
        continue
    cols = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th"])]
    if not cols:
        continue
    upper_text = " ".join(cols).upper()

    is_header = (
        ("ITEM" in upper_text or "SESSION" in upper_text or "AVERAGE" in upper_text or "AVG" in upper_text)
        and "DDR4" not in upper_text
        and "DDR5" not in upper_text
        and len(cols) >= 3
    )
    if is_header:
        last_header = cols
        continue

    if ("DDR5" in upper_text or "DDR4" in upper_text) and len(cols) >= 4:
        if last_header and last_header != printed_header:
            print("\n[表頭]", list(enumerate(last_header)))
            printed_header = last_header
        print("[資料]", list(enumerate(cols)))
