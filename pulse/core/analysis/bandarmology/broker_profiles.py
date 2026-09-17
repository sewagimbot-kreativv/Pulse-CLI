"""Broker profiling and classification for bandarmology analysis."""

from enum import Enum
from typing import Optional

from pydantic import BaseModel


class BrokerProfile(str, Enum):
    """Broker profile classification."""

    SMART_MONEY_FOREIGN = "Smart Money Foreign"  # Institusi asing besar
    BANDAR_GORENGAN = "Bandar/Gorengan"  # Sering goreng saham
    RETAIL = "Retail"  # Platform retail
    LOCAL_INSTITUTIONAL = "Local Institutional"  # Institusi lokal
    MARKET_MAKER = "Market Maker"  # Biasa di 2 sisi
    UNKNOWN = "Unknown"


class BrokerInfo(BaseModel):
    """Information about a broker."""

    code: str
    name: str
    profile: BrokerProfile
    weight: float = 1.0  # Scoring weight
    description: Optional[str] = None


# Accurate Broker Profile Classification
# Based on market behavior and typical trading patterns

BROKER_PROFILES = {
    # =========================================================================
    # SMART MONEY FOREIGN - Institusi asing besar, murni big funds
    # AK (UBS), BK (JPMorgan), ZP (Maybank), YU (CGS), AI (UOB), RX (Macquarie),
    # KZ (CLSA), CS (Credit Suisse), MS (Morgan Stanley)
    # =========================================================================
    "SMART_MONEY_FOREIGN": {
        "codes": ["AK", "BK", "ZP", "YU", "AI", "RX", "KZ", "CS", "MS", "BB", "ML"],
        "names": {
            "AK": "UBS Sekuritas Indonesia",
            "BK": "J.P. Morgan Sekuritas Indonesia",
            "ZP": "Maybank Sekuritas Indonesia",
            "YU": "CGS International Sekuritas Indonesia",
            "AI": "UOB Kay Hian Sekuritas",
            "RX": "Macquarie Sekuritas Indonesia",
            "KZ": "CLSA Sekuritas Indonesia",
            "CS": "Credit Suisse Sekuritas Indonesia",
            "MS": "Morgan Stanley Sekuritas Indonesia",
            "BB": "Verdhana Sekuritas Indonesia",
            "ML": "Merrill Lynch Sekuritas",
        },
        "weight": 1.5,  # Higher weight in scoring - most reliable signal
        "description": "Institusi asing besar, big funds & pension funds. Strong directional signal.",
    },
    # =========================================================================
    # BANDAR / GORENGAN - Sering terlibat pump & dump & akumulasi terpusat lokal
    # =========================================================================
    "BANDAR_GORENGAN": {
        "codes": ["SQ", "MG", "EP"],
        "names": {
            "SQ": "BCA Sekuritas",
            "MG": "Semesta Indovest Sekuritas",
            "EP": "MNC Sekuritas",
        },
        "weight": 0.8,  # Lower trust weight
        "description": "Sering terlibat gorengan & akumulasi terpusat. Watch for distribution patterns.",
    },
    # =========================================================================
    # RETAIL - Platform investor ritel
    # YP, BQ, KK, DR, PD, KI, YO, XC, RG, XL (Stockbit - platform ritel)
    # =========================================================================
    "RETAIL": {
        "codes": ["PD", "KI", "YO", "YP", "XC", "XL", "BQ", "KK", "DR", "RG", "AZ", "XA"],
        "names": {
            "PD": "Indo Premier (IPOT)",
            "KI": "Phintraco Sekuritas",
            "YO": "Yuanta Sekuritas",
            "YP": "Mirae Asset Sekuritas",
            "XC": "Ajaib Sekuritas",
            "XL": "Stockbit Sekuritas",
            "BQ": "Korea Investment and Sekuritas",
            "KK": "Phillip Sekuritas Indonesia",
            "DR": "RHB Sekuritas Indonesia",
            "RG": "Profindo Sekuritas Indonesia",
            "AZ": "Sucor Sekuritas",
            "XA": "Woori Korindo Sekuritas",
        },
        "weight": 0.5,  # Contrarian indicator - retail often wrong
        "description": "Retail platforms & mass accounts. Often late or crowd sentiment.",
    },
    # =========================================================================
    # LOCAL INSTITUTIONAL - Institusi lokal
    # Dana kelolaan besar, more informed than retail
    # =========================================================================
    "LOCAL_INSTITUTIONAL": {
        "codes": ["CC", "NI", "OD", "LG", "IF", "GR", "DH", "RF", "HP"],
        "names": {
            "CC": "Mandiri Sekuritas",
            "NI": "BNI Sekuritas",
            "OD": "Danareksa Sekuritas",
            "LG": "Trimegah Sekuritas",
            "IF": "Samuel Sekuritas",
            "GR": "Panin Sekuritas",
            "DH": "Sinarmas Sekuritas",
            "RF": "Buana Sekuritas",
            "HP": "Henan Putihrai",
        },
        "weight": 1.0,  # Normal weight
        "description": "Local institutional brokers. Managed funds, pension, insurance.",
    },
    # =========================================================================
    # MARKET MAKER - Sering di kedua sisi
    # Net position matters more than gross volume
    # =========================================================================
    "MARKET_MAKER": {
        "codes": ["CP"],
        "names": {
            "CP": "KB Valbury Sekuritas",
        },
        "weight": 0.7,  # Net position matters more
        "description": "Market makers. Often on both sides. Watch net position.",
    },
}


