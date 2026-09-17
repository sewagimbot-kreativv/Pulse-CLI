"""Constants for Indonesian Stock Market (IDX)."""


# IDX Sector Classifications (JASICA)
IDX_SECTORS: dict[str, list[str]] = {
    "FINANCE": [
        "BBCA", "BBRI", "BMRI", "BBNI", "BBTN", "BRIS", "MEGA", "NISP",
        "BTPN", "BDMN", "BNGA", "BNLI", "PNBN", "BJBR", "BJTM", "ARTO",
        "BBYB", "NOBU", "BINA", "MCOR", "SDRA", "AGRO", "BMAS", "BBHI",
    ],
    "BANKING": [
        "BBCA", "BBRI", "BMRI", "BBNI", "BBTN", "BRIS", "MEGA", "NISP",
        "BTPN", "BDMN", "BNGA", "BNLI", "PNBN", "BJBR", "BJTM", "ARTO",
    ],
    "MINING": [
        "ADRO", "PTBA", "ITMG", "BUMI", "BYAN", "INDY", "HRUM", "DOID",
        "ANTM", "INCO", "TINS", "MDKA", "NICL", "NCKL", "MBMA", "ADMR",
        "MEDC", "GEMS", "BSSR", "MYOH", "KKGI",
    ],
    "COAL": [
        "ADRO", "PTBA", "ITMG", "BUMI", "BYAN", "INDY", "HRUM", "DOID",
        "GEMS", "BSSR", "MYOH", "KKGI", "MBAP", "TOBA",
    ],
    "NICKEL": [
        "ANTM", "INCO", "NICL", "NCKL", "MBMA",
    ],
    "CONSUMER": [
        "UNVR", "ICBP", "INDF", "MYOR", "KLBF", "HMSP", "GGRM", "SIDO",
        "ULTJ", "CPIN", "JPFA", "MAIN", "GOOD", "CLEO", "ADES",
    ],
    "TELCO": [
        "TLKM", "EXCL", "ISAT", "TOWR", "TBIG", "MTEL",
    ],
    "PROPERTY": [
        "BSDE", "CTRA", "SMRA", "PWON", "LPKR", "DILD", "ASRI", "APLN",
        "KIJA", "DMAS", "JRPT", "MKPI", "PPRO", "BEST",
    ],
    "INFRASTRUCTURE": [
        "JSMR", "PGAS", "WIKA", "WSKT", "PTPP", "ADHI", "WTON", "ACST",
        "TOTL", "NRCA", "WSBP",
    ],
    "PLANTATION": [
        "LSIP", "AALI", "SSMS", "SIMP", "SGRO", "TBLA", "SMAR", "DSNG",
        "PALM", "BWPT",
    ],
    "AUTOMOTIVE": [
        "ASII", "AUTO", "SMSM", "GJTL", "IMAS", "INDS",
    ],
    "TECHNOLOGY": [
        "GOTO", "BUKA", "EMTK", "DCII", "CASH",
    ],
    "HEALTHCARE": [
        "KLBF", "SIDO", "MIKA", "HEAL", "SILO", "PRDA",
    ],
    "RETAIL": [
        "AMRT", "MAPI", "ACES", "RALS", "LPPF", "ERAA", "MIDI",
    ],
}

# Flatten all tickers
ALL_TICKERS: set[str] = set()
for sector_tickers in IDX_SECTORS.values():
    ALL_TICKERS.update(sector_tickers)

