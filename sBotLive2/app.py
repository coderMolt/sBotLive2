from __future__ import annotations

from flask import Flask, jsonify, request, render_template

from core.state import TOKENS_META, TOKENS_RT, SOL_USD, SELL_LOG, SESSION_STATE, LIVE_STATE
from core.utils import now_iso
from core.logger import log
from core.config import DASHBOARD_HOST, DASHBOARD_PORT, RPC_URL
from ingest.pumpportal import pumpportal_hub
from ingest.logs_ws import logs_hub
from ingest.poller import poll_hub
from ingest.price_feeds import raydium_price_poller, jupiter_price_poller, sol_usd_refresher
from services.scheduler import ensure_loop, spawn
from services.analytics import broker_perf, broker_summary, token_indicators
from services.broker import BROKER
from services.cleanup import background_cleanup_task
from services.enrichment import enrichment_loop
from services.dexscreener import dexscreener_enrichment_loop
from services.wallet import (
    connect_wallet_readonly, connect_wallet_full, disconnect_wallet,
    wallet_status, wallet_balance_loop, WALLET_STATE, can_trade, generate_wallet
)
from strategy.sniper import LIVE_MODE
from strategy.auto_buy import AUTO_CFG, _BOUGHT_TIMES
from strategy.exits import EXIT_CFG
from strategy.engine import strategy_tick_loop
from strategy.autobot import (
    AUTOBOT_STATE, autobot_loop, autobot_get_status, _apply_preset, PRESET_STATS, PRESET_TRADES
)
from strategy.presets import PRESETS
from services.optimizer_service import OPTIMIZER_STATE, optimizer_loop

app = Flask("sleek_snipe_v2")

@app.get("/")
def index():
    return render_template("index.html")

@app.get("/favicon.ico")
def favicon():
    return ("", 204)

@app.get("/healthz")
def healthz():
    return jsonify(ok=True, ts=now_iso())

@app.get("/debug/status")
def debug_status():
    sol_price  = float(SOL_USD.get("value") or 0)
    sol_bal    = float(WALLET_STATE.get("sol_balance") or 0)
    wallet_usd = sol_bal * sol_price
    # Detect public/free RPC — warn user before they go live on it
    rpc = RPC_URL or ""
    is_public_rpc = any(h in rpc for h in [
        "api.mainnet-beta.solana.com",
        "api.devnet.solana.com",
        "api.testnet.solana.com",
    ])
    from services.live_exec import JUP_QUOTE, _resolve, _JUP_BASE
    jup_dns_ok = _resolve(_JUP_BASE)
    return jsonify(
        ok=True, tracked=len(TOKENS_META),
        sol_usd=sol_price,
        wallet_usd=wallet_usd,
        sol_balance=sol_bal,
        live=LIVE_MODE["enabled"], wallet=WALLET_STATE["connected"],
        wallet_connected=WALLET_STATE["connected"],
        wallet_mode=WALLET_STATE["mode"],
        live_initial_equity=LIVE_STATE["initial_equity"],
        rpc_url=rpc,
        is_public_rpc=is_public_rpc,
        jup_base=_JUP_BASE,
        jup_dns_ok=jup_dns_ok,
    )

@app.get("/debug/jupiter")
def debug_jupiter():
    """Test Jupiter connectivity and show which endpoint is being used."""
    from services.live_exec import JUP_QUOTE, JUP_SWAP, _JUP_BASE, _resolve, _JUP_CANDIDATES
    import asyncio, httpx as _httpx

    # Quick DNS check on the active base
    dns_ok = _resolve(_JUP_BASE)

    # Also report which candidates resolve
    candidates = {}
    for c in _JUP_CANDIDATES:
        candidates[c] = _resolve(c)

    return jsonify(
        active_base=_JUP_BASE,
        quote_url=JUP_QUOTE,
        swap_url=JUP_SWAP,
        dns_ok=dns_ok,
        candidates=candidates,
        hint="If dns_ok=false, set JUP_BASE in your .env to a working endpoint.",
    )

