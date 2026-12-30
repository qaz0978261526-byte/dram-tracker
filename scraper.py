import json
import os
import re
from datetime import datetime, timezone, timedelta
import requests
from bs4 import BeautifulSoup

DATA_FILE = "prices.json"
URL = "https://www.dramexchange.com/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
}


def fetch_spot_prices():
    """從 DRAMeXchange 首頁抓取 DDR5 16G 與 DDR4 16Gb 現貨均價"""
    resp = requests.get(URL, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    ddr5_spot = None
    ddr4_spot = None

    for row in soup.find_all("tr"):
        cols = [c.get_text(strip=True) for c in row.find_all(["td", "th"])]
        if len(cols) < 5:
            continue
        item_name = cols[0].upper()

        # 抓取 Session Average（通常是第 5 欄，若版面微調可檢查印出的 cols）
        def parse_price(col_list):
            for val in reversed(col_list[1:]):
                m = re.match(r"^\d+(\.\d+)?$", val)
                if m:
                    return float(val)
            return None

        if "DDR5 16G" in item_name and ddr5_spot is None:
            # 優先取第 5 欄均價，失敗則取最後一個純數字欄位
            try:
                ddr5_spot = float(cols[4])
            except (ValueError, IndexError):
                ddr5_spot = parse_price(cols)

        elif "DDR4 16GB" in item_name and "3200" in item_name and ddr4_spot is None:
            try:
                ddr4_spot = float(cols[4])
            except (ValueError, IndexError):
                ddr4_spot = parse_price(cols)

    return ddr5_spot, ddr4_spot


def send_alerts(message):
    """選配：支援 LINE Messaging API 與 Discord Webhook"""
    # 1. LINE Messaging API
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

    # 2. Discord Webhook
    discord_url = os.getenv("DISCORD_WEBHOOK_URL")
    if discord_url:
        requests.post(discord_url, json={"content": message}, timeout=10)


def main():
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        history = json.load(f)

    last = history[-1]
    ddr5_spot, ddr4_spot = fetch_spot_prices()

    if ddr5_spot is None and ddr4_spot is None:
        raise RuntimeError("無法解析 DRAMeXchange 報價，網站版面可能已變更。")

    # 若單一項目抓取失敗，沿用前一日數值避免圖表斷線
    ddr5_spot = ddr5_spot if ddr5_spot is not None else last["ddr5_spot"]
    ddr4_spot = ddr4_spot if ddr4_spot is not None else last["ddr4_spot"]

    # 合約價月底更新，平時自動沿用最新一筆
    ddr5_contract = last["ddr5_contract"]
    ddr4_contract = last["ddr4_contract"]

    tw_tz = timezone(timedelta(hours=8))
    today = datetime.now(tw_tz).strftime("%Y-%m-%d")

    new_entry = {
        "date": today,
        "ddr5_spot": round(ddr5_spot, 3),
        "ddr5_contract": ddr5_contract,
        "ddr4_spot": round(ddr4_spot, 3),
        "ddr4_contract": ddr4_contract,
    }

    # 若今天已有資料就覆蓋，否則新增
    if history[-1]["date"] == today:
        history[-1] = new_entry
    else:
        history.append(new_entry)

    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)

    print(f"更新成功：{new_entry}")

    # 檢查死亡交叉（現貨 < 合約）並發送通知
    alerts = []
    if new_entry["ddr5_spot"] < new_entry["ddr5_contract"]:
        diff = (new_entry["ddr5_spot"] - new_entry["ddr5_contract"]) / new_entry["ddr5_contract"] * 100
        alerts.append(f"⚠️ DDR5 16Gb 現貨跌破合約價（{new_entry['ddr5_spot']} vs {new_entry['ddr5_contract']}，{diff:.2f}%）")
    if new_entry["ddr4_spot"] < new_entry["ddr4_contract"]:
        diff = (new_entry["ddr4_spot"] - new_entry["ddr4_contract"]) / new_entry["ddr4_contract"] * 100
        alerts.append(f"⚠️ DDR4 16Gb 現貨跌破合約價（{new_entry['ddr4_spot']} vs {new_entry['ddr4_contract']}，{diff:.2f}%）")

    if alerts:
        msg = f"📊 DRAM 報價警報 ({today})\n" + "\n".join(alerts)
        send_alerts(msg)


if __name__ == "__main__":
    main()
