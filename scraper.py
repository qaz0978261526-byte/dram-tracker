import json
import os
import re
from datetime import datetime, timezone, timedelta
import requests
from bs4 import BeautifulSoup

DATA_FILE = "prices.json"
URL = "https://www.dramexchange.com/"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
}

TARGETS = {
    "ddr5 16gb (2gx8) 4800/5600": "ddr5_spot",
    "ddr5 16gb (2gx8) ett": "ddr5_ett",
    "ddr4 16gb (2gx8) 3200": "ddr4_spot",
    "ddr4 16gb (2gx8) ett": "ddr4_ett",
}


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def parse_number(text: str):
    cleaned = text.replace(",", "").strip()
    if re.match(r"^\d+(\.\d+)?$", cleaned):
        return float(cleaned)
    return None


def fetch_spot_prices() -> dict:
    """動態尋找 Session Average 欄位，精確抓取 DDR5 / DDR4 16Gb 現貨與 eTT 均價"""
    resp = requests.get(URL, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    results = {}
    avg_idx = None

    for row in soup.find_all("tr"):
        # 略過包含子表格的外層排版列，避免誤抓
        if row.find("table"):
            continue
        cols = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th"])]
        if len(cols) < 4:
            continue

        norm_cols = [normalize(c) for c in cols]

        # 偵測表頭並動態記錄 Session Average 的欄位索引
        found_avg = next(
            (i for i, h in enumerate(norm_cols) if "session average" in h), None
        )
        if found_avg is not None and norm_cols[0] not in TARGETS:
            avg_idx = found_avg
            continue

        if avg_idx is None or len(cols) <= avg_idx:
            continue

        item_key = TARGETS.get(norm_cols[0])
        if item_key and item_key not in results:
            val = parse_number(cols[avg_idx])
            if val is not None:
                results[item_key] = val

    return results


def send_alerts(message: str):
    line_token = os.getenv("LINE_CHANNEL_ACCESS_TOKEN")
    line_uid = os.getenv("LINE_USER_ID")
    if line_token and line_uid:
        requests.post(
            "https://api.line.me/v2/bot/message/push",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {line_token}",
            },
            json={"to": line_uid, "messages": [{"type": "text", "text": message}]},
            timeout=10,
        )

    discord_url = os.getenv("DISCORD_WEBHOOK_URL")
    if discord_url:
        requests.post(discord_url, json={"content": message}, timeout=10)


def main():
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        history = json.load(f)

    last = history[-1] if history else {}
    fetched = fetch_spot_prices()

    if not fetched:
        raise RuntimeError("無法在 DRAMeXchange 找到符合的報價列，請檢查網頁結構。")

    print(f"本次實抓結果：{fetched}")

    tw_tz = timezone(timedelta(hours=8))
    today = datetime.now(tw_tz).strftime("%Y-%m-%d")

    def pick(key):
        val = fetched.get(key)
        return round(val, 3) if val is not None else last.get(key)

    new_entry = {
        "date": today,
        "ddr5_spot": pick("ddr5_spot"),
        "ddr5_ett": pick("ddr5_ett"),
        "ddr5_contract": last.get("ddr5_contract"),
        "ddr4_spot": pick("ddr4_spot"),
        "ddr4_ett": pick("ddr4_ett"),
        "ddr4_contract": last.get("ddr4_contract"),
    }

    if history and history[-1]["date"] == today:
        history[-1] = new_entry
    else:
        history.append(new_entry)

    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)

    print(f"更新成功：{new_entry}")

    # 只有在手動填入了合約價（非 null）時，才檢查死亡交叉並推播
    alerts = []
    for label, spot_k, contract_k in [
        ("DDR5 16Gb (4800/5600)", "ddr5_spot", "ddr5_contract"),
        ("DDR4 16Gb (3200)", "ddr4_spot", "ddr4_contract"),
    ]:
        spot = new_entry.get(spot_k)
        contract = new_entry.get(contract_k)
        if spot is not None and contract is not None and spot < contract:
            diff = (spot - contract) / contract * 100
            alerts.append(
                f"⚠️ {label} 現貨跌破合約價（{spot} vs {contract}，{diff:.2f}%）"
            )

    if alerts:
        msg = f"📊 DRAM 報價警報 ({today})\n" + "\n".join(alerts)
        send_alerts(msg)


if __name__ == "__main__":
    main()