# Major IDX Broker Codes
BROKER_CODES: dict[str, str] = {
    "AD": "OSO Sekuritas Indonesia",
    "AF": "Harita Kencana Sekuritas",
    "AG": "Kiwoom Sekuritas Indonesia",
    "AH": "Shinhan Sekuritas Indonesia",
    "AI": "UOB Kay Hian Sekuritas",
    "AK": "UBS Sekuritas Indonesia",
    "AO": "Erdikha Elit Sekuritas",
    "AP": "Pacific Sekuritas Indonesia",
    "AR": "Binaartha Sekuritas",
    "AT": "Phintraco Sekuritas",
    "AZ": "Sucor Sekuritas",
    "BB": "Verdhana Sekuritas Indonesia",
    "BF": "Inti Fikasa Sekuritas",
    "BK": "J.P. Morgan Sekuritas Indonesia",
    "BQ": "Korea Investment and Sekuritas Indonesia",
    "BR": "Trust Sekuritas",
    "BS": "Equity Sekuritas Indonesia",
    "CC": "Mandiri Sekuritas",
    "CD": "Mega Capital Sekuritas",
    "CP": "KB Valbury Sekuritas",
    "DD": "Makindo Sekuritas",
    "DH": "Sinarmas Sekuritas",
    "DP": "DBS Vickers Sekuritas Indonesia",
    "DR": "RHB Sekuritas Indonesia",
    "DU": "KAF Sekuritas Indonesia",
    "DX": "Bahana Sekuritas",
    "EL": "Evergreen Sekuritas Indonesia",
    "EP": "MNC Sekuritas",
    "ES": "Ekopital Sekuritas",
    "FO": "Forte Global Sekuritas",
    "FS": "Yuanta Sekuritas Indonesia",
    "FZ": "Waterfront Sekuritas Indonesia",
    "GA": "BNC Sekuritas Indonesia",
    "GI": "Webull Sekuritas Indonesia",
    "GR": "Panin Sekuritas Tbk",
    "HD": "KGI Sekuritas Indonesia",
    "HP": "Henan Putihrai Sekuritas",
    "IC": "Integrity Capital Sekuritas",
    "ID": "Anugerah Sekuritas Indonesia",
    "IF": "Samuel Sekuritas Indonesia",
    "IH": "Pacific 2000 Sekuritas",
    "II": "Danatama Makmur Sekuritas",
    "IN": "Investindo Nusantara Sekuritas",
    "IT": "Inti Teladan Sekuritas",
    "IU": "Indo Capital Sekuritas",
    "KI": "Ciptadana Sekuritas Asia",
    "KK": "Phillip Sekuritas Indonesia",
    "KZ": "CLSA Sekuritas Indonesia",
    "LG": "Trimegah Sekuritas Indonesia Tbk",
    "LS": "Reliance Sekuritas Indonesia Tbk",
    "MG": "Semesta Indovest Sekuritas",
    "MI": "Victoria Sekuritas Indonesia",
    "MU": "Minna Padi Investama Sekuritas Tbk",
    "NI": "BNI Sekuritas",
    "OD": "BRI Danareksa Sekuritas",
    "OK": "NET Sekuritas",
    "PC": "FAC Sekuritas Indonesia",
    "PD": "Indo Premier Sekuritas",
    "PF": "Danasakti Sekuritas Indonesia",
    "PG": "Panca Global Sekuritas",
    "PI": "Magenta Kapital Sekuritas Indonesia",
    "PO": "Pilarmas Investindo Sekuritas",
    "PP": "Aldiracita Sekuritas Indonesia",
    "QA": "Tuntun Sekuritas Indonesia",
    "RB": "Ina Sekuritas Indonesia",
    "RF": "Buana Capital Sekuritas",
    "RG": "Profindo Sekuritas Indonesia",
    "RO": "Pluang Maju Sekuritas",
    "RS": "Yulie Sekuritas Indonesia Tbk",
    "RX": "Macquarie Sekuritas Indonesia",
    "SA": "Elit Sukses Sekuritas",
    "SF": "Surya Fajar Sekuritas",
    "SH": "Artha Sekuritas Indonesia",
    "SQ": "BCA Sekuritas",
    "SS": "Supra Sekuritas Indonesia",
    "TF": "Universal Broker Indonesia Sekuritas",
    "TP": "OCBC Sekuritas Indonesia",
    "TS": "Dwidana Sakti Sekuritas",
    "XA": "NH Korindo Sekuritas Indonesia",
    "XC": "Ajaib Sekuritas Asia",
    "XL": "Stockbit Sekuritas Digital",
    "YB": "Yakin Bertumbuh Sekuritas",
    "YJ": "Lotus Andalan Sekuritas",
    "YO": "Amantara Securities",
    "YP": "Mirae Asset Sekuritas Indonesia",
    "YU": "CGS International Sekuritas Indonesia",
    "ZP": "Maybank Sekuritas Indonesia",
    "ZR": "Bumiputera Sekuritas",
}

