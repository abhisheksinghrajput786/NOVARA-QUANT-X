import unittest

from data_engine.stitched_walk_forward import run_stitched_walk_forward


def candles(count=240):
    rows = []
    price = 100.0
    for i in range(count):
        price *= 1.001 if (i // 30) % 2 == 0 else 0.999
        rows.append({"open_time": i, "open": price, "high": price * 1.002,
                     "low": price * 0.998, "close": price, "volume": 1.0})
    return rows


class StitchedWalkForwardTests(unittest.TestCase):
    def test_stitched_result_has_contiguous_curve_and_fold_carry(self):
        result = run_stitched_walk_forward(
            candles(), train_candles=120, test_candles=30,
            initial_equity=1000, fee_bps=5, slippage_bps=2,
        )
        self.assertEqual(result["summary"]["folds"], 4)
        self.assertEqual(len(result["equity_curve"]), 121)
        self.assertIn(result["equity_curve"][-1]["event"], {"FINAL_LIQUIDATION", "FINAL_OOS_CLOSE"})
        self.assertAlmostEqual(result["summary"]["final_equity"],
                               result["equity_curve"][-1]["equity"])
        self.assertTrue(all(row["start_equity"] > 0 for row in result["folds"]))
        expected = {"sma", "ema", "rsi", "vwap_ema_volume",
                    "volume_breakout_20", "bollinger_rsi_reversion"}
        for row in result["folds"]:
            for name in expected:
                self.assertIn(f"train_score_{name}", row)
                self.assertIn(f"train_return_pct_{name}", row)
                self.assertIn(f"train_max_drawdown_pct_{name}", row)
                self.assertIn(f"train_trades_{name}", row)
            self.assertIn(row["selected_strategy"], expected | {"flat"})

    def test_rejects_invalid_windows_and_costs(self):
        with self.assertRaises(ValueError):
            run_stitched_walk_forward(candles(), train_candles=51)
        with self.assertRaises(ValueError):
            run_stitched_walk_forward(candles(), train_candles=120, fee_bps=10000)


if __name__ == "__main__":
    unittest.main()