def debug_scan():
    """Return the last gate breakdown from _rank_candidates so you can see exactly
    which filter is blocking all tokens from becoming buy candidates."""
    from strategy.auto_buy import AUTO_CFG, _LAST_GATE_COUNTS, _BOUGHT_TIMES
    open_pos = sum(1 for u in dict(BROKER.pos_units).values() if u > 1e-12)
    return jsonify(
        ok=True,
        tracked=len(TOKENS_META),
        open_positions=open_pos,
        gate_counts=_LAST_GATE_COUNTS,
        active_filters={
            "min_buy_count":      AUTO_CFG["min_buy_count"],
            "min_buy_ratio":      AUTO_CFG["min_buy_ratio"],
            "min_price_rise_pct": AUTO_CFG["min_price_rise_pct"],
            "max_open":           AUTO_CFG["max_open"],
            "cooldown_sec":       AUTO_CFG["cooldown_sec"],
            "re_entry_cooldown":  AUTO_CFG["re_entry_cooldown"],
            "only_creates":       AUTO_CFG["only_creates"],
            "reject_freeze_auth": AUTO_CFG.get("reject_freeze_auth", True),
            "reject_mint_auth":   AUTO_CFG.get("reject_mint_auth", True),
            "max_creator_pct":    AUTO_CFG.get("max_creator_pct", 100.0),
            "max_top10_pct":      AUTO_CFG.get("max_top10_pct", 100.0),
            "require_dex_enriched": AUTO_CFG.get("require_dex_enriched", False),
            "pre_buy_safety":     AUTO_CFG.get("pre_buy_safety", True),
        },
        recently_bought=len(_BOUGHT_TIMES),
    )

# ── Wallet ──
@app.post("/wallet/connect")
def wallet_connect_route():
    data = request.get_json(force=True) or {}
    mode = (data.get("mode") or "").strip().lower()
    if mode == "readonly":
        pubkey = (data.get("pubkey") or data.get("public_key") or "").strip()
        if not pubkey:
            return jsonify(ok=False, error="pubkey required"), 400
        ok, result = connect_wallet_readonly(pubkey)
        if ok:
            return jsonify(ok=True, pubkey=result, mode="readonly", can_trade=False)
        return jsonify(ok=False, error=result), 400
    elif mode == "full" or not mode:
        pk = (data.get("private_key") or data.get("secret_key") or "").strip()
        if not pk:
            return jsonify(ok=False, error="private_key required"), 400
        ok, result = connect_wallet_full(pk)
        if ok:
            return jsonify(ok=True, pubkey=result, mode="full", can_trade=True)
        return jsonify(ok=False, error=result), 400
    return jsonify(ok=False, error="mode must be 'readonly' or 'full'"), 400

@app.post("/wallet/disconnect")
def wallet_disconnect_route():
    disconnect_wallet()
    LIVE_MODE["enabled"] = False
    return jsonify(ok=True)

@app.get("/wallet/status")
def wallet_status_route():
    return jsonify(wallet_status())

@app.post("/wallet/generate")
def wallet_generate_route():
    ok, result = generate_wallet()
    if ok:
        return jsonify(ok=True, pubkey=result["pubkey"], private_key=result["private_key"])
    return jsonify(ok=False, error=result.get("error", "unknown")), 400

# ── Mode Switch ──
@app.post("/mode/switch")
def mode_switch():
    data = request.get_json(force=True) or {}
    mode = (data.get("mode") or "").lower()
    if mode == "live":
        if not WALLET_STATE["connected"]:
            return jsonify(ok=False, error="Connect wallet first"), 400
        if not can_trade():
            return jsonify(ok=False, error="Full wallet (private key) required for live trading"), 400
        LIVE_MODE["enabled"] = True
        # Capture baseline equity at the moment of going live so return% is meaningful
        import time as _time
        sol_price = float(SOL_USD.get("value") or 0)
        sol_bal   = float(WALLET_STATE.get("sol_balance") or 0)
        LIVE_STATE["initial_equity"] = sol_bal * sol_price
        LIVE_STATE["switched_at"]    = _time.time()
        warning = None
        if WALLET_STATE["sol_balance"] <= 0:
            warning = "Warning: Your wallet has 0 SOL balance. Fund your wallet before placing trades."
        return jsonify(ok=True, mode="live", warning=warning)
    elif mode == "paper":
        LIVE_MODE["enabled"] = False
        return jsonify(ok=True, mode="paper")
    return jsonify(ok=False, error="mode must be 'live' or 'paper'"), 400

