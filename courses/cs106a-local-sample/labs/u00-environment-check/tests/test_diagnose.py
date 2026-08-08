import unittest


class EnvironmentReportTests(unittest.TestCase):
    def test_environment_report_uses_python_3(self):
        from diagnose import build_environment_report

        report = build_environment_report()
        self.assertEqual(report["python_major"], 3)

    def test_environment_report_meets_minimum_minor_version(self):
        from diagnose import build_environment_report

        report = build_environment_report()
        self.assertGreaterEqual(report["python_minor"], 12)

    def test_environment_report_marks_supported_runtime_ready(self):
        from diagnose import build_environment_report

        report = build_environment_report()
        self.assertIs(report["ready"], True)


if __name__ == "__main__":
    unittest.main()
