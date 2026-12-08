"""Update val.json price / fx / date from yfinance. Run on weekdays after the US close."""
import sys
import time

import requests
import yfinance as yf

from common import load, save
from snapshot import refresh


def last_close(ticker):
    h = yf.Ticker(ticker).history(period="5d")["Close"].dropna()
    if h.empty:
        raise SystemExit(f"no price data for {ticker}")
    return float(h.iloc[-1]), h.index[-1].strftime("%Y-%m-%d")


def stooq_close(ticker):
    r = requests.get(f"https://stooq.com/q/d/l/?s={ticker.lower()}.us&i=d", timeout=30)
    r.raise_for_status()
    day, *_, close, _volume = r.text.strip().splitlines()[-1].split(",")
    return float(close), day


def quote(ticker):
    """yfinance（重试一次）→ stooq；都失败返回 None。"""
    for source in (last_close, last_close, stooq_close):
        try:
            return source(ticker)
        except (Exception, SystemExit) as e:  # noqa: BLE001
            print(f"{source.__name__} failed for {ticker}: {e}")
            time.sleep(3)
    return None


def last_session():
    """最近一个已收盘的 XNYS 交易日；缺少 pandas_market_calendars 时返回 None。"""
    try:
        import pandas as pd
        import pandas_market_calendars as mcal
    except ImportError:
        return None
    now = pd.Timestamp.now(tz="UTC")
    s = mcal.get_calendar("XNYS").schedule((now - pd.Timedelta(days=15)).date(), now.date())
    return s[s["market_close"] <= now].index[-1].strftime("%Y-%m-%d")


def main_intc():
    cfg = load("intc", "config")
    val = load("intc", "val")
    px, mbly = quote(cfg["price_ticker"]), quote(cfg["mbly_ticker"])
    val["stale"] = not (px and 0 < px[0] < 1000)
    if not val["stale"]:
        val.update(price=round(px[0], 2), price_date=px[1])
        session = last_session()
        val["stale"] = bool(session and px[1] < session)  # 数据源落后于交易日历
    if mbly and 0 < mbly[0] < 1000:
        val["mbly_price"] = round(mbly[0], 2)
    val["shares_mn"] = load("intc", "fin")[-1]["shares_out"]
    save("intc", "val", val)
    print(val)


def main(company="pdd"):
    if company == "intc":
        return main_intc()
    cfg = load(company, "config")
    val = load(company, "val")
    price, day = last_close(cfg["price_ticker"])
    fx, _ = last_close(cfg["fx_ticker"])
    if not (0 < price < 10000 and 3 < fx < 12):
        raise SystemExit(f"implausible quote price={price} fx={fx}")
    snap = next(v for v in val if v["item"] == "snapshot")
    snap.update(price_usd=round(price, 2), price_date=day, fx=round(fx, 4))
    save(company, "val", val)
    refresh(company)
    print(f"{company}: {price:.2f} USD, fx {fx:.4f}, {day}")


if __name__ == "__main__":
    main(*sys.argv[1:])
