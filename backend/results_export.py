"""Small, local export for a submitted group; SQLite remains the source of truth."""
import json
import re
from pathlib import Path
from storage import export_root


def safe_part(value: str) -> str:
    return re.sub(r'[^\w.-]+', '_', value, flags=re.UNICODE).strip('._') or 'sans_nom'


def _write(path: Path, content: str, encoding='utf-8'):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(content, encoding=encoding)
    temporary.replace(path)


def submission_stem(session: dict) -> str:
    """Stable, collision-proof filename stem for one submitted group."""
    members = session.get('member_numbers') or [session['student_id']]
    class_name = safe_part(session.get('class_name') or 'Sans_classe')
    parts = [class_name, *[safe_part(str(member)) for member in members]]
    if session.get('id'):
        parts.append(safe_part(session['id'])[:8])
    return '_'.join(parts)


def export_submission(evaluation: dict, session: dict, automated: dict, grade: dict | None = None) -> Path:
    members = session.get('member_numbers') or [session['student_id']]
    class_name = safe_part(session.get('class_name') or 'Sans_classe')
    evaluation_folder = f"{safe_part(evaluation['title'])}_{safe_part(evaluation.get('id', 'evaluation'))[:8]}"
    folder = export_root() / evaluation_folder / class_name
    folder.mkdir(parents=True, exist_ok=True)
    source = '\n\n'.join(session.get('snapshot') or session.get('work') or [])
    rubric = evaluation.get('rubric_snapshot') or evaluation.get('criteria') or []
    automatic = automated.get('automatic_earned_points', 0)
    manual = sum(float(value) for value in (grade or {}).get('criterion_scores', {}).values())
    record = {'evaluation_id': evaluation.get('id'), 'title': evaluation['title'], 'class_name': session.get('class_name', ''), 'member_numbers': members, 'started_at': session.get('started_at'), 'submitted_at': session.get('submitted_at'), 'duration_minutes': evaluation.get('duration_minutes'), 'algorithm': source, 'rubric': rubric, 'automated_assessment': automated, 'automatic_score': automatic, 'manual_score': manual, 'final_score': automatic + manual, 'grade': grade or {}, 'submission_status': session['status']}
    stem = submission_stem(session)
    mode = {1: 'Monôme', 2: 'Binôme', 3: 'Trinôme'}.get(len(members), 'Groupe')
    submission_kind = 'Soumission automatique' if session.get('submission_kind') == 'expired' else 'Soumission volontaire'
    lines = ['=' * 40, '           NASRALGO', '       CONTROLE PRATIQUE', '=' * 40, '', f"Évaluation : {record['title']}", f"Classe : {record['class_name']}", f"Élèves : {', '.join(map(str, members))}", f"Mode : {mode}", f"Date de soumission : {record['submitted_at'] or '—'}", f"Type de soumission : {submission_kind}", '', '-' * 40, '             ALGORITHME', '-' * 40, '', source, '', '-' * 40, '          RESULTATS DE CORRECTION', '-' * 40]
    lines.extend(f"- {item.get('title', '')} : {item.get('max_points', 0)} points" for item in rubric)
    lines.extend(['', f"Note automatique : {automatic}", f"Note finale : {automatic + manual}", '', 'OBSERVATIONS', '=' * 60, (grade or {}).get('general_feedback', '') or 'Aucune observation.'])
    text = '\n'.join(lines) + '\n'
    _write(folder / f'{stem}.txt', text, encoding='utf-8-sig')
    _write(folder / f'{stem}.json', json.dumps(record, ensure_ascii=False, indent=2))
    # Compatibility only for pre-session callers; real submissions always have
    # an id and therefore use the collision-proof files above.
    if not session.get('id'):
        _write(folder / 'algorithme.algo', source)
        _write(folder / 'resultat.json', json.dumps(record, ensure_ascii=False, indent=2))
    return folder
