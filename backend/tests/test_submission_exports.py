import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from results_export import export_submission


def test_unique_session_exports_create_txt_and_json_without_overwrite(tmp_path, monkeypatch):
    monkeypatch.setenv('NASRALGO_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('USERPROFILE', str(tmp_path))
    evaluation = {'id': 'evaluation-01', 'title': 'Evaluation 01', 'duration_minutes': 30}
    first = {'id': 'first-12345678', 'class_name': 'TCS-1', 'member_numbers': ['03'], 'snapshot': ['Premier'], 'status': 'submitted', 'submission_kind': 'manual'}
    second = {**first, 'id': 'second-1234567', 'snapshot': ['Second']}
    folder = export_submission(evaluation, first, {'functional_tests': []})
    export_submission(evaluation, second, {'functional_tests': []})
    first_txt = folder / 'TCS-1_03_first-12.txt'
    second_txt = folder / 'TCS-1_03_second-1.txt'
    assert first_txt.exists() and second_txt.exists()
    assert first_txt.with_suffix('.json').exists()
    assert 'Premier' in first_txt.read_text(encoding='utf-8-sig')
    assert 'Second' in second_txt.read_text(encoding='utf-8-sig')
