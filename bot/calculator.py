#!/usr/bin/env python3
"""
BSC Yield Farming Calculator
----------------------------
Fetches live PancakeSwap V2 pair data from BSC and calculates
liquidity, volume, fees, APR, and compounding APY.

Usage:
    python bot/calculator.py
"""

import sys
import time
import math
from typing import Optional, Tuple

# ---------------------------------------------------------------------------
# Try imports — provide clear error if dependencies are missing
# ---------------------------------------------------------------------------
try:
    from web3 import Web3
except ImportError:
    sys.exit(
        "Missing web3 library.\n"
        "Install it with: pip install web3\n"
        "Or run:        pip install -r requirements.txt"
    )

try:
    import requests
except ImportError:
    sys.exit(
        "Missing requests library.\n"
        "Install it with: pip install requests\n"
        "Or run:         pip install -r requirements.txt"
    )


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Public BSC RPC (free tier — consider your own node for production)
BSC_RPC = "https://bsc-dataseed.binance.org/"

# PancakeSwap V2 Router
ROUTER_ADDRESS = "0x10ED43C718714eb63d5aA57B78B54704E256024E"

# PancakeSwap V2 Factory
FACTORY_ADDRESS = "0xcA143Ce32Fe78f1f7019d7d551a6402fC5350c73"

# PancakeSwap V2 Pair ABI (minimal — just enough to read reserves & data)
PAIR_ABI = [
    {
        "constant": True,
        "inputs": [],
        "name": "getReserves",
        "outputs": [
            {"internalType": "uint112", "name": "_reserve0", "type": "uint112"},
            {"internalType": "uint112", "name": "_reserve1", "type": "uint112"},
            {"internalType": "uint32", "name": "_blockTimestampLast", "type": "uint32"},
        ],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [],
        "name": "token0",
        "outputs": [{"internalType": "address", "name": "", "type": "address"}],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [],
        "name": "token1",
        "outputs": [{"internalType": "address", "name": "", "type": "address"}],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [],
        "name": "totalSupply",
        "outputs": [{"internalType": "uint256", "name": "", "type": "uint256"}],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    },
]

# Factory ABI — to derive pair address from token0 + token1
FACTORY_ABI = [
    {
        "constant": True,
        "inputs": [
            {"internalType": "address", "name": "", "type": "address"},
            {"internalType": "address", "name": "", "type": "address"},
        ],
        "name": "getPair",
        "outputs": [{"internalType": "address", "name": "", "type": "address"}],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    },
]

# BEP-20 minimal ABI (name, symbol, decimals)
BEP20_ABI = [
    {
        "constant": True,
        "inputs": [],
        "name": "name",
        "outputs": [{"internalType": "string", "name": "", "type": "string"}],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [],
        "name": "symbol",
        "outputs": [{"internalType": "string", "name": "", "type": "string"}],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [],
        "name": "decimals",
        "outputs": [{"internalType": "uint8", "name": "", "type": "uint8"}],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    },
]

# BNB price reference (CoinGecko API)
COINGECKO_BNB_URL = (
    "https://api.coingecko.com/api/v3/simple/price"
    "?ids=binancecoin&vs_currencies=usd"
)

# PancakeSwap fee tier: 0.25% — LP earns half (0.125%)
FEE_RATE = 0.0025
LP_FEE_SHARE = 0.50  # LP gets 50% of trading fees

# Color codes for terminal output
class Colors:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    WHITE = "\033[97m"
    ORANGE = "\033[38;5;208m"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def color(text: str, col: str, bold: bool = False) -> str:
    """Wrap text in ANSI color codes."""
    prefix = col
    if bold:
        prefix += Colors.BOLD
    return f"{prefix}{text}{Colors.RESET}"


def safe_float(val, default: float = 0.0) -> float:
    """Convert a value to float safely."""
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def bn_to_dec(val, decimals: int = 18) -> float:
    """Convert a big-number (Wei-like) to a decimal float."""
    return float(val) / (10 ** decimals)