# Flat lookup: broker_code -> profile
BROKER_CODE_TO_PROFILE: dict[str, BrokerProfile] = {}
BROKER_CODE_TO_NAME: dict[str, str] = {}
BROKER_CODE_TO_WEIGHT: dict[str, float] = {}

# Build lookup tables from BROKER_PROFILES
_profile_mapping = {
    "SMART_MONEY_FOREIGN": BrokerProfile.SMART_MONEY_FOREIGN,
    "BANDAR_GORENGAN": BrokerProfile.BANDAR_GORENGAN,
    "RETAIL": BrokerProfile.RETAIL,
    "LOCAL_INSTITUTIONAL": BrokerProfile.LOCAL_INSTITUTIONAL,
    "MARKET_MAKER": BrokerProfile.MARKET_MAKER,
}

for profile_key, profile_data in BROKER_PROFILES.items():
    profile_enum = _profile_mapping.get(profile_key, BrokerProfile.UNKNOWN)

    for code in profile_data["codes"]:
        BROKER_CODE_TO_PROFILE[code] = profile_enum
        BROKER_CODE_TO_NAME[code] = profile_data["names"].get(code, code)
        BROKER_CODE_TO_WEIGHT[code] = profile_data["weight"]


class BrokerProfiler:
    """Utility class for broker profiling."""

    def __init__(self):
        self.profiles = BROKER_PROFILES
        self.code_to_profile = BROKER_CODE_TO_PROFILE
        self.code_to_name = BROKER_CODE_TO_NAME
        self.code_to_weight = BROKER_CODE_TO_WEIGHT

    def get_profile(self, broker_code: str) -> BrokerProfile:
        """Get profile for a broker code."""
        return self.code_to_profile.get(broker_code.upper(), BrokerProfile.UNKNOWN)

    def get_name(self, broker_code: str) -> str:
        """Get full name for a broker code."""
        return self.code_to_name.get(broker_code.upper(), broker_code)

    def get_weight(self, broker_code: str) -> float:
        """Get scoring weight for a broker code."""
        return self.code_to_weight.get(broker_code.upper(), 1.0)

    def get_broker_info(self, broker_code: str) -> BrokerInfo:
        """Get complete broker info."""
        code = broker_code.upper()
        return BrokerInfo(
            code=code,
            name=self.get_name(code),
            profile=self.get_profile(code),
            weight=self.get_weight(code),
        )

    def is_smart_money(self, broker_code: str) -> bool:
        """Check if broker is smart money foreign."""
        return self.get_profile(broker_code) == BrokerProfile.SMART_MONEY_FOREIGN

    def is_bandar(self, broker_code: str) -> bool:
        """Check if broker is bandar/gorengan."""
        return self.get_profile(broker_code) == BrokerProfile.BANDAR_GORENGAN

    def is_retail(self, broker_code: str) -> bool:
        """Check if broker is retail platform."""
        return self.get_profile(broker_code) == BrokerProfile.RETAIL

    def is_institutional(self, broker_code: str) -> bool:
        """Check if broker is local institutional."""
        return self.get_profile(broker_code) == BrokerProfile.LOCAL_INSTITUTIONAL

    def is_market_maker(self, broker_code: str) -> bool:
        """Check if broker is market maker."""
        return self.get_profile(broker_code) == BrokerProfile.MARKET_MAKER

    def get_codes_by_profile(self, profile: BrokerProfile) -> list[str]:
        """Get all broker codes for a specific profile."""
        profile_key_map = {
            BrokerProfile.SMART_MONEY_FOREIGN: "SMART_MONEY_FOREIGN",
            BrokerProfile.BANDAR_GORENGAN: "BANDAR_GORENGAN",
            BrokerProfile.RETAIL: "RETAIL",
            BrokerProfile.LOCAL_INSTITUTIONAL: "LOCAL_INSTITUTIONAL",
            BrokerProfile.MARKET_MAKER: "MARKET_MAKER",
        }
        key = profile_key_map.get(profile)
        if key and key in self.profiles:
            return self.profiles[key]["codes"]
        return []

    def classify_brokers(self, broker_codes: list[str]) -> dict[BrokerProfile, list[str]]:
        """Classify a list of broker codes by profile."""
        result: dict[BrokerProfile, list[str]] = {p: [] for p in BrokerProfile}
        for code in broker_codes:
            profile = self.get_profile(code)
            result[profile].append(code)
        return result
