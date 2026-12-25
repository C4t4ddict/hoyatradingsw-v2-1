"""Replay Phase 43's frozen rules with futures-only and multiplier contracts."""
from research.carry_perp_universe import DEST, manifest, market
from research.carry_pullback import run


if __name__ == "__main__":
    run(44, DEST, manifest(), market)