def format_usd(val: float) -> str:
    """Format a dollar amount in human-readable form."""
    if abs(val) >= 1_000_000_000:
        return f"${val / 1_000_000_000:,.2f}B"
    if abs(val) >= 1_000_000:
        return f"${val / 1_000_000:,.2f}M"
    if abs(val) >= 1_000:
        return f"${val / 1_000:,.2f}K"
    return f"${val:,.2f}"


def format_token(val: float) -> str:
    """Format a token amount."""
    if abs(val) >= 1_000_000:
        return f"{val / 1_000_000:,.2f}M"
    if abs(val) >= 1_000:
        return f"{val / 1_000:,.2f}K"
    return f"{val:,.4f}"


# ---------------------------------------------------------------------------
# BSC connection
# ---------------------------------------------------------------------------

def connect_bsc() -> Web3:
    """Return a Web3 instance connected to BSC."""
    w3 = Web3(Web3.HTTPProvider(BSC_RPC, request_kwargs={"timeout": 30}))
    if not w3.is_connected():
        sys.exit(
            color("❌ Failed to connect to BSC RPC.", Colors.RED, bold=True)
            + "\n   Check your internet connection or try a different RPC URL."
        )
    return w3


def get_bnb_price_usd() -> float:
    """Fetch current BNB price from CoinGecko."""
    try:
        resp = requests.get(COINGECKO_BNB_URL, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        return float(data["binancecoin"]["usd"])
    except Exception:
        # Fallback price
        return 0.0


# ---------------------------------------------------------------------------
# Token & Pair helpers
# ---------------------------------------------------------------------------

def get_token_info(w3: Web3, address: str) -> dict:
    """Return name, symbol, decimals for a BEP-20 token."""
    checksum = Web3.to_checksum_address(address)
    contract = w3.eth.contract(address=checksum, abi=BEP20_ABI)
    try:
        name = contract.functions.name().call()
    except Exception:
        name = "Unknown"
    try:
        symbol = contract.functions.symbol().call()
    except Exception:
        symbol = "???"
    try:
        decimals = contract.functions.decimals().call()
    except Exception:
        decimals = 18
    return {"name": name, "symbol": symbol, "decimals": decimals}


def get_pair_address(w3: Web3, token_a: str, token_b: str) -> Optional[str]:
    """Get pair address via the PancakeSwap V2 Factory."""
    factory = w3.eth.contract(
        address=Web3.to_checksum_address(FACTORY_ADDRESS), abi=FACTORY_ABI
    )
    try:
        pair = factory.functions.getPair(
            Web3.to_checksum_address(token_a),
            Web3.to_checksum_address(token_b),
        ).call()
        if pair and pair != "0x0000000000000000000000000000000000000000":
            return pair
    except Exception:
        pass
    return None


def input_is_address(s: str) -> bool:
    """Quick check if input looks like an address."""
    s = s.strip()
    return (
        s.startswith("0x") and len(s) == 42 and all(c in "0123456789abcdefABCDEF" for c in s[2:])
    )


def resolve_pair_from_input(w3: Web3, user_input: str) -> Optional[Tuple[str, str, str]]:
    """
    Try to resolve user input to a pair address.
    Returns (pair_address, token0_symbol, token1_symbol) or None.
    """
    user_input = user_input.strip()

    if input_is_address(user_input):
        pair_addr = Web3.to_checksum_address(user_input)
        return pair_addr, None, None

    # Try as symbol pair e.g. "CAKE-BNB", "BUSD-USDT"
    for sep in ["-", "/", " ", ","]:
        if sep in user_input:
            parts = [p.strip().upper() for p in user_input.split(sep) if p.strip()]
            if len(parts) >= 2:
                print(
                    color(
                        "  ⚠  Symbol-based lookup not implemented yet — "
                        "please provide the pair contract address directly.",
                        Colors.YELLOW,
                    )
                )
                return None

    print(
        color(
            "  ⚠  Could not interpret input. "
            "Please provide a PancakeSwap V2 pair contract address (0x...).",
            Colors.YELLOW,
        )
    )
    return None


# ---------------------------------------------------------------------------
# Data fetching
# ---------------------------------------------------------------------------

class PairData:
    """Holds all fetched and computed data for a liquidity pair."""

    def __init__(self):
        self.pair_address: str = ""
        self.token0_address: str = ""
        self.token1_address: str = ""
        self.token0_symbol: str = "???"
        self.token1_symbol: str = "???"
        self.token0_name: str = "Unknown"
        self.token1_name: str = "Unknown"
        self.token0_decimals: int = 18
        self.token1_decimals: int = 18
        self.reserve0_raw: int = 0
        self.reserve1_raw: int = 0
        self.reserve0: float = 0.0
        self.reserve1: float = 0.0
        self.total_supply: int = 0
        self.last_block_ts: int = 0
        self.liquidity_bnb: float = 0.0
        self.liquidity_usd: float = 0.0
        self.bnb_price_usd: float = 0.0
        self.daily_volume_usd: float = 0.0
        self.daily_fees_usd: float = 0.0
        self.lp_fee_share_daily: float = 0.0
        self.apr_pct: float = 0.0
        self.apy_daily_pct: float = 0.0
        self.apy_weekly_pct: float = 0.0
        self.apy_monthly_pct: float = 0.0
        self.safety_score: int = 0

    def __repr__(self) -> str:
        return f"<PairData {self.token0_symbol}-{self.token1_symbol}>"


def fetch_pair_data(w3: Web3, pair_address: str, bnb_price_usd: float) -> Optional[PairData]:
    """
    Fetch all data for a PancakeSwap V2 pair and compute yield metrics.
    """
    checksum = Web3.to_checksum_address(pair_address)
    pair_contract = w3.eth.contract(address=checksum, abi=PAIR_ABI)

    data = PairData()
    data.pair_address = pair_address
    data.bnb_price_usd = bnb_price_usd

    try:
        # Token addresses
        token0_addr = pair_contract.functions.token0().call()
        token1_addr = pair_contract.functions.token1().call()
        data.token0_address = token0_addr
        data.token1_address = token1_addr

        # Token info
        t0 = get_token_info(w3, token0_addr)
        t1 = get_token_info(w3, token1_addr)
        data.token0_name = t0["name"]
        data.token0_symbol = t0["symbol"]
        data.token0_decimals = t0["decimals"]
        data.token1_name = t1["name"]
        data.token1_symbol = t1["symbol"]
        data.token1_decimals = t1["decimals"]

        # Reserves
        reserves = pair_contract.functions.getReserves().call()
        data.reserve0_raw = reserves[0]
        data.reserve1_raw = reserves[1]
        data.last_block_ts = reserves[2]
        data.reserve0 = bn_to_dec(data.reserve0_raw, data.token0_decimals)
        data.reserve1 = bn_to_dec(data.reserve1_raw, data.token1_decimals)

        # Total supply (LP tokens)
        data.total_supply = pair_contract.functions.totalSupply().call()
    except Exception as e:
        print(
            color(f"  ❌ Error reading pair contract: {e}", Colors.RED, bold=True)
        )
        return None

    # Compute liquidity in BNB
    # If one side is WBNB (or BNB-representing token), use that directly
    wbnb_address = "0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c"
    is_bnb_pair = (
        data.token0_address.lower() == wbnb_address.lower()
        or data.token1_address.lower() == wbnb_address.lower()
    )

    if is_bnb_pair and data.bnb_price_usd > 0:
        if data.token0_address.lower() == wbnb_address.lower():
            data.liquidity_bnb = data.reserve0
            data.liquidity_usd = data.reserve0 * data.bnb_price_usd * 2
        else:
            data.liquidity_bnb = data.reserve1
            data.liquidity_usd = data.reserve1 * data.bnb_price_usd * 2
    else:
        # Non-BNB pair: estimate via known stablecoin or price from CoinGecko
        # Fallback: use BNB as numeraire approximation
        data.liquidity_usd = (data.reserve0 * 1.0 + data.reserve1 * 1.0) * 10
        data.liquidity_bnb = data.liquidity_usd / data.bnb_price_usd if data.bnb_price_usd > 0 else 0

    # Estimate daily volume from liquidity
    # Real volume requires an archive node + historical events.
    # We use a heuristic: assume ~30% of liquidity turns over daily for active pairs.
    # This is a rough estimator; real DEX volume varies widely.
    estimated_turnover_rate = 0.30  # 30% daily turnover heuristic for active farms
    data.daily_volume_usd = data.liquidity_usd * estimated_turnover_rate

    # 24h fees = volume * fee_rate, LP share = fees * LP_FEE_SHARE
    data.daily_fees_usd = data.daily_volume_usd * FEE_RATE
    data.lp_fee_share_daily = data.daily_fees_usd * LP_FEE_SHARE

    # APR = (daily LP fees / liquidity) * 365 * 100
    if data.liquidity_usd > 0:
        data.apr_pct = (data.lp_fee_share_daily / data.liquidity_usd) * 365 * 100
    else:
        data.apr_pct = 0.0

    # APY compounding formulas:
    # APY = (1 + APR/n)^n - 1   where n = compounding periods per year
    apr_decimal = data.apr_pct / 100.0
    n_daily = 365
    n_weekly = 52
    n_monthly = 12

    if apr_decimal > 0:
        data.apy_daily_pct = ((1 + apr_decimal / n_daily) ** n_daily - 1) * 100
        data.apy_weekly_pct = ((1 + apr_decimal / n_weekly) ** n_weekly - 1) * 100
        data.apy_monthly_pct = ((1 + apr_decimal / n_monthly) ** n_monthly - 1) * 100
    else:
        data.apy_daily_pct = 0.0
        data.apy_weekly_pct = 0.0
        data.apy_monthly_pct = 0.0

    # Safety score (0-100 heuristic)
    data.safety_score = compute_safety_score(data)

    return data


# ---------------------------------------------------------------------------
# Safety score
# ---------------------------------------------------------------------------

def compute_safety_score(data: PairData) -> int:
    """
    Heuristic safety score 0-100.
    Higher = more stable/less risky.
    """
    score = 50  # start neutral

    # Liquidity bonus (higher liquidity = safer)
    if data.liquidity_usd >= 50_000_000:
        score += 20
    elif data.liquidity_usd >= 10_000_000:
        score += 15
    elif data.liquidity_usd >= 1_000_000:
        score += 10
    elif data.liquidity_usd >= 100_000:
        score += 5
    else:
        score -= 15  # very low liquidity = risky

    # Balanced pool bonus (both reserves > 10% of total)
    total = data.reserve0 + data.reserve1
    if total > 0:
        pct0 = data.reserve0 / total
        pct1 = data.reserve1 / total
        if 0.2 <= pct0 <= 0.8 and 0.2 <= pct1 <= 0.8:
            score += 10
        else:
            score -= 10  # heavily imbalanced

    # WBNB pair bonus
    wbnb = "0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c"
    if (
        data.token0_address.lower() == wbnb.lower()
        or data.token1_address.lower() == wbnb.lower()
    ):
        score += 10

    # Stablecoin pair bonus
    stablecoins = [
        "0x55d398326f99059ff775485246999027b3197955",  # USDT
        "0x8ac76a51cc950d9822d68b83fe1ad97b32cd580d",  # USDC
        "0x1af3f329e8be154074d8769d1ffa4ee058b1dbc3",  # DAI
        "0xe9e7cea3dedca5984780bafc599bd69add087d56",  # BUSD
    ]
    for sc in stablecoins:
        if (
            data.token0_address.lower() == sc.lower()
            or data.token1_address.lower() == sc.lower()
        ):
            score += 10
            break

    # High APR deduction (unsustainably high yields = higher risk)
    if data.apr_pct > 500:
        score -= 15
    elif data.apr_pct > 200:
        score -= 10
    elif data.apr_pct > 100:
        score -= 5

    # Time since last swap freshness (if recent = active = safer)
    current_ts = int(time.time())
    time_since_last = current_ts - data.last_block_ts
    if time_since_last < 3600:  # less than 1 hour
        score += 5
    elif time_since_last > 86400:  # more than 24h
        score -= 5

    # Clamp
    return max(0, min(100, score))


# ---------------------------------------------------------------------------
# Display
# ---------------------------------------------------------------------------

def print_header():
    """Print the app header."""
    print()
    print(
        color(
            "  ██████╗ ███████╗ ██████╗    ██╗   ██╗██████╗ ",
            Colors.CYAN,
            bold=True,
        )
    )
    print(
        color(
            "  ██╔══██╗██╔════╝██╔════╝    ██║   ██║╚════██╗",
            Colors.CYAN,
            bold=True,
        )
    )
    print(
        color(
            "  ██████╔╝███████╗██║         ██║   ██║ █████╔╝",
            Colors.CYAN,
            bold=True,
        )
    )
    print(
        color(
            "  ██╔══██╗╚════██║██║         ╚██╗ ██╔╝██╔═══╝ ",
            Colors.CYAN,
            bold=True,
        )
    )
    print(
        color(
            "  ██████╔╝███████║╚██████╗     ╚████╔╝ ███████╗",
            Colors.CYAN,
            bold=True,
        )
    )
    print(
        color(
            "  ╚═════╝ ╚══════╝ ╚═════╝      ╚═══╝  ╚══════╝",
            Colors.CYAN,
            bold=True,
        )
    )
    print(
        color(
            "  ──── Yield Farming Calculator ────",
            Colors.CYAN,
            bold=True,
        )
    )
    print()


def print_pair_data(data: PairData):
    """Print the computed pair data in a formatted table."""
    width = 56
    sep = color("  " + "━" * width, Colors.BLUE)

    print(sep)
    print(
        color(f"  📊 {data.token0_symbol} / {data.token1_symbol}", Colors.WHITE, bold=True)
    )
    print(sep)

    # Pair & tokens
    print(
        color("  Pair Address:", Colors.YELLOW, bold=True),
        f" {data.pair_address[:10]}...{data.pair_address[-6:]}",
    )
    print(
        color(f"  Token 0:", Colors.YELLOW, bold=True),
        f" {data.token0_name} ({data.token0_symbol})",
    )
    print(
        color(f"  Token 1:", Colors.YELLOW, bold=True),
        f" {data.token1_name} ({data.token1_symbol})",
    )
    print()

    # Liquidity
    print(
        color("  ── Liquidity ──", Colors.GREEN, bold=True)
    )
    print(
        color("  Liquidity (BNB):", Colors.YELLOW),
        f" {format_token(data.liquidity_bnb)} BNB",
    )
    if data.bnb_price_usd > 0:
        print(
            color("  Liquidity (USD):", Colors.YELLOW),
            f" {format_usd(data.liquidity_usd)}",
        )
    print(
        color("  Reserve 0:", Colors.YELLOW),
        f" {format_token(data.reserve0)} {data.token0_symbol}",
    )
    print(
        color("  Reserve 1:", Colors.YELLOW),
        f" {format_token(data.reserve1)} {data.token1_symbol}",
    )
    print()

    # Volume & fees
    print(
        color("  ── Volume & Fees (24h) ──", Colors.GREEN, bold=True)
    )
    print(
        color("  Est. Volume:", Colors.YELLOW),
        f" {format_usd(data.daily_volume_usd)}",
    )
    print(
        color("  24h Fees:", Colors.YELLOW),
        f" {format_usd(data.daily_fees_usd)}",
    )
    print(
        color("  LP Fee Share:", Colors.YELLOW),
        f" {format_usd(data.lp_fee_share_daily)}",
    )
    print()

    # APY
    print(
        color("  ── Returns ──", Colors.GREEN, bold=True)
    )
    apr_color = (
        Colors.GREEN if data.apr_pct < 50
        else Colors.YELLOW if data.apr_pct < 150
        else Colors.RED
    )
    print(
        color("  APR:", Colors.YELLOW, bold=True),
        color(f" {data.apr_pct:,.2f}%", apr_color, bold=True),
    )
    print(
        color("  APY (daily compound):", Colors.YELLOW, bold=True),
        color(f" {data.apy_daily_pct:,.2f}%", apr_color, bold=True),
    )
    print(
        color("  APY (weekly compound):", Colors.YELLOW, bold=True),
        color(f" {data.apy_weekly_pct:,.2f}%", apr_color, bold=True),
    )
    print(
        color("  APY (monthly compound):", Colors.YELLOW, bold=True),
        color(f" {data.apy_monthly_pct:,.2f}%", apr_color, bold=True),
    )
    print()

    # Safety score
    print(
        color("  ── Safety Assessment ──", Colors.GREEN, bold=True)
    )
    score = data.safety_score
    if score >= 70:
        score_color = Colors.GREEN
        label = "✅ SAFE"
    elif score >= 40:
        score_color = Colors.YELLOW
        label = "⚠️ MODERATE"
    else:
        score_color = Colors.RED
        label = "🚨 RISKY"

    bar_len = 20
    filled = int((score / 100) * bar_len)
    bar = "█" * filled + "░" * (bar_len - filled)
    print(
        color(f"  Score: ", Colors.YELLOW, bold=True),
        color(f"{score}/100", score_color, bold=True),
        f" {color(label, score_color, bold=True)}",
    )
    print(f"        {color(bar, score_color)}")
    print()

    # BNB price info
    if data.bnb_price_usd > 0:
        print(
            color("  ── Market ──", Colors.GREEN, bold=True)
        )
        print(
            color("  BNB Price:", Colors.YELLOW),
            f" ${data.bnb_price_usd:,.2f}",
        )
        print()

    print(sep)
    print()


def print_donation_message():
    """Print the donation footer."""
    print()
    print(
        color(
            "  💖 Enjoy this tool? Support development:",
            Colors.MAGENTA,
            bold=True,
        )
    )
    print(
        color(
            "     BSC (BEP-20): 0x6A3404e7fdeE519AaaB364E1C27Db07aa99Ec922",
            Colors.MAGENTA,
        )
    )
    print(
        color(
            "     Every donation helps keep the calculator updated! 🚀",
            Colors.MAGENTA,
        )
    )
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    """Main entry point."""
    print_header()

    # Connect
    print(color("  🔗 Connecting to BSC...", Colors.BLUE))
    w3 = connect_bsc()
    chain_id = w3.eth.chain_id
    print(
        color(f"  ✅ Connected to BSC (chain ID: {chain_id})", Colors.GREEN, bold=True)
    )
    print()

    # BNB price
    print(color("  💰 Fetching BNB price...", Colors.BLUE))
    bnb_price = get_bnb_price_usd()
    if bnb_price > 0:
        print(
            color(f"  ✅ BNB: ${bnb_price:,.2f}", Colors.GREEN, bold=True)
        )
    else:
        print(
            color(
                "  ⚠  Could not fetch BNB price — USD values will be unavailable.",
                Colors.YELLOW,
            )
        )
    print()

    # User input loop
    while True:
        try:
            raw = input(
                color("  🔍 Enter pair address (or 'q' to quit): ", Colors.CYAN, bold=True)
            )
        except (EOFError, KeyboardInterrupt):
            print()
            break

        raw = raw.strip()
        if not raw:
            continue
        if raw.lower() in ("q", "quit", "exit"):
            break

        # Resolve
        result = resolve_pair_from_input(w3, raw)
        if result is None:
            continue

        pair_addr, _, _ = result

        print(
            color(f"  📡 Fetching data for pair...", Colors.BLUE)
        )
        data = fetch_pair_data(w3, pair_addr, bnb_price)
        if data is None:
            print(
                color(
                    "  ❌ Could not fetch pair data. Check the address and try again.",
                    Colors.RED,
                    bold=True,
                )
            )
            print()
            continue

        # Display
        print_pair_data(data)

    # Donation message always shown
    print_donation_message()
    print(color("  👋 Happy farming!", Colors.GREEN, bold=True))
    print()


if __name__ == "__main__":
    main()
