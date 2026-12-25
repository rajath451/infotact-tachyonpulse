"""Config tests (no Python 3.15 needed)."""
import unittest

from sampler import config as cfg


class TestConfig(unittest.TestCase):
    def test_defaults_are_valid(self):
        c = cfg.SamplerConfig().validate()
        self.assertEqual(c.freq, 1000)
        self.assertEqual(c.window, 2)

    def test_invalid_values_rejected(self):
        for bad in ({"freq": 0}, {"window": -1}, {"mode": "turbo"},
                    {"async_mode": "some"}, {"retries": -1}):
            with self.assertRaises(cfg.ConfigError, msg=str(bad)):
                cfg.from_dict(bad)

    def test_unknown_key_rejected(self):
        with self.assertRaises(cfg.ConfigError):
            cfg.from_dict({"frequency": 5})

    def test_env_overrides(self):
        env = {"TACHYON_FREQ": "500", "TACHYON_ASYNC_AWARE": "true",
               "TACHYON_BUFFER_INTERVAL": "0.5", "TACHYON_MODE": "cpu"}
        c = cfg.from_env(env)
        self.assertEqual(c.freq, 500)
        self.assertTrue(c.async_aware)
        self.assertEqual(c.buffer_interval, 0.5)
        self.assertEqual(c.mode, "cpu")

    def test_bad_env_value(self):
        with self.assertRaises(cfg.ConfigError):
            cfg.from_env({"TACHYON_FREQ": "fast"})

    def test_empty_env_gives_defaults(self):
        self.assertEqual(cfg.from_env({}), cfg.SamplerConfig())

    def test_sample_kwargs_keys(self):
        kw = cfg.SamplerConfig().sample_kwargs()
        self.assertIn("mode", kw)
        self.assertNotIn("freq", kw)

    def test_make_buffer_uses_config(self):
        c = cfg.SamplerConfig(buffer_max_items=5, buffer_interval=0.2)
        buf = cfg.make_buffer(c, lambda batch: None)
        self.assertEqual(buf.max_items, 5)
        self.assertEqual(buf.interval, 0.2)


if __name__ == "__main__":
    unittest.main()