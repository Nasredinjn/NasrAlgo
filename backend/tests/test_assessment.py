import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from assessment import FunctionalAssessmentService, outputs_match
from results_export import export_submission


SOURCE = '''Algorithme Addition
Variables
    a, b, s : Entier
Début
    Lire(a)
    Lire(b)
    s ← a + b
    Ecrire(s)
Fin'''


def case(**overrides):
    value = {
        'id': 'add', 'exercise_id': '0', 'name': 'Addition', 'inputs': [5, 8],
        'expected_outputs': [13], 'weight': 2, 'visibility': 'hidden',
        'comparison_mode': 'numeric', 'numeric_tolerance': .001,
        'normalize_whitespace': True, 'enabled': True,
    }
    value.update(overrides)
    return value


def test_functional_service_consumes_separate_lire_instructions():
    result = FunctionalAssessmentService().assess(SOURCE, [case()])
    assert result['tests'][0]['status'] == 'passed'
    assert result['tests'][0]['earned_points'] == 2


def test_functional_service_does_not_depend_on_variable_names():
    alternate = SOURCE.replace('a, b, s', 'x, y, resultat').replace('s ←', 'resultat ←').replace('a + b', 'x + y').replace('Ecrire(s)', 'Ecrire(resultat)').replace('Lire(a)', 'Lire(x)').replace('Lire(b)', 'Lire(y)')
    assert FunctionalAssessmentService().assess(alternate, [case()])['tests'][0]['status'] == 'passed'


def test_bad_output_and_invalid_syntax_are_distinguished():
    assert FunctionalAssessmentService().assess(SOURCE, [case(expected_outputs=[14])])['tests'][0]['status'] == 'failed'
    invalid = FunctionalAssessmentService().assess('Algorithme', [case()])
    assert not invalid['syntax_valid'] and invalid['tests'][0]['status'] == 'not_executed'


def test_output_comparison_numeric_and_whitespace_rules():
    assert outputs_match(['3.001'], [3], 'numeric', .01, False)
    assert outputs_match(['  bon   jour '], ['bon jour'], 'exact', 0, True)
    assert not outputs_match(['  bon   jour '], ['bon jour'], 'exact', 0, False)


def test_each_case_receives_a_fresh_execution_state():
    results = FunctionalAssessmentService().assess(SOURCE, [case(inputs=[1, 2], expected_outputs=[3]), case(id='other', inputs=[3, 4], expected_outputs=[7])])
    assert [item['status'] for item in results['tests']] == ['passed', 'passed']


def test_result_export_creates_a_single_group_folder(tmp_path, monkeypatch):
    monkeypatch.setenv('NASRALGO_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('USERPROFILE', str(tmp_path))
    path = export_submission({'id': 'evaluation-01', 'title': 'Contrôle 1', 'duration_minutes': 30}, {'class_name': 'TCS-1', 'member_numbers': ['03', '09'], 'snapshot': ['Algorithme Test'], 'started_at': 'a', 'submitted_at': 'b', 'status': 'submitted'}, {'functional_tests': []})
    assert path.parent.name == 'Contrôle_1_evaluati'
    assert path.name == 'TCS-1'
    assert (path / 'algorithme.algo').read_text(encoding='utf-8') == 'Algorithme Test'
    assert 'TCS-1' in (path / 'resultat.json').read_text(encoding='utf-8')
    assert (path / 'TCS-1_03_09.txt').exists()
    assert (path / 'TCS-1_03_09.json').exists()
