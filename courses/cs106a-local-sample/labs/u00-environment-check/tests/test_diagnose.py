from diagnose import build_environment_report


def test_environment_report_uses_python_3():
    report = build_environment_report()
    assert report["python_major"] == 3


def test_environment_report_marks_supported_runtime_ready():
    report = build_environment_report()
    assert report["ready"] is True
