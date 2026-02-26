"""Tests for turbo preset and TP3 exit tier for 1-hour maximization."""
from __future__ import annotations
import sys
import os
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from strategy.presets import PRESETS, get_preset, get_preset_names
from strategy.exits import EXIT_CFG, check_exits
from strategy.auto_buy import AUTO_CFG
from strategy.autobot import (
    AUTOBOT_STATE, _apply_preset, _adapt_active_preset, COLD_START_PRESET,
    EVAL_WINDOW_SEC, PRESET_TRADES,
)
from services.broker import BROKER
from core.state import TOKENS_RT
from core.models import TokenRuntime


class TestTurboPreset(unittest.TestCase):

    def test_turbo_preset_exists(self):
        self.assertIn("turbo", PRESETS)
        self.assertIn("turbo", get_preset_names())

    def test_turbo_preset_structure(self):
        p = get_preset("turbo")
        self.assertIn("auto", p)
        self.assertIn("exits", p)
        self.assertIn("label", p)
        self.assertIn("desc", p)

    def test_turbo_preset_high_risk(self):
        p = get_preset("turbo")
        self.assertGreaterEqual(p["auto"]["risk_pct"], 0.15)

    def test_turbo_preset_fast_cooldown(self):
        p = get_preset("turbo")
        self.assertLessEqual(p["auto"]["cooldown_sec"], 5)

    def test_turbo_preset_high_max_open(self):
        p = get_preset("turbo")
        self.assertGreaterEqual(p["auto"]["max_open"], 5)

    def test_turbo_preset_has_tp3(self):
        p = get_preset("turbo")
        self.assertIn("tp3_pct", p["exits"])
        self.assertGreater(p["exits"]["tp3_pct"], p["exits"]["tp2_pct"])

    def test_turbo_preset_short_inactivity(self):
        p = get_preset("turbo")
        self.assertLessEqual(p["exits"]["inactivity_sec"], 120)

    def test_cold_start_is_turbo(self):
        self.assertEqual(COLD_START_PRESET, "turbo")

    def test_eval_window_fast(self):
        self.assertLessEqual(EVAL_WINDOW_SEC, 60)


class TestTP3ExitTier(unittest.TestCase):

    def setUp(self):
        self._orig_exit_cfg = dict(EXIT_CFG)
        self._orig_broker_trades = list(BROKER.trades)
        self._orig_capital = BROKER.capital
        self._orig_pos = dict(BROKER.pos_units)
        self._orig_entry = dict(BROKER.entry)

    def tearDown(self):
        EXIT_CFG.update(self._orig_exit_cfg)
        BROKER.trades = self._orig_broker_trades
        BROKER.capital = self._orig_capital
        BROKER.pos_units.clear()
        BROKER.pos_units.update(self._orig_pos)
        BROKER.entry.clear()
        BROKER.entry.update(self._orig_entry)
        TOKENS_RT.pop("TEST_TP3", None)

    def test_tp3_in_exit_cfg(self):
        self.assertIn("tp3_pct", EXIT_CFG)
        self.assertGreater(EXIT_CFG["tp3_pct"], EXIT_CFG["tp2_pct"])

    def test_tp3_sells_remaining(self):
        """TP3 should sell 100% of remaining position at tp3_pct in single tick."""
        EXIT_CFG["tp_pct"] = 10.0
        EXIT_CFG["tp2_pct"] = 30.0
        EXIT_CFG["tp3_pct"] = 60.0
        EXIT_CFG["stop_loss_on"] = False
        EXIT_CFG["trailing_on"] = False
        EXIT_CFG["inactivity_sec"] = 0

        BROKER.pos_units["TEST_TP3"] = 100.0
        BROKER.entry["TEST_TP3"] = 1.0
        TOKENS_RT["TEST_TP3"] = TokenRuntime(
            price_usd=1.65,  # 65% above entry → triggers TP3 (>60%)
            entry_price=1.0,
            in_position=True,
            partial_sold=True,
            trailing_high=1.65,
        )

        check_exits()

        # TP3 fires at 65% > 60%, sells 100% remaining
        remaining = BROKER.pos_units.get("TEST_TP3", 0.0)
        self.assertLessEqual(remaining, 1e-12)


