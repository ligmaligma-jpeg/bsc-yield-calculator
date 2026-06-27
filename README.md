# BSC Yield Farming Calculator

Calculate APY/ROI for PancakeSwap, Biswap, and other BSC farms. Connect to the Binance Smart Chain via Web3, fetch pair reserves and volume data, and compute realistic farming returns.

## Features

- **PancakeSwap V2** support (router `0x10ED43C718714eb63d5aA57B78B54704E256024E`)
- **Real-time data** — fetches live reserves, volume, and fee data from BSC
- **Compounding APY** — daily, weekly, and monthly compounding projections
- **Safety score** — heuristic assessment of pair stability and risk
- **Colorful terminal output** — easy-to-read formatted results

## Requirements

- Python 3.8+
- See `requirements.txt` for dependencies

## Installation

```bash
git clone <your-repo-url>
cd bsc-yield-calculator
pip install -r requirements.txt
```

## Usage

```bash
python bot/calculator.py
```

You will be prompted to enter a token pair address or symbol. The calculator will:
1. Connect to the BSC RPC
2. Look up the pair reserves
3. Calculate liquidity, daily volume, 24h fees
4. Display APR and compounding APY figures
5. Show a safety score for the pair

### Example

```
💰 BSC Yield Farming Calculator
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Enter token pair address or symbol: 0x...
```

## Supported Farms

| Farm          | Router Address                                 |
|---------------|------------------------------------------------|
| PancakeSwap V2 | `0x10ED43C718714eb63d5aA57B78B54704E256024E` |

*(More to come)*

## Donations

If this tool helps you farm smarter, consider donating:

```
BSC (BEP-20): 0x6A3404e7fdeE519AaaB364E1C27Db07aa99Ec922
```

## License

MIT