@app.get("/mode/status")
def mode_status():
    return jsonify(
        mode="live" if LIVE_MODE["enabled"] else "paper",
        wallet_connected=WALLET_STATE["connected"],
        wallet_mode=WALLET_STATE["mode"],
        wallet_pubkey=WALLET_STATE["pubkey"],
        can_trade=can_trade(),
    )

# ── Tokens ──
@app.get("/tokens")
def tokens():
    out = []
    meta_snap = dict(TOKENS_META)
    rt_snap = dict(TOKENS_RT)
    for mint, meta in meta_snap.items():
        rt = rt_snap.get(mint)
        if not rt:
            continue
        inds = token_indicators(mint)
        rise = 0.0
        if rt.price_usd and rt.initial_price and rt.initial_price > 0:
            rise = (rt.price_usd - rt.initial_price) / rt.initial_price * 100.0
        upnl = None
        if rt.in_position and rt.entry_price and rt.price_usd:
            upnl = (rt.price_usd / rt.entry_price - 1.0) * 100.0
        out.append({
            "mint": mint, "name": meta.name, "symbol": meta.symbol,
            "score_norm": meta.score_norm, "total_liquidity": meta.total_liquidity,
            "is_create": meta.is_create, "created_at": meta.created_at,
            "price_usd": rt.price_usd, "updated_at": rt.updated_at,
            "buy_count": rt.buy_count, "sell_count": rt.sell_count,
            "buy_ratio": rt.buy_ratio, "source": rt.last_source,
            "in_position": rt.in_position, "entry_price": rt.entry_price,
            "position_units": rt.position_units, "rise_pct": rise, "upnl_pct": upnl,
            **inds,
        })
    return jsonify(out)

@app.get("/broker/perf")
def broker_perf_route():
    return jsonify(broker_perf())

@app.get("/broker/positions")
def broker_positions():
    positions = []
    pos_snap = dict(BROKER.pos_units)
    for mint, units in pos_snap.items():
        if units <= 1e-12:
            continue
        rt = TOKENS_RT.get(mint)
        entry = BROKER.entry.get(mint, 0.0)
        price = (rt.price_usd if rt else None) or entry
        val = units * price
        pnl = val - (units * entry)
        pnl_pct = ((price / entry - 1.0) * 100.0) if entry > 0 else 0.0
        meta = TOKENS_META.get(mint)
        positions.append({
            "mint": mint, "name": (meta.name if meta else ""),
            "units": float(units), "entry_price": float(entry),
            "price_usd": float(price), "value": float(val),
            "pnl": float(pnl), "pnl_pct": float(pnl_pct),
        })
    return jsonify({"ok": True, "positions": positions})

@app.get("/broker/trades")
def broker_trades():
    page = max(1, int(request.args.get("page", 1)))
    per_page = min(200, max(1, int(request.args.get("per_page", 50))))
    trades = list(reversed(BROKER.trades))
    total = len(trades)
    start = (page - 1) * per_page
    end = start + per_page
    return jsonify({"ok": True, "total": total, "page": page, "per_page": per_page, "trades": trades[start:end]})

@app.get("/broker/summary")
def broker_summary_route():
    return jsonify(broker_summary())

@app.get("/sells/recent")
def sells_recent():
    return jsonify(list(SELL_LOG)[::-1])

@app.get("/cfg/auto")
def auto_cfg_get():
    from core.config import SLIPPAGE_BPS
    return jsonify(ok=True, auto=AUTO_CFG, exits=EXIT_CFG, slippage_bps=SLIPPAGE_BPS)

