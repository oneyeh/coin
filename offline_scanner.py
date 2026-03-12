import os
import time
import shutil
import requests
import gzip
from datetime import datetime
from pybloom_live import BloomFilter
from tqdm import tqdm

# ===== 多鏈設定 =====
CHAINS = {
    "btc": {
        "name": "Bitcoin",
        "url": "https://gz.blockchair.com/bitcoin/addresses/"
               "blockchair_bitcoin_addresses_latest.tsv.gz",
        "expected": 60_000_000,
    },
    "eth": {
        "name": "Ethereum (含 USDT/USDC/SHIB/USDE/USD1)",
        "url": "https://gz.blockchair.com/ethereum/addresses/"
               "blockchair_ethereum_addresses_latest.tsv.gz",
        "expected": 300_000_000,
    },
    "ltc": {
        "name": "Litecoin",
        "url": "https://gz.blockchair.com/litecoin/addresses/"
               "blockchair_litecoin_addresses_latest.tsv.gz",
        "expected": 10_000_000,
    },
    "doge": {
        "name": "Dogecoin",
        "url": "https://gz.blockchair.com/dogecoin/addresses/"
               "blockchair_dogecoin_addresses_latest.tsv.gz",
        "expected": 10_000_000,
    },
    "bch": {
        "name": "Bitcoin Cash",
        "url": "https://gz.blockchair.com/bitcoin-cash/addresses/"
               "blockchair_bitcoin-cash_addresses_latest.tsv.gz",
        "expected": 20_000_000,
    },
    "dash": {
        "name": "Dash",
        "url": "https://gz.blockchair.com/dash/addresses/"
               "blockchair_dash_addresses_latest.tsv.gz",
        "expected": 5_000_000,
    },
    "zec": {
        "name": "Zcash",
        "url": "https://gz.blockchair.com/zcash/addresses/"
               "blockchair_zcash_addresses_latest.tsv.gz",
        "expected": 5_000_000,
    },
}

ERROR_RATE = 0.0001  # Bloom Filter 假陽性率
DATA_DIR = "data"
HITS_DIR = "hits"


def _get_paths(chain_id):
    """取得某條鏈的所有檔案路徑"""
    chain_dir = os.path.join(DATA_DIR, chain_id)
    os.makedirs(chain_dir, exist_ok=True)
    return {
        "dir": chain_dir,
        "gz": os.path.join(chain_dir, "funded_addresses.tsv.gz"),
        "txt": os.path.join(chain_dir, "funded_addresses.txt"),
        "bf": os.path.join(chain_dir, "funded_addresses.bf"),
        "bak": os.path.join(chain_dir, "funded_addresses.bf.bak"),
    }


