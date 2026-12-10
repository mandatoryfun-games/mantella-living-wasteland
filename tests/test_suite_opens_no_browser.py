"""The test suite never opens a browser tab."""
import webbrowser


def test_webbrowser_open_is_a_no_op_under_the_suite():
    assert webbrowser.open("http://127.0.0.1:1/never", new=2) is True
    assert webbrowser.open.__module__ != "webbrowser"
