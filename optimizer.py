import time
import requests
import sys

BASE_URL = "http://127.0.0.1:8090"
TARGET_RETURN_PCT = 10.0  # Goal: Double the ~5% return to 10%
PRESETS = ["smart_sniper", "turbo"]

def enable_autobot():
    print("Enabling autobot...")
    res = requests.post(f"{BASE_URL}/autobot/toggle", json={"enabled": True})
    print(res.json())

def force_preset(preset):
    print(f"Switching to preset: {preset}")
    res = requests.post(f"{BASE_URL}/autobot/force_preset", json={"preset": preset})
    print(res.json())

def get_performance():
    try:
        res = requests.get(f"{BASE_URL}/broker/perf")
        return res.json()
    except Exception as e:
        print(f"Error getting performance: {e}")
        return None

def stop_bot():
    print("Target return achieved! Stopping autobot...")
    requests.post(f"{BASE_URL}/autobot/toggle", json={"enabled": False})
    sys.exit(0)

def main():
    enable_autobot()
    
    preset_idx = 0
    
    while True:
        current_preset = PRESETS[preset_idx % len(PRESETS)]
        force_preset(current_preset)
        
        # Monitor for 60 seconds per preset
        for _ in range(6):
            time.sleep(10)
            perf = get_performance()
            if not perf:
                continue
                
            ret_pct = perf.get("return_percent", 0.0)
            trades = perf.get("trades", 0)
            print(f"[{current_preset}] Trades: {trades} | Return: {ret_pct:.2f}% | Target: {TARGET_RETURN_PCT}%")
            
            if ret_pct >= TARGET_RETURN_PCT:
                print(f"SUCCESS! Return doubled to {ret_pct:.2f}%")
                stop_bot()
                
        # Move to next preset if goal not reached
        preset_idx += 1

if __name__ == "__main__":
    main()
