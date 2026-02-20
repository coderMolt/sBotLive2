import time
import asyncio
from core.logger import log
from strategy.autobot import AUTOBOT_STATE, _apply_preset
from services.broker import BROKER
from services.analytics import broker_perf

OPTIMIZER_STATE = {
    "enabled": False,
    "presets": ["smart_sniper", "turbo"],
    "target_return": 10.0,
    "max_loss": -10.0,
    "current_preset_idx": 0,
    "last_switch_ts": 0.0,
    "status_msg": "Idle"
}

async def optimizer_loop():
    while True:
        await asyncio.sleep(10)
        
        if not OPTIMIZER_STATE["enabled"]:
            continue
            
        now = time.time()
        
        # Switch preset every 60 seconds
        if now - OPTIMIZER_STATE["last_switch_ts"] >= 60:
            presets = OPTIMIZER_STATE["presets"]
            if not presets:
                continue
                
            current_preset = presets[OPTIMIZER_STATE["current_preset_idx"] % len(presets)]
            
            # Force preset
            AUTOBOT_STATE["active_preset"] = current_preset
            AUTOBOT_STATE["last_switch_reason"] = "optimizer_cycle"
            AUTOBOT_STATE["last_switch_ts"] = now
            _apply_preset(current_preset)
            
            OPTIMIZER_STATE["current_preset_idx"] += 1
            OPTIMIZER_STATE["last_switch_ts"] = now
            OPTIMIZER_STATE["status_msg"] = f"Cycling: {current_preset}"
            log.info(f"[Optimizer] Switched to preset: {current_preset}")
            
        # Check performance
        perf = broker_perf()
        ret_pct = perf.get("return_percent", 0.0)
        
        if ret_pct >= OPTIMIZER_STATE["target_return"]:
            OPTIMIZER_STATE["enabled"] = False
            AUTOBOT_STATE["enabled"] = False
            OPTIMIZER_STATE["status_msg"] = f"SUCCESS! Target {OPTIMIZER_STATE['target_return']}% hit."
            log.info(f"[Optimizer] Target return achieved ({ret_pct:.2f}%). Stopping bot.")
            
        elif ret_pct <= OPTIMIZER_STATE["max_loss"]:
            OPTIMIZER_STATE["enabled"] = False
            AUTOBOT_STATE["enabled"] = False
            OPTIMIZER_STATE["status_msg"] = f"WARNING! Max loss {OPTIMIZER_STATE['max_loss']}% hit."
            log.info(f"[Optimizer] Max loss reached ({ret_pct:.2f}%). Stopping bot.")
