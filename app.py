import core_generator
import offline_scanner
from datetime import datetime
import time
import multiprocessing
import os
import queue
import argparse
import json
import yaml

# 提供一套不依賴外部檔案的安全預設值
DEFAULT_CONFIG = {
    "system": {
        "verifier_batch_size": 20,
        "verifier_flush_minutes": 30,
        "api_rate_limit": 1,
        "worker_report_batch": 1000,
        "status_report_interval": 30
    },
    "paths": {
        "hits_dir": "hits",
        "data_dir": "data"
    }
}

def load_config():
    """嘗試讀取 config.yaml，若失敗則回傳預設值"""
    config = DEFAULT_CONFIG.copy()
    if os.path.exists("config.yaml"):
        try:
            with open("config.yaml", "r", encoding="utf-8") as f:
                user_config = yaml.safe_load(f)
                if user_config:
                    # 合併設定檔 (淺拷貝更新)
                    if "system" in user_config:
                        config["system"].update(user_config["system"])
                    if "paths" in user_config:
                        config["paths"].update(user_config["paths"])
        except Exception as e:
            print(f"⚠️ 無法讀取 config.yaml，將使用預設設定 ({e})")
    return config


def verifier_worker(candidate_queue, shared_hits, file_lock, is_offline=False, config=None):
    """背景驗證程序: 將佇列中的地址依照相同鏈進行分批，每 20 筆或超過 30 分鐘驗證一次。
       若設定為離線模式(is_offline=True)，則不打 API，直接將紀錄附加寫入 unverified_candidates.jsonl"""
    ts = datetime.now().strftime('%H:%M:%S')
    
    if config is None:
        config = DEFAULT_CONFIG
        
    hits_dir = config["paths"]["hits_dir"]
    batch_size = config["system"]["verifier_batch_size"]
    flush_secs = config["system"]["verifier_flush_minutes"] * 60
    rate_limit = config["system"]["api_rate_limit"]
    
    if is_offline:
        print(f"[{ts}] 📦 離線儲存程序啟動！(命中將存入 unverified_candidates.jsonl 等候日後驗證)")
        unverified_file = os.path.join(hits_dir, "unverified_candidates.jsonl")
        
        while True:
            try:
                item = candidate_queue.get(timeout=1)
                if item == "STOP":
                    break
                    
                # 離線模式：直接將命中紀錄轉成 JSONL 存檔
                with file_lock:
                    with open(unverified_file, "a", encoding="utf-8") as f:
                        f.write(json.dumps(item) + "\n")
                        
                with shared_hits.get_lock():
                    shared_hits.value += 1
                
                cname = item["chain_id"].upper()
                print(f"\n{'📝'*20}")
                print(f"🚨 [離線紀錄] [{cname}] 發現可能帶餘額的地址！已存入待驗證清單。")
                print(f"助記詞: {item['mnemonic']}")
                print(f"命中位址: {item['address']}")
                print(f"{'📝'*20}\n")
                
            except queue.Empty:
                pass
            except KeyboardInterrupt:
                break
                
        print(f"✅ 離線儲存程序已完全結束。")
        return

    # 以下為 Online 模式
    import requests
    print(f"[{ts}] 🔍 線上驗證程序啟動！")

    # 緩衝區: { chain_id: { "items": [...], "last_update": time.time() } }
    buffers = {}

    def _flush_chain(chain_id):
        if not buffers.get(chain_id, {}).get("items"):
            return
        
        items = buffers[chain_id]["items"]
        buffers[chain_id]["items"] = []
        buffers[chain_id]["last_update"] = time.time()
        
        addresses = [str(item["address"]) for item in items]
        cname = chain_id.upper()
        
        # 組合 Blockchair API 網址
        addresses_str = ",".join(addresses)
        url = f"https://api.blockchair.com/{chain_id}/dashboards/addresses/{addresses_str}"
        
        max_retries = 3
        for attempt in range(max_retries):
            try:
                # 請求間隔限制
                time.sleep(rate_limit)
                resp = requests.get(url, timeout=10)
                
                if resp.status_code == 429:
                    time.sleep(5)
                    continue
                
                resp.raise_for_status()
                data = resp.json().get("data", {})
                
                for item in items:
                    addr = item["address"]
                    addr_data = data.get("addresses", {}).get(addr, {})
                    
                    # 判斷是否真的有餘額或是曾經有交易過
                    balance = addr_data.get("balance", 0)
                    tx_count = addr_data.get("transaction_count", 0)
                    
                    if balance > 0 or tx_count > 0:
                        with shared_hits.get_lock():
                            shared_hits.value += 1
                        
                        print(f"\n{'💰'*20}")
                        print(f"🚨 [驗證成功] [{cname}] 發現真實帶餘額的地址！")
                        print(f"助記詞: {item['mnemonic']}")
                        print(f"命中位址: {addr}")
                        print(f"實際餘額: {balance} / 交易數: {tx_count}")
                        print(f"🔗 手動查驗: https://blockchair.com/search?q={addr}")
                        print(f"{'💰'*20}\n")
                        
                        hit_file = os.path.join(hits_dir, f"{chain_id}_hits.txt")
                        with file_lock:
                            with open(hit_file, "a", encoding="utf-8") as f:
                                f.write(f"{'='*40}\n")
                                f.write(f"鏈: {cname}\n")
                                now = datetime.now()
                                f.write(f"驗證時間: {now:%Y-%m-%d %H:%M:%S}\n")
                                f.write(f"助記詞: {item['mnemonic']}\n")
                                f.write(f"命中位址: {addr}\n")
                                f.write(f"實際餘額: {balance} / 交易數: {tx_count}\n")
                                f.write("該鏈所有地址:\n")
                                for a in item["addrs"]:
                                    f.write(f"  {a}\n")
                                f.write("\n")
                break # 成功處理完成
            except Exception:
                # 靜默處理其他錯誤以維持畫面整潔
                time.sleep(3)
        pass

    while True:
        try:
            # 使用 timeout=1 來定期醒來檢查是否超時
            item = candidate_queue.get(timeout=1)
            
            # 若為主程式傳遞的中斷訊號，開始進行收尾
            if item == "STOP":
                break
                
            chain_id = item["chain_id"]
            if chain_id not in buffers:
                buffers[chain_id] = { "items": [], "last_update": time.time() }
                
            buffers[chain_id]["items"].append(item)
            
            # 條件 A: 累積滿 n 筆
            if len(buffers[chain_id]["items"]) >= batch_size:
                _flush_chain(chain_id)
                
        except queue.Empty:
            pass
        except KeyboardInterrupt:
            break
            
        # 條件 B: 檢查所有鏈是否超過 flush_secs 秒
        now_ts = time.time()
        for cid in list(buffers.keys()):
            if buffers[cid]["items"] and (now_ts - buffers[cid]["last_update"] > flush_secs):
                print(f"⏳ [{cid.upper()}] 由於超過 {flush_secs//60} 分鐘沒有新紀錄，觸發強制驗證...")
                _flush_chain(cid)

    # 條件 C: 收到終止訊號時，把剩餘的所有佇列清空驗證
    print(f"\n⚠️  [系統提示] 偵測到中斷訊號！")
    print(f"🧹 準備結束驗證程序，正在清理並驗證剩餘紀錄...")
    print(f"⏳ 請耐心等候，若要強制放棄驗證請再按一次 Ctrl+C")
    
    try:
        while not candidate_queue.empty():
            try:
                item = candidate_queue.get_nowait()
                if item != "STOP":
                    chain_id = item["chain_id"]
                    if chain_id not in buffers:
                        buffers[chain_id] = { "items": [], "last_update": time.time() }
                    buffers[chain_id]["items"].append(item)
            except queue.Empty:
                break
                
        for cid in list(buffers.keys()):
            _flush_chain(cid)
    except KeyboardInterrupt:
        print(f"\n🛑 [強制中斷] 已放棄剩餘驗證！")
    
    print(f"✅ 驗證程序已完全結束。")


