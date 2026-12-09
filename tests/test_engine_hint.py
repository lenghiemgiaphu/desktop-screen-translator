import unittest

from core import i18n
from core.engine_hint import should_show_engine_hint


class EngineHintTests(unittest.TestCase):
    def test_shown_once_for_google_only(self):
        engines = [{"id": "google", "enabled": True}, {"id": "offline", "enabled": False}]
        self.assertTrue(should_show_engine_hint({"engine_hint_shown": False}, engines))
        self.assertFalse(should_show_engine_hint({"engine_hint_shown": True}, engines))

    def test_not_shown_when_user_already_has_alternatives(self):
        engines = [{"id": "google", "enabled": True}, {"id": "offline", "enabled": True}]
        self.assertFalse(should_show_engine_hint({}, engines))

    def test_shown_when_nothing_configured(self):
        self.assertTrue(should_show_engine_hint({}, []))

    def test_keys_exist_in_both_languages(self):
        for key in ("hint.engine_title", "hint.engine_body"):
            self.assertIn(key, i18n.EN)
            self.assertIn(key, i18n.VI)

    def test_config_default_and_sanitiser(self):
        import config
        self.assertFalse(config.DEFAULTS["engine_hint_shown"])
        self.assertTrue(config.sanitize({"engine_hint_shown": True})["engine_hint_shown"])


if __name__ == "__main__":
    unittest.main()
