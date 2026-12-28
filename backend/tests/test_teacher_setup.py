import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import main
from storage import teacher_pin_is_configured, verify_teacher_pin


def test_teacher_setup_routes_are_registered_and_persistent(tmp_path, monkeypatch):
    monkeypatch.setenv('NASRALGO_DATA_DIR', str(tmp_path))
    routes = {route.path for route in main.app.routes}
    assert '/api/teacher/setup-status' in routes
    assert '/api/teacher/setup' in routes
    assert main.teacher_setup_status() == {'configured': False}
    assert main.setup_teacher_pin(main.TeacherPinIn(pin='2468')) == {'configured': True}
    assert teacher_pin_is_configured()
    assert verify_teacher_pin('2468')
    assert not verify_teacher_pin('wrong')
    with pytest.raises(Exception):
        main.setup_teacher_pin(main.TeacherPinIn(pin='9876'))
