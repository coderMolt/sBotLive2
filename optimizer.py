import time
import requests
import sys
import argparse

BASE_URL = "http://127.0.0.1:8090"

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

def stop_bot(reason):
    print(f"{reason} Stopping autobot...")
    requests.post(f"{BASE_URL}/autobot/toggle", json={"enabled": False})
    sys.exit(0)

def main():
    parser = argparse.ArgumentParser(description="Optimize bot performance by cycling through presets.")
    parser.add_argument("--presets", type=str, default="smart_sniper,turbo", help="Comma-separated list of presets to cycle through")
    parser.add_argument("--target-return", type=float, default=10.0, help="Target return percentage to stop the bot")
    parser.add_argument("--max-loss", type=float, default=-10.0, help="Maximum loss percentage to stop the bot (should be negative)")
    
    args = parser.parse_args()
    
    presets = [p.strip() for p in args.presets.split(",")]
    target_return = args.target_return
    max_loss = args.max_loss
    
    print(f"Starting optimizer with presets: {presets}")
    print(f"Target Return: {target_return}% | Max Loss: {max_loss}%")
    
    enable_autobot()
    
    preset_idx = 0
    
    while True:
        current_preset = presets[preset_idx % len(presets)]
        force_preset(current_preset)
        
        # Monitor for 60 seconds per preset
        for _ in range(6):
            time.sleep(10)
            perf = get_performance()
            if not perf:
                continue
                
            ret_pct = perf.get("return_percent", 0.0)
            trades = perf.get("trades", 0)
            print(f"[{current_preset}] Trades: {trades} | Return: {ret_pct:.2f}% | Target: {target_return}% | Max Loss: {max_loss}%")
            
            if ret_pct >= target_return:
                stop_bot(f"SUCCESS! Target return of {target_return}% achieved (Current: {ret_pct:.2f}%).")
                
            if ret_pct <= max_loss:
                stop_bot(f"WARNING! Max loss of {max_loss}% reached (Current: {ret_pct:.2f}%).")
                
        # Move to next preset if goal not reached
        preset_idx += 1

if __name__ == "__main__":
    main()