@app.post("/cfg/auto")
def auto_cfg_set():
    data = request.get_json(force=True) or {}
    if "enabled" in data: AUTO_CFG["enabled"] = bool(data["enabled"])
    if "max_open" in data: AUTO_CFG["max_open"] = max(1, int(data["max_open"]))
    if "cooldown_sec" in data: AUTO_CFG["cooldown_sec"] = max(1, int(data["cooldown_sec"]))
    if "risk_pct" in data:
        v = float(data["risk_pct"])
        AUTO_CFG["risk_pct"] = v / 100.0 if v > 1.0 else max(0.01, v)
        # record user override so autobot doesn't reset it
        AUTOBOT_STATE["user_risk_pct"] = AUTO_CFG["risk_pct"]
    if "slippage_bps" in data:
        # allow runtime adjustment of Jupiter slippage
        from core import config
        config.SLIPPAGE_BPS = int(data["slippage_bps"])
    if "min_buy_ratio" in data:
        v = float(data["min_buy_ratio"]); AUTO_CFG["min_buy_ratio"] = v / 100.0 if v > 1.0 else max(0.0, v)
    if "min_buy_count" in data: AUTO_CFG["min_buy_count"] = max(0, int(data["min_buy_count"]))
    if "min_price_rise_pct" in data: AUTO_CFG["min_price_rise_pct"] = max(0.0, float(data["min_price_rise_pct"]))
    if "max_score" in data: AUTO_CFG["max_score"] = max(0.0, float(data["max_score"]))
    if "min_liq" in data: AUTO_CFG["min_liq"] = max(0.0, float(data["min_liq"]))
    if "only_creates" in data: AUTO_CFG["only_creates"] = bool(data["only_creates"])
    if "tp_pct" in data: EXIT_CFG["tp_pct"] = max(0.1, float(data["tp_pct"]))
    if "tp2_pct" in data: EXIT_CFG["tp2_pct"] = max(0.1, float(data["tp2_pct"]))
    if "tp3_pct" in data: EXIT_CFG["tp3_pct"] = max(0.1, float(data["tp3_pct"]))
    if "sl_pct" in data: EXIT_CFG["sl_pct"] = max(0.1, float(data["sl_pct"]))
    if "sl_amount" in data: EXIT_CFG["sl_amount"] = max(0.0, float(data["sl_amount"]))
    if "trail_pct" in data: EXIT_CFG["trail_pct"] = max(0.1, float(data["trail_pct"]))
    if "inactivity_sec" in data: EXIT_CFG["inactivity_sec"] = max(0, int(data["inactivity_sec"]))
    if "stop_loss_on" in data: EXIT_CFG["stop_loss_on"] = bool(data["stop_loss_on"])
    if "trailing_on" in data: EXIT_CFG["trailing_on"] = bool(data["trailing_on"])
    if "breakeven_after_tp" in data: EXIT_CFG["breakeven_after_tp"] = bool(data["breakeven_after_tp"])
    if "user_sl_pct" in data:
        v = data["user_sl_pct"]
        if v is None:
            AUTOBOT_STATE["user_sl_pct"] = None          # clear override
        else:
            val = max(0.1, min(100.0, float(v)))
            AUTOBOT_STATE["user_sl_pct"] = val
            EXIT_CFG["sl_pct"] = val                      # apply immediately
    if "use_indicators" in data: AUTO_CFG["use_indicators"] = bool(data["use_indicators"])
    if "pre_buy_safety" in data: AUTO_CFG["pre_buy_safety"] = bool(data["pre_buy_safety"])
    return jsonify(ok=True, auto=AUTO_CFG, exits=EXIT_CFG)

@app.post("/cfg/auto/reset_bought")
def auto_reset_bought():
    _BOUGHT_TIMES.clear()
    return jsonify(ok=True)

@app.get("/autobot/status")
def autobot_status_route():
    return jsonify(autobot_get_status())

@app.post("/autobot/toggle")
def autobot_toggle():
    data = request.get_json(force=True) or {}
    enable = bool(data.get("enabled", not AUTOBOT_STATE["enabled"]))
    AUTOBOT_STATE["enabled"] = enable
    if enable and not AUTOBOT_STATE["active_preset"]:
        from strategy.autobot import COLD_START_PRESET
        _apply_preset(COLD_START_PRESET)
        AUTOBOT_STATE["active_preset"] = COLD_START_PRESET
        AUTOBOT_STATE["last_switch_reason"] = "cold_start"
    elif not enable:
        AUTO_CFG["enabled"] = False
    return jsonify(ok=True, enabled=AUTOBOT_STATE["enabled"], active=AUTOBOT_STATE["active_preset"])