# Major/Important Brokers to watch
MAJOR_BROKERS: dict[str, list[str]] = {
    "FOREIGN_BIG": ["AK", "BK", "ZP", "YU", "AI", "RX", "KZ", "CS", "MS", "BB", "ML"],
    "FOREIGN_MID": ["DX", "LG", "GR"],
    "LOCAL_BIG": ["CC", "OD", "NI", "IF", "SQ", "HP"],
    "RETAIL": ["YP", "PD", "XC", "BQ", "KK", "DR", "RG", "AZ", "KI", "XA", "YO", "XL"],
}

# Broker type classification
BROKER_TYPES: dict[str, str] = {
    "AK": "Asing",
    "BK": "Asing",
    "ZP": "Asing",
    "YU": "Asing",
    "AI": "Asing",
    "RX": "Asing",
    "KZ": "Asing",
    "CS": "Asing",
    "MS": "Asing",
    "BB": "Asing",
    "ML": "Asing",
    "DX": "Asing",
    "LG": "Lokal",
    "GR": "Lokal",
    "CC": "Lokal",
    "OD": "Lokal",
    "NI": "Lokal",
    "EP": "Lokal",
    "IF": "Lokal",
    "SQ": "Lokal",
    "TP": "Lokal",
    "YP": "Lokal",
    "PD": "Lokal",
    "XC": "Lokal",
    "BQ": "Lokal",
    "KK": "Lokal",
    "DR": "Lokal",
    "RG": "Lokal",
    "AZ": "Lokal",
    "KI": "Lokal",
    "XA": "Lokal",
    "XL": "Lokal",
}

# LQ45 Components (frequently updated)
LQ45_TICKERS: list[str] = [
    "ACES", "ADRO", "AMRT", "ANTM", "ASII", "BBCA", "BBNI", "BBRI",
    "BBTN", "BMRI", "BRPT", "BUKA", "CPIN", "EMTK", "EXCL", "GGRM",
    "GOTO", "HMSP", "ICBP", "INCO", "INDF", "INKP", "ISAT", "ITMG",
    "JPFA", "KLBF", "MAPI", "MDKA", "MEDC", "MIKA", "MNCN", "PGAS",
    "PTBA", "SMGR", "SRTG", "TBIG", "TINS", "TLKM", "TOWR", "TPIA",
    "UNTR", "UNVR", "WIKA", "WSKT",
]

# IDX30 Components
IDX30_TICKERS: list[str] = [
    "ADRO", "AMRT", "ANTM", "ASII", "BBCA", "BBNI", "BBRI", "BBTN",
    "BMRI", "BRPT", "CPIN", "EMTK", "EXCL", "GGRM", "ICBP", "INCO",
    "INDF", "ITMG", "KLBF", "MDKA", "PGAS", "PTBA", "SMGR", "TBIG",
    "TLKM", "TOWR", "TPIA", "UNTR", "UNVR",
]

# Trading hours (WIB - Jakarta time)
TRADING_HOURS = {
    "pre_opening": ("08:45", "09:00"),
    "session_1": ("09:00", "11:30"),
    "break": ("11:30", "13:30"),
    "session_2": ("13:30", "15:00"),
    "pre_closing": ("15:00", "15:10"),
    "post_trading": ("15:10", "16:00"),
}

# Price fractions (tick size) based on price level
PRICE_FRACTIONS: dict[tuple, int] = {
    (0, 200): 1,
    (200, 500): 2,
    (500, 2000): 5,
    (2000, 5000): 10,
    (5000, float("inf")): 25,
}

# Auto Rejection Limits (ARA/ARB)
AUTO_REJECTION = {
    "acceleration_board": {"up": 0.35, "down": 0.35},
    "development_board": {"up": 0.35, "down": 0.35},
    "main_board": {"up": 0.25, "down": 0.25},
    "ipo_day1": {"up": 0.50, "down": 0.50},
}