def worker(filters, worker_id, shared_addrs, shared_wallets,
           candidate_queue, report_batch):
    """單一進程的多鏈碰撞工人"""
    ts = datetime.now().strftime('%H:%M:%S')
    print(f"[{ts}] 🛠️ 工作程序 #{worker_id} 啟動！"
          f"(掃描 {len(filters)} 條鏈)")
    local_addrs = 0
    local_wallets = 0
    hits_dir = offline_scanner.HITS_DIR

    while True:
        try:
            wallet = core_generator.generate_wallet_data()
            local_wallets += 1

            for chain_id, bf in filters.items():
                addrs = wallet.get(chain_id, [])
                local_addrs += len(addrs)

                for address in addrs:
                    if address in bf:
                        cname = chain_id.upper()
                        # print(f"\n{'🔥'*20}")
                        # print(f"🚨 [#{worker_id}] [{cname}] "
                        #       f"發現可能帶餘額的地址！排入線上驗證佇列...")
                        
                        candidate_queue.put({
                            "chain_id": chain_id,
                            "mnemonic": wallet['mnemonic'],
                            "address": address,
                            "addrs": addrs
                        })

            if local_addrs >= report_batch:
                with shared_addrs.get_lock():
                    shared_addrs.value += local_addrs
                with shared_wallets.get_lock():
                    shared_wallets.value += local_wallets
                local_addrs = 0
                local_wallets = 0

        except KeyboardInterrupt:
            break
        except Exception as e:
            print(f"⚠️ [#{worker_id}] 錯誤: {e}")
            time.sleep(1)