@app.post("/autobot/force_preset")
def autobot_force_preset():
    data = request.get_json(force=True) or {}
    name = (data.get("preset") or "").strip()
    if name not in PRESETS:
        return jsonify(ok=False, error="unknown preset"), 400
    _apply_preset(name)
    AUTOBOT_STATE["active_preset"] = name
    AUTOBOT_STATE["last_switch_reason"] = "manual_force"
    import time; AUTOBOT_STATE["locked_until"] = time.time() + 120
    return jsonify(ok=True, active=name)

@app.post("/autobot/reset")
def autobot_reset():
    PRESET_STATS.clear(); PRESET_TRADES.clear()
    AUTOBOT_STATE["eval_count"] = 0; AUTOBOT_STATE["global_risk_mult"] = 1.0
    return jsonify(ok=True)

@app.get("/optimizer/status")
def optimizer_status():
    return jsonify(OPTIMIZER_STATE)

@app.post("/optimizer/toggle")
def optimizer_toggle():
    data = request.get_json(force=True) or {}
    enable = bool(data.get("enabled", not OPTIMIZER_STATE["enabled"]))
    OPTIMIZER_STATE["enabled"] = enable
    if enable:
        if "presets" in data:
            OPTIMIZER_STATE["presets"] = [p.strip() for p in data["presets"].split(",") if p.strip()]
        if "target_return" in data:
            OPTIMIZER_STATE["target_return"] = float(data["target_return"])
        if "max_loss" in data:
            OPTIMIZER_STATE["max_loss"] = float(data["max_loss"])
        OPTIMIZER_STATE["status_msg"] = "Running"
        OPTIMIZER_STATE["last_switch_ts"] = 0.0 # Force immediate switch
        AUTOBOT_STATE["enabled"] = True
    else:
        OPTIMIZER_STATE["status_msg"] = "Stopped"
    return jsonify(ok=True, state=OPTIMIZER_STATE)

@app.get("/presets")
def presets_list():
    out = {}
    for name, p in PRESETS.items():
        out[name] = {"label": p["label"], "desc": p["desc"], "auto": p["auto"], "exits": p["exits"]}
    return jsonify(out)

@app.post("/session/resume")
def session_resume():
    SESSION_STATE["paused_until"] = 0.0
    return jsonify(ok=True)

@app.post("/action/paper_buy")
def paper_buy():
    data = request.get_json(force=True) or {}
    mint = (data.get("mint") or "").strip()
    if not mint: return jsonify(ok=False, error="mint required"), 400
    rt = TOKENS_RT.get(mint)
    if not rt or not rt.price_usd: return jsonify(ok=False, error="no price"), 400
    from core.config import RISK_PCT
    notional = data.get("notional") or (BROKER.capital * RISK_PCT)
    notional = min(float(notional), BROKER.capital)
    price = rt.price_usd
    ok = BROKER.buy(mint, price, notional)
    if ok:
        rt.in_position = True; rt.entry_price = price
        rt.position_units = BROKER.pos_units.get(mint, 0.0)
        rt.pos_open_ts = now_iso(); rt.trailing_high = price; rt.partial_sold = False
        return jsonify(ok=True, price=price, notional=notional, units=rt.position_units)
    return jsonify(ok=False, error="insufficient capital"), 400