class TestApplyTurboPreset(unittest.TestCase):

    def setUp(self):
        self._orig_exit_cfg = dict(EXIT_CFG)
        self._orig_auto_cfg = dict(AUTO_CFG)
        self._orig_user_sl = AUTOBOT_STATE["user_sl_pct"]

    def tearDown(self):
        EXIT_CFG.update(self._orig_exit_cfg)
        AUTO_CFG.update(self._orig_auto_cfg)
        AUTOBOT_STATE["user_sl_pct"] = self._orig_user_sl

    def test_apply_turbo_sets_tp3(self):
        AUTOBOT_STATE["user_sl_pct"] = None
        _apply_preset("turbo")
        self.assertIn("tp3_pct", EXIT_CFG)
        self.assertEqual(EXIT_CFG["tp3_pct"], 70.0)

    def test_apply_turbo_enables_auto(self):
        _apply_preset("turbo")
        self.assertTrue(AUTO_CFG["enabled"])

    def test_apply_turbo_sets_fast_cooldown(self):
        _apply_preset("turbo")
        self.assertEqual(AUTO_CFG["cooldown_sec"], 4)


class TestAdaptationWithTP3(unittest.TestCase):

    def setUp(self):
        self._orig_exit_cfg = dict(EXIT_CFG)
        self._orig_auto_cfg = dict(AUTO_CFG)
        self._orig_preset = AUTOBOT_STATE["active_preset"]

    def tearDown(self):
        EXIT_CFG.update(self._orig_exit_cfg)
        AUTO_CFG.update(self._orig_auto_cfg)
        AUTOBOT_STATE["active_preset"] = self._orig_preset
        PRESET_TRADES.pop("turbo", None)

    def test_adapt_increases_tp3_when_winning(self):
        AUTOBOT_STATE["user_sl_pct"] = None
        AUTOBOT_STATE["active_preset"] = "turbo"
        EXIT_CFG["tp3_pct"] = 70.0
        AUTO_CFG["risk_pct"] = 0.15
        AUTO_CFG["cooldown_sec"] = 5

        PRESET_TRADES["turbo"] = [
            {"ts": 1.0, "pnl": 5.0, "pnl_pct": 10.0} for _ in range(10)
        ]
        _adapt_active_preset()
        self.assertGreater(EXIT_CFG["tp3_pct"], 70.0)


class TestAutoConfigUpdates(unittest.TestCase):
    def setUp(self):
        # import here to avoid circular at module import
        from app import app as flask_app
        self.app = flask_app.test_client()
        from core import config
        self.config = config
        # reset state
        self.orig_slippage = config.SLIPPAGE_BPS
        from strategy.autobot import AUTOBOT_STATE
        self.orig_user_risk = AUTOBOT_STATE.get("user_risk_pct")
        AUTOBOT_STATE["user_risk_pct"] = None
    def tearDown(self):
        self.config.SLIPPAGE_BPS = self.orig_slippage
        from strategy.autobot import AUTOBOT_STATE
        AUTOBOT_STATE["user_risk_pct"] = self.orig_user_risk

    def test_slippage_endpoint(self):
        # set new slippage via API
        resp = self.app.post("/cfg/auto", json={"slippage_bps": 1234})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.config.SLIPPAGE_BPS, 1234)
        # GET should also reflect it
        resp2 = self.app.get("/cfg/auto")
        data = resp2.get_json()
        self.assertTrue(data.get("ok"))
        self.assertEqual(data.get("slippage_bps"), 1234)

    def test_risk_override_prevents_apply(self):
        # manually set risk_pct via API
        resp = self.app.post("/cfg/auto", json={"risk_pct": 0.07})
        self.assertEqual(resp.status_code, 200)
        from strategy.autobot import AUTOBOT_STATE, _apply_preset, AUTO_CFG
        # ensure override stored
        self.assertEqual(AUTOBOT_STATE.get("user_risk_pct"), AUTO_CFG["risk_pct"])
        # now apply a preset with different risk_pct
        AUTOBOT_STATE["global_risk_mult"] = 1.0
        _apply_preset("turbo")
        # risk_pct should remain equal to user override
        self.assertEqual(AUTO_CFG["risk_pct"], 0.07)


if __name__ == "__main__":
    unittest.main()