def _download(chain_id):
    """下載指定鏈的餘額地址壓縮檔 (支援斷點續傳與自動重試)"""
    chain = CHAINS[chain_id]
    paths = _get_paths(chain_id)
    ts = datetime.now().strftime('%H:%M:%S')
    print(f"[{ts}] ⬇️  [{chain['name']}] 開始下載餘額庫...")

    remote_size = 0
    try:
        head = requests.head(chain["url"], timeout=15)
        remote_size = int(head.headers.get("content-length", 0))
        if (remote_size > 0
                and os.path.exists(paths["gz"])
                and abs(os.path.getsize(paths["gz"]) - remote_size)
                < remote_size * 0.1):
            print("  ✅ 本地已有相符的壓縮檔，略過下載。")
            return True
    except Exception as e:
        print(f"  ⚠️ 無法取得遠端資訊: {e}")

    max_retries = 20
    for attempt in range(max_retries):
        try:
            local_size = os.path.getsize(paths["gz"]) if os.path.exists(paths["gz"]) else 0
            
            headers = {}
            mode = 'wb'
            if local_size > 0:
                headers['Range'] = f'bytes={local_size}-'
                mode = 'ab'

            resp = requests.get(chain["url"], headers=headers, stream=True, timeout=30)
            
            # 遠端不支援 Range 或本地檔案過大
            if resp.status_code == 416: 
                print("  ⚠️ 本地暫存檔異常，重新從零下載...")
                if os.path.exists(paths["gz"]):
                    os.remove(paths["gz"])
                continue
                
            resp.raise_for_status()
            
            total_content_length = int(resp.headers.get('content-length', 0))
            if resp.status_code == 206:  # Partial Content
                total_size = local_size + total_content_length
            else:
                total_size = total_content_length
                mode = 'wb'
                local_size = 0

            desc = f"  下載 {chain_id.upper()}"
            if attempt > 0:
                desc += f" (續傳重試 {attempt}/{max_retries})"

            with open(paths["gz"], mode) as f, tqdm(
                desc=desc,
                initial=local_size,
                total=total_size if total_size > 0 else remote_size,
                unit='B',
                unit_scale=True,
                unit_divisor=1024,
            ) as bar:
                for chunk in resp.iter_content(1024 * 1024):
                    if chunk:
                        f.write(chunk)
                        bar.update(len(chunk))
            
            # 下載完畢檢查是否真的完整
            final_size = os.path.getsize(paths["gz"])
            if total_size > 0 and final_size < total_size:
                raise Exception(f"未達預期大小 ({final_size}/{total_size})")
                
            print(f"  ✅ 下載完成！")
            return True
            
        except Exception as e:
            if "IncompleteRead" in str(e) or "ChunkedEncodingError" in str(e):
                print(f"\n  ⚠️ 網路傳輸中斷，準備斷點續傳...")
            else:
                print(f"\n  ⚠️ 下載發生異常: {e}")
            time.sleep(3)
            
    print(f"  ❌ 達到最大重試次數，下載失敗。")
    return False


def _extract(chain_id):
    """解壓縮 TSV 並提取地址"""
    paths = _get_paths(chain_id)
    if not os.path.exists(paths["gz"]):
        return False
    ts = datetime.now().strftime('%H:%M:%S')
    print(f"[{ts}] 📦 [{chain_id.upper()}] 解壓縮中...")
    try:
        with gzip.open(paths["gz"], 'rt', encoding='utf-8') as gz, \
             open(paths["txt"], 'w', encoding='utf-8') as txt:
            for line in tqdm(gz, desc=f"  解壓 {chain_id.upper()}"):
                parts = line.split('\t')
                if len(parts) >= 2 and parts[0] != "address":
                    txt.write(parts[0] + '\n')
        print(f"  ✅ 地址清單產生完成！")
        return True
    except Exception as e:
        print(f"  ❌ 解壓失敗: {e}")
        return False


def _build_bf(chain_id):
    """建構 Bloom Filter"""
    chain = CHAINS[chain_id]
    paths = _get_paths(chain_id)
    if not os.path.exists(paths["txt"]):
        return None
    ts = datetime.now().strftime('%H:%M:%S')
    print(f"[{ts}] 🧠 [{chain_id.upper()}] 建構 Bloom Filter...")

    bf = BloomFilter(
        capacity=chain["expected"], error_rate=ERROR_RATE
    )

    count = 0
    with open(paths["txt"], 'r', encoding='utf-8') as f:
        for line in tqdm(f, desc=f"  編譯 {chain_id.upper()}",
                         total=chain["expected"],
                         unit=" 地址"):
            addr = line.strip()
            if addr:
                bf.add(addr)
                count += 1
    print(f"  📊 共載入 {count:,} 個地址")

    with open(paths["bf"], 'wb') as f:
        bf.tofile(f)
    print(f"  ✅ Bloom Filter 已存檔！")
    return bf


