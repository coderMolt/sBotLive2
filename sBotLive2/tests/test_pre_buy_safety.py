"""Tests for pre-buy token investigation logic."""
from __future__ import annotations
import asyncio
import sys
import os
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.models import TokenMeta
from core.state import TOKENS_META
from services.safety import pre_buy_check


class TestPreBuyCheck(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        TOKENS_META.clear()

    def tearDown(self):
        TOKENS_META.clear()

    # ── Missing metadata ──
    async def test_rejects_unknown_mint(self):
        safe, reason = await pre_buy_check("nonexistent")
        self.assertFalse(safe)
        self.assertEqual(reason, "no_metadata")

    # ── Token already enriched, safe ──
    async def test_passes_safe_token(self):
        TOKENS_META["AAA"] = TokenMeta(mint="AAA", name="SafeCoin", score_norm=30.0, total_liquidity=5000.0)
        safe, reason = await pre_buy_check("AAA", max_score=80, min_liq=100)
        self.assertTrue(safe)
        self.assertEqual(reason, "ok")

    # ── High risk score rejected ──
    async def test_rejects_high_risk_score(self):
        TOKENS_META["BBB"] = TokenMeta(mint="BBB", name="RiskyCoin", score_norm=90.0, total_liquidity=5000.0)
        safe, reason = await pre_buy_check("BBB", max_score=80, min_liq=0)
        self.assertFalse(safe)
        self.assertIn("risky_score", reason)

    # ── Low liquidity rejected ──
    async def test_rejects_low_liquidity(self):
        TOKENS_META["CCC"] = TokenMeta(mint="CCC", name="LowLiq", score_norm=20.0, total_liquidity=50.0)
        safe, reason = await pre_buy_check("CCC", max_score=80, min_liq=500)
        self.assertFalse(safe)
        self.assertIn("low_liq", reason)

    # ── Score at boundary passes ──
    async def test_score_at_threshold_passes(self):
        TOKENS_META["DDD"] = TokenMeta(mint="DDD", name="BorderCoin", score_norm=80.0, total_liquidity=1000.0)
        safe, reason = await pre_buy_check("DDD", max_score=80, min_liq=0)
        self.assertTrue(safe)

    # ── Fetches rugcheck for un-enriched tokens ──
    @patch("services.safety.rugcheck_report", new_callable=AsyncMock)
    @patch("services.safety.update_meta_from_rugcheck")
    async def test_fetches_rugcheck_if_not_enriched(self, mock_update, mock_rugcheck):
        TOKENS_META["EEE"] = TokenMeta(mint="EEE")  # name="Unknown", score_norm=0
        mock_rugcheck.return_value = {"tokenMeta": {"name": "NewCoin"}, "score": 25}
        # After update_meta_from_rugcheck, simulate the meta being updated
        def side_effect(mint, rep):
            TOKENS_META[mint].name = "NewCoin"
            TOKENS_META[mint].score_norm = 25.0
        mock_update.side_effect = side_effect

        safe, reason = await pre_buy_check("EEE", max_score=80, min_liq=0)
        mock_rugcheck.assert_awaited_once_with("EEE")
        mock_update.assert_called_once()
        self.assertTrue(safe)

    # ── max_score=100 means no score filtering ──
    async def test_max_score_100_no_filtering(self):
        TOKENS_META["FFF"] = TokenMeta(mint="FFF", name="AnyCoin", score_norm=99.0, total_liquidity=0.0)
        safe, reason = await pre_buy_check("FFF", max_score=100, min_liq=0)
        self.assertTrue(safe)

    # ── Score of 0 (safest) should not trigger re-fetch ──
    @patch("services.safety.rugcheck_report", new_callable=AsyncMock)
    async def test_score_zero_already_enriched(self, mock_rugcheck):
        TOKENS_META["GGG"] = TokenMeta(mint="GGG", name="SafestCoin", score_norm=0.0, total_liquidity=100.0)
        safe, reason = await pre_buy_check("GGG", max_score=80, min_liq=0)
        mock_rugcheck.assert_not_awaited()
        self.assertTrue(safe)


class TestAutoBuyPreBuySafety(unittest.TestCase):

    def setUp(self):
        TOKENS_META.clear()

    def tearDown(self):
        TOKENS_META.clear()

    def test_rank_candidates_skips_unenriched_when_safety_on(self):
        from strategy.auto_buy import _rank_candidates, AUTO_CFG
        from core.state import TOKENS_RT
        from core.models import TokenRuntime

        AUTO_CFG["pre_buy_safety"] = True
        AUTO_CFG["min_buy_count"] = 0
        AUTO_CFG["min_buy_ratio"] = 0.0

        # Un-enriched token: should be skipped
        TOKENS_META["unenriched"] = TokenMeta(mint="unenriched")
        TOKENS_RT["unenriched"] = TokenRuntime(price_usd=1.0, buy_count=10, sell_count=5, buy_ratio=0.7)

        # Enriched token: should be included
        TOKENS_META["enriched"] = TokenMeta(mint="enriched", name="GoodCoin", score_norm=30.0)
        TOKENS_RT["enriched"] = TokenRuntime(price_usd=1.0, buy_count=10, sell_count=5, buy_ratio=0.7)

        results = _rank_candidates()
        mints = [m for m, _ in results]

        self.assertNotIn("unenriched", mints)
        self.assertIn("enriched", mints)

        # Clean up
        TOKENS_RT.pop("unenriched", None)
        TOKENS_RT.pop("enriched", None)

    def test_rank_candidates_allows_unenriched_when_safety_off(self):
        from strategy.auto_buy import _rank_candidates, AUTO_CFG
        from core.state import TOKENS_RT
        from core.models import TokenRuntime

        AUTO_CFG["pre_buy_safety"] = False
        AUTO_CFG["min_buy_count"] = 0
        AUTO_CFG["min_buy_ratio"] = 0.0

        TOKENS_META["unenriched"] = TokenMeta(mint="unenriched")
        TOKENS_RT["unenriched"] = TokenRuntime(price_usd=1.0, buy_count=10, sell_count=5, buy_ratio=0.7)

        results = _rank_candidates()
        mints = [m for m, _ in results]

        self.assertIn("unenriched", mints)

        # Clean up
        TOKENS_RT.pop("unenriched", None)
        AUTO_CFG["pre_buy_safety"] = True


if __name__ == "__main__":
    unittest.main()
