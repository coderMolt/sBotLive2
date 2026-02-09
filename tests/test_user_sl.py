"""Tests for user-configurable stop-loss override in Auto-Bot."""
from __future__ import annotations
import sys
import os
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from strategy.exits import EXIT_CFG
from strategy.auto_buy import AUTO_CFG
from strategy.autobot import AUTOBOT_STATE, _apply_preset, _adapt_active_preset, autobot_get_status, PRESET_STATS, PRESET_TRADES


class TestUserSLOverride(unittest.TestCase):

    def setUp(self):
        # Save originals so we can restore after each test
        self._orig_exit_cfg = dict(EXIT_CFG)
        self._orig_auto_cfg = dict(AUTO_CFG)
        self._orig_user_sl = AUTOBOT_STATE["user_sl_pct"]
        self._orig_preset = AUTOBOT_STATE["active_preset"]

    def tearDown(self):
        EXIT_CFG.update(self._orig_exit_cfg)
        AUTO_CFG.update(self._orig_auto_cfg)
        AUTOBOT_STATE["user_sl_pct"] = self._orig_user_sl
        AUTOBOT_STATE["active_preset"] = self._orig_preset

    def test_apply_preset_overrides_sl_when_no_user_sl(self):
        """When user has NOT set SL, preset should set sl_pct."""
        AUTOBOT_STATE["user_sl_pct"] = None
        EXIT_CFG["sl_pct"] = 99.0  # some arbitrary value
        _apply_preset("momentum")
        # momentum preset has sl_pct=7.0
        self.assertEqual(EXIT_CFG["sl_pct"], 7.0)

    def test_apply_preset_preserves_user_sl(self):
        """When user HAS set SL, preset switch should NOT override sl_pct."""
        AUTOBOT_STATE["user_sl_pct"] = 15.0
        EXIT_CFG["sl_pct"] = 15.0
        _apply_preset("momentum")
        # Should remain at user-set value, not momentum's 7.0
        self.assertEqual(EXIT_CFG["sl_pct"], 15.0)

    def test_apply_preset_preserves_user_sl_conservative(self):
        """User SL persists across different preset switches."""
        AUTOBOT_STATE["user_sl_pct"] = 3.5
        EXIT_CFG["sl_pct"] = 3.5
        _apply_preset("conservative")
        # conservative has sl_pct=5.0, but user override should persist
        self.assertEqual(EXIT_CFG["sl_pct"], 3.5)

    def test_adapt_preserves_user_sl_on_losing(self):
        """When losing, adaptation should NOT modify sl_pct if user has set it."""
        AUTOBOT_STATE["user_sl_pct"] = 20.0
        EXIT_CFG["sl_pct"] = 20.0
        AUTOBOT_STATE["active_preset"] = "momentum"
        # Simulate losing trades
        PRESET_TRADES["momentum"] = [
            {"ts": 1.0, "pnl": -1.0, "pnl_pct": -5.0} for _ in range(10)
        ]
        _adapt_active_preset()
        self.assertEqual(EXIT_CFG["sl_pct"], 20.0)

    def test_adapt_modifies_sl_when_no_user_sl(self):
        """When no user SL, adaptation should modify sl_pct normally."""
        AUTOBOT_STATE["user_sl_pct"] = None
        EXIT_CFG["sl_pct"] = 10.0
        AUTOBOT_STATE["active_preset"] = "momentum"
        PRESET_TRADES["momentum"] = [
            {"ts": 1.0, "pnl": -1.0, "pnl_pct": -5.0} for _ in range(10)
        ]
        _adapt_active_preset()
        # Should be tightened (reduced)
        self.assertLess(EXIT_CFG["sl_pct"], 10.0)

    def test_status_includes_user_sl_pct(self):
        """autobot_get_status should include user_sl_pct in response."""
        AUTOBOT_STATE["user_sl_pct"] = 8.5
        status = autobot_get_status()
        self.assertEqual(status["user_sl_pct"], 8.5)

    def test_status_user_sl_pct_none_when_not_set(self):
        """user_sl_pct should be None when not set."""
        AUTOBOT_STATE["user_sl_pct"] = None
        status = autobot_get_status()
        self.assertIsNone(status["user_sl_pct"])

    def test_clearing_user_sl_allows_preset_override(self):
        """After clearing user SL, presets should be able to set sl_pct again."""
        AUTOBOT_STATE["user_sl_pct"] = 15.0
        EXIT_CFG["sl_pct"] = 15.0
        # Clear user override
        AUTOBOT_STATE["user_sl_pct"] = None
        _apply_preset("sniper")
        # sniper has sl_pct=10.0
        self.assertEqual(EXIT_CFG["sl_pct"], 10.0)


if __name__ == "__main__":
    unittest.main()