def _full_update(chain_id):
    """完整更新流程: 下載 -> 解壓 -> 建構"""
    paths = _get_paths(chain_id)
    if not os.path.exists(paths["txt"]):
        if not os.path.exists(paths["gz"]):
            if not _download(chain_id):
                return None
        if not _extract(chain_id):
            # 解壓失敗，可能是下載不完整，刪掉損壞的 gz 重試
            print(f"  🔄 [{chain_id.upper()}] "
                  f"壓縮檔可能損壞，刪除後重新下載...")
            if os.path.exists(paths["gz"]):
                os.remove(paths["gz"])
            if not _download(chain_id):
                return None
            if not _extract(chain_id):
                return None

    bf = _build_bf(chain_id)

    # 清理中繼大型檔案
    for tmp in [paths["txt"], paths["gz"]]:
        if os.path.exists(tmp):
            os.remove(tmp)
    return bf


def _load_bf(chain_id):
    """從硬碟載入既有的 BF"""
    paths = _get_paths(chain_id)
    with open(paths["bf"], 'rb') as f:
        return BloomFilter.fromfile(f)


def _init_single_chain(chain_id):
    """初始化單條鏈的 Bloom Filter (含過期容錯)"""
    chain = CHAINS[chain_id]
    paths = _get_paths(chain_id)

    if os.path.exists(paths["bf"]):
        age = (time.time() - os.path.getmtime(paths["bf"])) / 86400
        if age > 3.0:
            print(f"🔄 [{chain_id.upper()}] BF 已超過 "
                  f"{age:.1f} 天，嘗試更新...")
            # 備份舊版
            try:
                shutil.copy2(paths["bf"], paths["bak"])
            except Exception:
                pass

            for f in [paths["bf"], paths["txt"], paths["gz"]]:
                if os.path.exists(f):
                    os.remove(f)

            bf = _full_update(chain_id)
            if bf is not None:
                if os.path.exists(paths["bak"]):
                    os.remove(paths["bak"])
                return bf
            else:
                print(f"  ⚠️ [{chain_id.upper()}] 更新失敗！"
                      f"沿用舊版繼續運行...")
                if os.path.exists(paths["bak"]):
                    shutil.move(paths["bak"], paths["bf"])
                    return _load_bf(chain_id)
                return None
        else:
            ts = datetime.now().strftime('%H:%M:%S')
            print(f"[{ts}] ⚡ [{chain['name']}] "
                  f"載入本地 BF ({age:.1f} 天前建立)")
            return _load_bf(chain_id)

    # 完全沒有 BF
    print(f"\n{'='*50}")
    print(f"🚀 [{chain['name']}] 初次建構資料庫...")
    print(f"{'='*50}")
    return _full_update(chain_id)


def load_cached_filters():
    """
    Phase 1: 載入本地所有 .bf (含過期的，先用舊版)。
    回傳: (filters_dict, pending_chain_id_list)
    pending 包含「完全沒有 BF」和「BF 已過期需更新」的鏈。
    """
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(HITS_DIR, exist_ok=True)

    filters = {}
    pending = []

    for cid, chain in CHAINS.items():
        paths = _get_paths(cid)
        if os.path.exists(paths["bf"]):
            age = (time.time() - os.path.getmtime(paths["bf"])
                   ) / 86400
            try:
                ts = datetime.now().strftime('%H:%M:%S')
                bf = _load_bf(cid)
                filters[cid] = bf
                if age <= 3.0:
                    print(f"[{ts}] ⚡ [{chain['name']}] "
                          f"秒載入 ({age:.1f} 天前建立)")
                else:
                    print(f"[{ts}] ⚡ [{chain['name']}] "
                          f"先用舊版 ({age:.1f} 天前)，"
                          f"排入背景更新")
                    pending.append(cid)
                continue
            except Exception as e:
                print(f"  ⚠️ [{cid.upper()}] 載入失敗: {e}")
        pending.append(cid)

    return filters, pending


def init_single_chain(chain_id):
    """
    Phase 2: 下載並建構單條鏈 (供外部逐一呼叫)。
    """
    return _init_single_chain(chain_id)


if __name__ == "__main__":
    f, p = load_cached_filters()
    print(f"\n已載入: {list(f.keys())}")
    print(f"待下載: {p}")