@app.post("/action/paper_sell")
def paper_sell():
    data = request.get_json(force=True) or {}
    mint = (data.get("mint") or "").strip()
    frac = float(data.get("frac", 1.0))
    if not mint: return jsonify(ok=False, error="mint required"), 400
    rt = TOKENS_RT.get(mint)
    if not rt or not rt.price_usd: return jsonify(ok=False, error="no price"), 400
    price = rt.price_usd
    ok = BROKER.sell(mint, price, frac, reason="MANUAL")
    if ok:
        remaining = BROKER.pos_units.get(mint, 0.0); rt.position_units = remaining
        if remaining <= 1e-12:
            rt.in_position = False; rt.entry_price = None; rt.position_units = 0.0
            rt.trailing_high = 0.0; rt.pos_open_ts = None; rt.partial_sold = False
        return jsonify(ok=True, price=price, units_left=remaining)
    return jsonify(ok=False, error="sell failed"), 400

@app.post("/action/live_buy")
def live_buy():
    data = request.get_json(force=True) or {}
    mint = (data.get("mint") or "").strip()
    usd_amt = float(data.get("usd_amount") or data.get("notional") or 10.0)
    if not mint: return jsonify(ok=False, error="mint required"), 400
    if not can_trade(): return jsonify(ok=False, error="Full wallet required"), 400
    if WALLET_STATE["sol_balance"] <= 0:
        return jsonify(ok=False, error="Your wallet has 0 SOL balance. Please fund your wallet before trading."), 400
    import asyncio
    from services.live_exec import live_buy_jupiter
    loop = ensure_loop()
    future = asyncio.run_coroutine_threadsafe(live_buy_jupiter(mint, usd_amt), loop)
    try:
        ok, entry, sig = future.result(timeout=30)
    except Exception as e:
        return jsonify(ok=False, error=str(e)), 500
    if ok:
        return jsonify(ok=True, entry_price=entry, tx_sig=sig)
    return jsonify(ok=False, error=sig), 400

@app.post("/action/live_sell")
def live_sell():
    data = request.get_json(force=True) or {}
    mint = (data.get("mint") or "").strip()
    frac = float(data.get("frac", 1.0))
    units = float(data.get("units", 0))
    if not mint: return jsonify(ok=False, error="mint required"), 400
    if not can_trade(): return jsonify(ok=False, error="Full wallet required"), 400
    if WALLET_STATE["sol_balance"] <= 0:
        return jsonify(ok=False, error="Your wallet has 0 SOL balance. You need SOL to pay transaction fees."), 400
    import asyncio
    from services.live_exec import live_sell_jupiter
    loop = ensure_loop()
    future = asyncio.run_coroutine_threadsafe(live_sell_jupiter(mint, frac, units), loop)
    try:
        ok, sig = future.result(timeout=60)  # 60s: allows 3 RPC retries + tx confirm
    except Exception as e:
        return jsonify(ok=False, error=str(e)), 500
    if ok:
        return jsonify(ok=True, tx_sig=sig)
    return jsonify(ok=False, error=sig), 400

def start_background_tasks():
    loop = ensure_loop()
    from services.live_exec import init_jupiter
    spawn(loop, init_jupiter())          # HTTP-probe Jupiter, lock in working endpoint
    spawn(loop, sol_usd_refresher())
    spawn(loop, pumpportal_hub())
    spawn(loop, logs_hub())
    spawn(loop, poll_hub())
    spawn(loop, raydium_price_poller())
    spawn(loop, jupiter_price_poller())
    spawn(loop, background_cleanup_task())
    spawn(loop, strategy_tick_loop())
    spawn(loop, enrichment_loop())
    spawn(loop, dexscreener_enrichment_loop())
    spawn(loop, autobot_loop())
    spawn(loop, wallet_balance_loop())
    spawn(loop, optimizer_loop())
if __name__ == "__main__":
    start_background_tasks()
    # Auto-connect wallet from environment if PRIVATE_KEY is set
    from core.config import PRIVATE_KEY as _ENV_PK
    if _ENV_PK:
        _ok, _result = connect_wallet_full(_ENV_PK)
        if _ok:
            log.info("[startup] wallet auto-connected from env: %s...%s", _result[:8], _result[-4:])
        else:
            log.warning("[startup] wallet env key invalid: %s", _result)
    log.info("starting sleek_snipe_v2 on %s:%d", DASHBOARD_HOST, DASHBOARD_PORT)
    app.run(host=DASHBOARD_HOST, port=DASHBOARD_PORT, debug=False)