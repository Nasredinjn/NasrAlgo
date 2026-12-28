import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import main
from storage import db


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setenv('NASRALGO_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('USERPROFILE', str(tmp_path))
    main.init_db()


def evaluation(group_size=2, classes=None):
    item = main.create_evaluation(main.EvaluationIn(
        title='Contrôle', description='Addition', duration_minutes=30,
        allowed_classes=classes or ['TCS-1'], group_size=group_size,
        functional_tests=[{'id':'hidden','exercise_id':'0','name':'Secret','inputs':[1], 'expected_outputs':[1], 'weight':1}],
    ), None)
    main.change_evaluation_status(item['id'], main.StatusIn(status='ready'), None)
    return main.change_evaluation_status(item['id'], main.StatusIn(status='active'), None)


@pytest.mark.parametrize('size,numbers', [(1, ['1']), (2, ['1', '2']), (3, ['1', '2', '3'])])
def test_group_session_accepts_each_group_size_and_resumes(size, numbers):
    item = evaluation(size)
    first = main.start_group_evaluation(item['id'], main.GroupSessionIn(class_name='TCS-1', member_numbers=numbers, work=['Algorithme Test\nDébut\nFin']))
    resumed = main.start_group_evaluation(item['id'], main.GroupSessionIn(class_name='TCS-1', member_numbers=numbers, work=['ignored']))
    assert first['id'] == resumed['id']
    assert first['deadline_at'] == resumed['deadline_at']


def test_group_validation_and_exclusivity():
    item = evaluation(2)
    with pytest.raises(Exception): main.start_group_evaluation(item['id'], main.GroupSessionIn(class_name='Autre', member_numbers=['1', '2']))
    with pytest.raises(Exception): main.start_group_evaluation(item['id'], main.GroupSessionIn(class_name='TCS-1', member_numbers=['1', '1']))
    with pytest.raises(Exception): main.start_group_evaluation(item['id'], main.GroupSessionIn(class_name='TCS-1', member_numbers=['0', '2']))
    main.start_group_evaluation(item['id'], main.GroupSessionIn(class_name='TCS-1', member_numbers=['1', '2']))
    with pytest.raises(Exception): main.start_group_evaluation(item['id'], main.GroupSessionIn(class_name='TCS-1', member_numbers=['2', '3']))


def test_save_submit_expiry_and_student_safe_evaluation():
    item = evaluation(1)
    assert main.open_evaluations()[0].get('functional_tests') is None
    session = main.start_group_evaluation(item['id'], main.GroupSessionIn(class_name='TCS-1', member_numbers=['7'], work=['initial']))
    student = session['student_id']
    assert main.save_work(session['id'], main.WorkIn(work=['sauvegardé']), student)['saved']
    submitted = main.submit(session['id'], student)
    assert submitted['status'] == 'submitted'
    assert main.submit(session['id'], student)['status'] == 'submitted'  # idempotent
    with pytest.raises(Exception): main.save_work(session['id'], main.WorkIn(work=['interdit']), student)
    with pytest.raises(Exception): main.start_group_evaluation(item['id'], main.GroupSessionIn(class_name='TCS-1', member_numbers=['7']))

    second = main.start_group_evaluation(item['id'], main.GroupSessionIn(class_name='TCS-1', member_numbers=['8'], work=['expire']))
    with db() as con:
        con.execute("UPDATE evaluation_sessions SET deadline_at=? WHERE id=?", (main.iso(main.now() - timedelta(seconds=1)), second['id']))
    main.expire_due_sessions()
    assert main.read_session(second['id'])['status'] == 'submitted'


def test_expiry_blocks_late_save_and_marks_automatic_submission():
    item = evaluation(1)
    session = main.start_group_evaluation(item['id'], main.GroupSessionIn(class_name='TCS-1', member_numbers=['9'], work=['avant']))
    with db() as con:
        con.execute("UPDATE evaluation_sessions SET deadline_at=? WHERE id=?", (main.iso(main.now() - timedelta(seconds=1)), session['id']))
    with pytest.raises(Exception):
        main.save_work(session['id'], main.WorkIn(work=['trop tard']), session['student_id'])
    frozen = main.read_session(session['id'])
    assert frozen['status'] == 'submitted'
    assert frozen['submission_kind'] == 'expired'
    assert frozen['snapshot'] == ['avant']


def test_double_submit_preserves_first_snapshot():
    item = evaluation(1)
    session = main.start_group_evaluation(item['id'], main.GroupSessionIn(class_name='TCS-1', member_numbers=['10'], work=['copie finale']))
    first = main.submit(session['id'], session['student_id'])
    second = main.submit(session['id'], session['student_id'])
    assert first['snapshot'] == second['snapshot'] == ['copie finale']
    assert first['submission_kind'] == second['submission_kind'] == 'manual'


@pytest.mark.parametrize('expired,expected_kind', [(False, 'Soumission volontaire'), (True, 'Soumission automatique')])
def test_each_submission_kind_generates_downloadable_txt_and_json(expired, expected_kind):
    item = evaluation(1)
    session = main.start_group_evaluation(item['id'], main.GroupSessionIn(class_name='TCS-1', member_numbers=['12'], work=['Algorithme Copie\nDÃ©but\nFin']))
    if expired:
        with db() as con:
            con.execute("UPDATE evaluation_sessions SET deadline_at=? WHERE id=?", (main.iso(main.now() - timedelta(seconds=1)), session['id']))
        main.expire_due_sessions()
    else:
        main.submit(session['id'], session['student_id'])
    manifest = main.export_folder_for_submission(session['id'], None)
    txt = main.download_export(session['id'], manifest['txt_filename'], None)
    json_export = main.download_export(session['id'], manifest['json_filename'], None)
    assert txt.path.exists() and json_export.path.exists()
    assert txt.media_type == 'text/plain'
    assert txt.path.read_bytes() == (Path(manifest['directory']) / manifest['txt_filename']).read_bytes()
    assert expected_kind in txt.path.read_text(encoding='utf-8-sig')
