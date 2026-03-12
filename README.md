# 🚀 多鏈極速錢包離線碰撞器 (純 CPU 多進程版)

高度優化的加密貨幣助記詞與地址生成掃描工具。
支援 **7 條主鏈**，採用 Bloom Filter 離線架構 + 多核平行運算。
每個 24 詞助記詞同時推導 **12 個地址**，全部在本機記憶體中碰撞。

---

## 💎 支援的鏈與幣種

| 鏈 | 涵蓋代幣 | 地址格式 | 地址數/助記詞 |
|----|---------|---------|:---:|
| **BTC** | Bitcoin | `1...` / `3...` / `bc1q...` / `bc1p...` | 4 |
| **ETH** | ETH, USDT, USDC, SHIB, USDE, USD1 等 | `0x...` | 1 |
| **LTC** | Litecoin | `L...` / `M...` / `ltc1q...` | 3 |
| **DOGE** | Dogecoin | `D...` | 1 |
| **BCH** | Bitcoin Cash | `bitcoincash:q...` | 1 |
| **DASH** | Dash | `X...` | 1 |
| **ZEC** | Zcash (透明地址) | `t1...` | 1 |

> ETH 地址同時涵蓋所有 ERC-20 代幣（USDT/USDC/SHIB 等）與 BNB 智能鏈（BSC），因為它們共用同一個地址。

---

## 🛠 環境與執行方式




1. **啟動虛擬環境**：
   ```cmd
   conda activate coin_search
   ```
2. **安裝套件**：
   ```cmd
   pip install -r requirements.txt
   ```
3. **執行碰撞程式**：
   ```cmd
   python app.py
   ```
4. **安全終止**：按下 `Ctrl + C`，程式會安全關閉所有工人並印出總結。


# 如果不行可以嘗試
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 app.py
---

## 📂 資料夾結構

```
coin_wallet_search/
├── app.py                  # 主程式 (多進程碰撞引擎)
├── core_generator.py       # 多鏈地址生成器
├── offline_scanner.py      # 多鏈 Bloom Filter 管理器
├── requirements.txt
├── data/                   # 各鏈離線餘額庫 (按鏈分資料夾)
│   ├── btc/funded_addresses.bf
│   ├── eth/funded_addresses.bf
│   ├── ltc/funded_addresses.bf
│   ├── doge/funded_addresses.bf
│   ├── bch/funded_addresses.bf
│   ├── dash/funded_addresses.bf
│   └── zec/funded_addresses.bf
└── hits/                   # 命中結果 (按鏈分檔)
    ├── btc_hits.txt
    ├── eth_hits.txt
    ├── ltc_hits.txt
    ├── doge_hits.txt
    ├── bch_hits.txt
    ├── dash_hits.txt
    └── zec_hits.txt
```

---

## 📊 執行監控

每 30 秒自動輸出掃描進度：
```
[15:32:05] 📊 掃描狀態報告:
    掃描鏈數: 7 條
    已生成助記詞: 75,200
    已掃描地址數: 902,400
    💰 命中數: 0
    🚀 速度: 30,080.0 地址/秒
```

---

## 💰 命中結果

命中時終端機會噴出 🔥 警報，同時寫入 `hits/<鏈>_hits.txt`，記錄：
- 發現時間、發現程序 ID
- **24 詞助記詞**（最關鍵）
- 命中的精確地址
- 該助記詞在該鏈上推導出的所有地址

---

## ⚙️ 資料庫自動更新

- 餘額資料來源：[Blockchair](https://gz.blockchair.com/) 每日更新
- 程式自動管理：BF 模型超過 **3 天** 自動嘗試重新下載
- 容錯機制：若更新失敗，**自動沿用舊版** 繼續運行，不會中斷碰撞
- 初次執行：需從 Blockchair 下載 7 條鏈的餘額庫（約需數分鐘至數十分鐘）

---

## 🔧 最低系統需求

| 項目 | 需求 |
|------|-----|
| 記憶體 (RAM) | ≥ 512 MB 可用 |
| 硬碟空間 | ≥ 4 GB（初次建構時暫用，完成後僅佔 ~200 MB） |
| CPU | 任何可運行 Python 的處理器 |
| 網路 | 僅初次啟動需要（下載餘額庫），之後可完全離線 |