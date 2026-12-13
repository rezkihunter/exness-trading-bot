#!/usr/bin/env python3
import argparse, os, signal, time, uuid
from dotenv import load_dotenv
from bot import ExnessClient, load_private_key
from strategy import ema_crossover

RUN = True
def _stop(*_): 
    global RUN; RUN = False

signal.signal(signal.SIGINT, _stop)
signal.signal(signal.SIGTERM, _stop)


def has_open_position(snapshot: dict, instrument: str) -> bool:
    # best-effort: snapshot shape may vary; look for common keys
    positions = snapshot.get("positions") or snapshot.get("open_positions") or []
    for p in positions:
        inst = p.get("instrument") or p.get("symbol")
        if inst == instrument:
            vol = float(p.get("volume", p.get("lots", 0)) or 0)
            if vol > 0:
                return True
    return False


def extract_closes(candles: list[dict]) -> list[float]:
    out = []
    for c in candles:
        v = c.get("close") or c.get("c") or c.get("close_price")
        if v is None:
            # some APIs nest bid/ask
            for k in ("bid", "ask"):
                if isinstance(c.get(k), dict) and c[k].get("close") is not None:
                    v = c[k]["close"]; break
        if v is not None:
            out.append(float(v))
    return out


def main():
    load_dotenv()
    p = argparse.ArgumentParser(description="Exness Trading API auto-bot (EMA crossover)")
    p.add_argument("--check", action="store_true", help="cek koneksi & akun lalu keluar")
    p.add_argument("--once", action="store_true", help="evaluasi 1x lalu keluar")
    p.add_argument("--instrument", default=os.getenv("SYMBOL", "EURUSD"))
    p.add_argument("--timeframe", default=os.getenv("TIMEFRAME", "M1"))
    p.add_argument("--volume", default=os.getenv("VOLUME", "0.01"))
    p.add_argument("--fast", type=int, default=int(os.getenv("EMA_FAST", "9")))
    p.add_argument("--slow", type=int, default=int(os.getenv("EMA_SLOW", "21")))
    p.add_argument("--poll", type=int, default=int(os.getenv("POLL_SECONDS", "30")))
    args = p.parse_args()

    missing = [k for k in ("EXNESS_API_KEY","EXNESS_PRIVATE_KEY","EXNESS_ACCOUNT_ID","EXNESS_GATEWAY_HOST") if not os.getenv(k)]
    if missing:
        raise SystemExit(f"Missing env: {', '.join(missing)}. Isi .env dari .env.example")

    c = ExnessClient(
        api_key=os.environ["EXNESS_API_KEY"],
        private_key=load_private_key(os.environ["EXNESS_PRIVATE_KEY"]),
        account_id=str(os.environ["EXNESS_ACCOUNT_ID"]),
        gateway_host=os.environ["EXNESS_GATEWAY_HOST"],
    )
    dry = os.getenv("DRY_RUN", "1") == "1"
    ap = c.discover_access_point()
    print("access_point:", ap)
    acct = c.get_account(ap)
    print("account:", {k: acct.get(k) for k in ("account_id","currency","leverage","margin_call_level","stop_out_level") if k in acct})
    if args.check:
        return

    last_sig = "hold"
    while RUN:
        try:
            candles = c.get_candles(ap, args.instrument, args.timeframe, count=max(args.slow + 5, 60), price_type="bid")
            closes = extract_closes(candles)
            sig = ema_crossover(closes, args.fast, args.slow)
            print(time.strftime("%H:%M:%S"), args.instrument, args.timeframe, "close=", closes[-1] if closes else None, "signal=", sig.action, sig.reason)

            snap = c.get_snapshot(ap)
            opened = has_open_position(snap, args.instrument)

            # act only on fresh cross and when no open position (simple 1-position bot)
            if sig.action in ("buy","sell") and sig.action != last_sig and not opened:
                idem = f"bot-{args.instrument}-{int(time.time())}-{uuid.uuid4().hex[:6]}"
                payload = {"instrument": args.instrument, "side": sig.action, "volume": str(args.volume), "idempotency_key": idem}
                if dry:
                    print("DRY_RUN=1 skip order:", payload)
                else:
                    ack = c.open_position(ap, args.instrument, sig.action, str(args.volume), idempotency_key=idem)
                    print("ACK:", ack)
                    print("NOTE: hasil final async via Server Events / operation status.")
                last_sig = sig.action
            elif opened:
                print("posisi sudah terbuka, skip entry baru")

            if args.once:
                break
        except Exception as e:
            print("ERROR:", e)
        for _ in range(args.poll):
            if not RUN or args.once: break
            time.sleep(1)

    print("stopped")


if __name__ == "__main__":
    main()
