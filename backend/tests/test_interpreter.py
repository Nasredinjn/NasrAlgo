import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
from interpreter import parse, Engine

def execute(source): return Engine(parse(source)).execute()
def test_arithmetic_precedence():
    event=execute('''Algorithme Test
Variables
    x : Entier
Début
    x ← 2 + 3 * 4
    Ecrire(x)
Fin''')
    assert event['output'] == ['14']
def test_condition_and_loop():
    event=execute('''Algorithme Test
Variables
    i, s : Entier
Début
    s ← 0
    Pour i de 1 à 4 Faire
        s ← s + i
    FinPour
    Si s = 10 Alors
        Ecrire("ok")
    FinSi
Fin''')
    assert event['output'] == ['ok']
def test_debugger_advances_one_instruction_at_a_time():
    engine = Engine(parse('''Algorithme Test
Variables
    x : Entier
Début
    x ← 1
    x ← x + 1
Fin'''))
    first = engine.step()
    assert first['status'] == 'paused' and first['line'] == 5
    assert first['variables'][0]['value'] is None
    second = engine.step()
    assert second['status'] == 'paused' and second['line'] == 6
    assert second['variables'][0]['value'] == 1
    assert engine.step()['status'] == 'completed'
def test_reading_multiple_variables_requests_one_value_each():
    engine = Engine(parse('''Algorithme Test
Variables
    a, b, somme : Entier
Début
    Lire(a, b)
    somme ← a + b
    Ecrire(somme)
Fin'''))
    waiting = engine.execute()
    assert waiting['status'] == 'waiting_input'
    assert [item['name'] for item in waiting['input_variables']] == ['a', 'b']
    engine.provide('4')
    waiting = engine.execute()
    assert [item['name'] for item in waiting['input_variables']] == ['b']
    engine.provide('7')
    assert engine.execute()['output'] == ['11']

def test_invalid_input_keeps_the_same_variable_pending():
    engine = Engine(parse('''Algorithme Test
Variables
    nombre : Entier
Début
    Lire(nombre)
Fin'''))
    engine.execute()
    try: engine.provide('abc')
    except Exception: pass
    assert engine.s.pending_names == ['nombre']
    engine.provide('12')
    assert engine.s.values['nombre'] == 12

def test_lire_converts_each_declared_type_independently():
    engine = Engine(parse('''Algorithme Test
Variables
    n : Entier
    r : Réel
    ok : Booléen
    lettre : Caractère
Début
    Lire(n, r, ok, lettre)
Fin'''))
    engine.execute()
    for value in ('5', '2.5', 'Vrai', 'z'):
        engine.provide(value)
        if engine.s.pending: engine.execute()
    assert engine.s.values == {'n': 5, 'r': 2.5, 'ok': True, 'lettre': 'z'}

def test_debugger_does_not_advance_before_all_read_values_are_given():
    engine = Engine(parse('''Algorithme Test
Variables
    a, b, somme : Entier
Début
    Lire(a, b)
    somme ← a + b
Fin'''), debug=True)
    assert engine.step()['status'] == 'paused'
    assert engine.step()['status'] == 'waiting_input'
    engine.provide('2')
    assert engine.s.pending_names == ['b']
    engine.provide('3')
    engine.s.resume_debug_after_input = True
    resumed = engine.step()
    assert resumed['status'] == 'paused' and resumed['line'] == 6
    values = {variable['name']: variable['value'] for variable in resumed['variables']}
    assert values['a'] == 2 and values['b'] == 3

def test_keywords_and_declared_types_are_case_insensitive():
    event = execute('''ALGORITHME Test
VARIABLES
    n : ENTIER
    r : réel
    ok : booleen
DÉBUT
    n ← 3
    r ← 2.5
    ok ← VRAI
    ECRIRE(n, r, ok)
FIN''')
    assert event['output'] == ['3', '2.5', 'True']