def _start_workers(filters, worker_count, shared_addrs,
                   shared_wallets, candidate_queue, report_batch):
    """啟動一批碰撞工人，回傳 process 列表"""
    processes = []
    for i in range(worker_count):
        p = multiprocessing.Process(
            target=worker,
            args=(filters, i + 1, shared_addrs,
                  shared_wallets, candidate_queue, report_batch)
        )
        p.daemon = True
        p.start()
        processes.append(p)
    return processes


def _stop_workers(processes):
    """停止所有工人"""
    # 先送出 terminate 強制結束所有掃描程序
    for p in processes:
        if p.is_alive():
            p.terminate()
    # 等待釋放資源
    for p in processes:
        p.join(timeout=1)


def scan_multiprocess():
    parser = argparse.ArgumentParser(description="多鏈加密貨幣錢包離線碰撞掃描器")
    parser.add_argument('-F', '--offline', action='store_true', help="啟用無網路離線模式，命中只寫入 JSONL 不進行驗證")
    args = parser.parse_args()

    config = load_config()
    is_offline = args.offline
    report_batch = config["system"]["worker_report_batch"]
    status_report_interval = config["system"]["status_report_interval"]

    print("=" * 50)
    print("🚀 啟提 多鏈極速離線碰撞引擎")
    if is_offline:
        print("⚠️  目前執行於 [離線延遲驗證模式 (-F)]")
    print("=" * 50)

    # ===== Phase 1: 秒載入已有的 BF =====
    print("\n⏳ Phase 1: 載入本地已有的餘額庫...\n")
    filters, pending = offline_scanner.load_cached_filters()

    cpu_count = multiprocessing.cpu_count()
    worker_count = max(1, cpu_count - 1)
    # 保留 1 ~ 2 個核心給下載與編譯使用
    compile_worker_count = max(1, cpu_count - 2)
    shared_addrs = multiprocessing.Value('l', 0)
    shared_wallets = multiprocessing.Value('l', 0)
    shared_hits = multiprocessing.Value('l', 0)
    file_lock = multiprocessing.Lock()
    
    # 建立 Candidate Queue 與 驗證程序
    candidate_queue = multiprocessing.Queue()
    verifier_p = multiprocessing.Process(
        target=verifier_worker, 
        args=(candidate_queue, shared_hits, file_lock, is_offline, config)
    )
    verifier_p.start()
    
    start_time = time.time()
    processes = []

    if filters:
        names = [offline_scanner.CHAINS[c]["name"]
                 for c in filters]
        print(f"\n✅ 已就緒 {len(filters)} 條鏈: "
              f"{', '.join(names)}")
        if not pending:
            print(f"⚡ 先用這些鏈開始碰撞！啟動 "
                  f"{worker_count} 個工人...\n")
            processes = _start_workers(
                filters, worker_count, shared_addrs,
                shared_wallets, candidate_queue, report_batch
            )
        else:
            print(f"⚡ 尚有未建構的鏈等待下載。降載啟動 {compile_worker_count} 個工人，保留效能供背景編譯...\n")
            processes = _start_workers(
                filters, compile_worker_count, shared_addrs,
                shared_wallets, candidate_queue, report_batch
            )
    else:
        print("📭 本地無任何已建構的餘額庫。")

    # ===== Phase 2: 逐一下載剩餘的鏈 =====
    if pending:
        print(f"\n📥 Phase 2: 逐一下載 "
              f"{len(pending)} 條尚未建構的鏈...\n")
        for cid in pending:
            cname = offline_scanner.CHAINS[cid]["name"]
            print(f"\n{'─'*40}")
            print(f"📥 開始下載: {cname}")
            print(f"{'─'*40}")

            try:
                bf = offline_scanner.init_single_chain(cid)
            except KeyboardInterrupt:
                print("\n🛑 下載被中斷。")
                break
            except Exception as e:
                print(f"⚠️ [{cid.upper()}] 下載失敗: {e}")
                continue

            if bf is not None:
                filters[cid] = bf
                print(f"✅ [{cname}] 已加入碰撞池！"
                      f"(目前共 {len(filters)} 條鏈)")
                      
                if processes:
                    print("🔄 重啟工人以載入新加入的鏈...")
                    _stop_workers(processes)

                processes = _start_workers(
                    filters, compile_worker_count, shared_addrs,
                    shared_wallets, candidate_queue, report_batch
                )
            else:
                print(f"⚠️ [{cname}] 無法建構，跳過。")

    if not filters:
        print("❌ 無法載入任何鏈的餘額庫，退出程式！")
        return

    all_names = [offline_scanner.CHAINS[c]["name"]
                 for c in filters]
    print(f"\n{'='*50}")
    print(f"🎉 全部就緒！共 {len(filters)} 條鏈: "
          f"{', '.join(all_names)}")
    print(f"{'='*50}\n")

    # 確保工人以最大火力啟動
    if processes:
        if pending:  # 如果剛剛經歷過降載編譯，現在要火力全開
            print("🔄 所有編譯完成！切換至火力全開模式...")
            _stop_workers(processes)
            processes = []
            
    if not processes:
        processes = _start_workers(
            filters, worker_count, shared_addrs,
            shared_wallets, candidate_queue, report_batch
        )

    # ===== 主進程監控 =====
    try:
        while True:
            time.sleep(status_report_interval)
            with shared_addrs.get_lock():
                cur_addrs = shared_addrs.value
            with shared_wallets.get_lock():
                cur_wallets = shared_wallets.value
            with shared_hits.get_lock():
                cur_hits = shared_hits.value

            elapsed = time.time() - start_time
            speed = cur_addrs / elapsed if elapsed > 0 else 0

            if cur_addrs > 0:
                ts = datetime.now().strftime('%H:%M:%S')
                print(f"\n[{ts}] 📊 掃描狀態報告:")
                print(f"    掃描鏈數: {len(filters)} 條")
                print(f"    已生成助記詞: {cur_wallets:,}")
                print(f"    已掃描地址數: {cur_addrs:,}")
                print(f"    💰 命中數: {cur_hits:,}")
                print(f"    🚀 速度: {speed:,.1f} 地址/秒")
                print("-" * 50)

    except KeyboardInterrupt:
        print("\n🛑 正在強制關閉所有掃描工作程序...")
        _stop_workers(processes)
        
        # 傳遞終止訊號給驗證程序
        candidate_queue.put("STOP")
        print("\n⏳ 正在等待線上驗證程序完成殘留任務...")
        print("⚠️  請不要關閉視窗，等候 ✅ 出現！若想放棄請再次按下 Ctrl+C")
        verifier_p.join()

        with shared_addrs.get_lock():
            final_addrs = shared_addrs.value
        with shared_hits.get_lock():
            final_hits = shared_hits.value
        print(f"✅ 結束。掃描了 {final_addrs:,} 個地址，"
              f"命中 {final_hits:,} 個。")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    scan_multiprocess()