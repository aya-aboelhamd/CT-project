from pathlib import Path
import sys
import unittest

# إضافة المجلد الرئيسي للمشروع لمسار الاستيراد
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import config
import commands
import logger


class TestMember6Modules(unittest.TestCase):
    def test_config_values_and_paths(self):
        self.assertIsInstance(config.HOST, str)
        self.assertIsInstance(config.PORT, int)
        self.assertGreater(config.PORT, 0)
        self.assertEqual(config.ENCODING.lower(), "utf-8")
        self.assertGreater(config.CHUNK_SIZE, 0)
        self.assertEqual(config.SERVER_FILES_DIR.parent, config.BASE_DIR)
        self.assertEqual(config.DOWNLOADS_DIR.parent, config.BASE_DIR)
        self.assertEqual(config.LOG_FILE.parent, config.BASE_DIR)

    def test_run_command_valid_uppercase_and_lowercase(self):
        time_upper = commands.run_command("TIME")
        time_lower = commands.run_command("time")
        self.assertTrue(len(time_upper) > 0)
        self.assertTrue(len(time_lower) > 0)

        hostname = commands.run_command("HOSTNAME")
        self.assertTrue(len(hostname) > 0)

        server_info = commands.run_command("SERVER_INFO")
        self.assertIn("Python=", server_info)

    def test_run_command_empty_and_unsupported_raise_value_error(self):
        for bad_cmd in ["", "   ", "rm -rf", "DROP TABLE users;", "unknown_cmd"]:
            with self.subTest(cmd=bad_cmd):
                with self.assertRaises(ValueError):
                    commands.run_command(bad_cmd)

    def test_logger_writes_events_to_log_file(self):
        logger.setup_logger()
        marker = "TEST_EVENT_RUN_TIME_CHECK"
        logger.log_info(marker)

        content = config.LOG_FILE.read_text(encoding=config.ENCODING)
        self.assertIn(marker, content)


if __name__ == "__main__":
    unittest.main(verbosity=2)