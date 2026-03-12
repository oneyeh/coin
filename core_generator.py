from bip_utils import (
    Bip39MnemonicGenerator, Bip39SeedGenerator,
    Bip39Languages, Bip39WordsNum,
    Bip44, Bip49, Bip84, Bip86,
    Bip44Coins, Bip49Coins, Bip84Coins, Bip86Coins,
    Bip44Changes,
)


def generate_wallet_data():
    """
    生成 24 詞助記詞並回傳包含多鏈地址的字典。
    純 CPU 密集型操作，無任何網路依賴。

    回傳格式:
    {
      "mnemonic": ...,
      "btc": [addr1, addr2, addr3, addr4],
      "eth": [addr],
      "ltc": [addr1, addr2, addr3],
      "doge": [addr],
      "bch": [addr],
      "dash": [addr],
      "zec": [addr],
    }
    """
    # 1. 生成 24 詞助記詞與種子
    mnemonic = Bip39MnemonicGenerator(
        Bip39Languages.ENGLISH
    ).FromWordsNumber(Bip39WordsNum.WORDS_NUM_24)
    seed = Bip39SeedGenerator(mnemonic).Generate()

    # 2. 推導各鏈地址
    def _derive(bip_cls, coin, account=0, index=0):
        return (bip_cls.FromSeed(seed, coin)
                .Purpose().Coin()
                .Account(account)
                .Change(Bip44Changes.CHAIN_EXT)
                .AddressIndex(index)
                .PublicKey().ToAddress())

    # === BTC (4 種格式) ===
    btc_addrs = [
        _derive(Bip44, Bip44Coins.BITCOIN),       # Legacy 1...
        _derive(Bip49, Bip49Coins.BITCOIN),       # Nested 3...
        _derive(Bip84, Bip84Coins.BITCOIN),       # Native bc1q...
        _derive(Bip86, Bip86Coins.BITCOIN),       # Taproot bc1p...
    ]

    # === ETH / BNB / ERC-20 (共用同一個 0x 地址) ===
    eth_addrs = [
        _derive(Bip44, Bip44Coins.ETHEREUM),
    ]

    # === LTC (3 種格式) ===
    ltc_addrs = [
        _derive(Bip44, Bip44Coins.LITECOIN),      # Legacy L...
        _derive(Bip49, Bip49Coins.LITECOIN),      # Nested M...
        _derive(Bip84, Bip84Coins.LITECOIN),      # Native ltc1q...
    ]

    # === DOGE ===
    doge_addrs = [
        _derive(Bip44, Bip44Coins.DOGECOIN),      # D...
    ]

    # === BCH ===
    bch_addrs = [
        _derive(Bip44, Bip44Coins.BITCOIN_CASH),  # bitcoincash:q...
    ]

    # === DASH ===
    dash_addrs = [
        _derive(Bip44, Bip44Coins.DASH),           # X...
    ]

    # === ZEC (Zcash 透明地址) ===
    zec_addrs = [
        _derive(Bip44, Bip44Coins.ZCASH),          # t1...
    ]

    return {
        "mnemonic": mnemonic,
        "btc": btc_addrs,
        "eth": eth_addrs,
        "ltc": ltc_addrs,
        "doge": doge_addrs,
        "bch": bch_addrs,
        "dash": dash_addrs,
        "zec": zec_addrs,
    }
