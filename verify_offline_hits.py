import time
import os
import json
import requests
from datetime import datetime
import yaml

DEFAULT_CONFIG = {
    "system": {
        "verifier_batch_size": 20,
        "api_rate_limit": 1
    },
    "paths": {
        "hits_dir": "hits"
    }
}


def load_config():
    config = DEFAULT_CONFIG.copy()
    if os.path.exists("config.yaml"):
        try:
            with open("config.yaml", "r", encoding="utf-8") as f:
                user_config = yaml.safe_load(f)
                if user_config:
                    if "system" in user_config:
                        config["system"].update(user_config["system"])
                    if "paths" in user_config:
                        config["paths"].update(user_config["paths"])
        except Exception:
            pass
    return config


def main():
    print("=" * 50)
    print("🚀 啟動 離線紀錄補發驗證器")
    print("=" * 50)
    
    config = load_config()
    hits_dir = config["paths"]["hits_dir"]
    batch_size = config["system"]["verifier_batch_size"]
    rate_limit = config["system"]["api_rate_limit"]
    
    unverified_file = os.path.join(hits_dir, "unverified_candidates.jsonl")
    temp_file = os.path.join(hits_dir, "unverified_candidates_tmp.jsonl")
    
    if not os.path.exists(unverified_file):
        print("📭 目前沒有尚未驗證的離線紀錄檔 (unverified_candidates.jsonl)")
        return
        
    # 讀取所有候選紀錄並依 chain 分類
    chains = {}
    total_loaded = 0
    with open(unverified_file, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip(): continue
            try:
                item = json.loads(line)
                cid = item["chain_id"]
                if cid not in chains:
                    chains[cid] = []
                chains[cid].append(item)
                total_loaded += 1
            except Exception:
                pass
                
    if total_loaded == 0:
        print("📭 離線紀錄檔內沒有可用資料。")
        return
        
    print(f"📥 成功讀取 {total_loaded} 筆待驗證資料。")
    
    verified_count = 0
    success_hits = 0

    for cid, items in chains.items():
        cname = cid.upper()
        hit_file = os.path.join(hits_dir, f"{cid}_hits.txt")
        print(f"\n⏳ 開始驗證 [{cname}] 共 {len(items)} 筆紀錄...")
        
        # 分批處理
        for i in range(0, len(items), batch_size):
            batch = items[i:i + batch_size]
            addresses = [str(item["address"]) for item in batch]
            addresses_str = ",".join(addresses)
            url = f"https://api.blockchair.com/{cid}/dashboards/addresses/{addresses_str}"
            
            # API 重試邏輯
            max_retries = 3
            batch_success = False
            
            for attempt in range(max_retries):
                try:
                    time.sleep(rate_limit)
                    resp = requests.get(url, timeout=10)
                    
                    if resp.status_code == 429:
                        time.sleep(5)
                        continue
                        
                    resp.raise_for_status()
                    data = resp.json().get("data", {})
                    
                    for item in batch:
                        addr = item["address"]
                        addr_data = data.get("addresses", {}).get(addr, {})
                        
                        balance = addr_data.get("balance", 0)
                        tx_count = addr_data.get("transaction_count", 0)
                        
                        if balance > 0 or tx_count > 0:
                            success_hits += 1
                            print(f"\n{'💰'*20}")
                            print(f"🚨 [驗證成功] [{cname}] 發現真實帶餘額的地址！")
                            print(f"助記詞: {item['mnemonic']}")
                            print(f"實際餘額: {balance} / 交易數: {tx_count}")
                            print(f"{'💰'*20}\n")
                            
                            with open(hit_file, "a", encoding="utf-8") as f:
                                f.write(f"{'='*40}\n")
                                f.write(f"鏈: {cname}\n")
                                now = datetime.now()
                                ts_str = f"{now:%Y-%m-%d %H:%M:%S} (自離線紀錄補發)"
                                f.write(f"驗證時間: {ts_str}\n")
                                f.write(f"助記詞: {item['mnemonic']}\n")
                                f.write(f"命中位址: {addr}\n")
                                f.write(f"實際餘額: {balance} / 交易數: {tx_count}\n")
                                f.write("該鏈所有地址:\n")
                                for a in item["addrs"]:
                                    f.write(f"  {a}\n")
                                f.write("\n")
                                
                    batch_success = True
                    verified_count += len(batch)
                    print(f"  ✅ ({verified_count}/{total_loaded}) 批次驗證完成")
                    break 
                    
                except KeyboardInterrupt:
                    print("\n🛑 驗證強制中斷！將保留未驗證的部分。")
                    _save_remaining(
                        chains, verified_count, total_loaded, 
                        temp_file, unverified_file
                    )
                    return
                except Exception as e:
                    print(f"  ⚠️ 批次驗證失敗: {e}，重試中...")
                    time.sleep(3)
                    
            if not batch_success:
                print("  ❌ 批次驗證失敗超過上限，被迫中斷，剩餘紀錄將會保留。")
                _save_remaining(
                    chains, verified_count, total_loaded,
                    temp_file, unverified_file
                )
                return

    # 全部完成後清空原始檔案
    print(f"\n🎉 總共 {total_loaded} 筆紀錄驗證完畢！")
    print(f"💎 成功轉為真實命中的地址數: {success_hits}")
    os.remove(unverified_file)


def _save_remaining(chains, verified_count, total_loaded, temp_file,
                    unverified_file):
    """將還沒驗證完的紀錄寫回新檔案，避免遺失"""
    # 簡化處理：為了確保安全，我們直接利用索引對照。
    # 由於上面是按照順序驗證，我們只要丟棄前 verified_count 個，剩下的重寫
    all_flattened = []
    for items in chains.values():
        all_flattened.extend(items)
        
    remaining = all_flattened[verified_count:]
    
    with open(temp_file, "w", encoding="utf-8") as f:
        for item in remaining:
            f.write(json.dumps(item) + "\n")
            
    os.replace(temp_file, unverified_file)
    print(f"💾 已將剩餘未驗證的 {len(remaining)} 筆紀錄儲存回 {unverified_file}")

if __name__ == "__main__":
    main()
