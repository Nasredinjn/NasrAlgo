from datetime import datetime, timedelta, timezone
import threading
from uuid import uuid4
import os
import secrets
from fastapi import FastAPI, HTTPException, Header, Depends, Request
from fastapi.responses import JSONResponse
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ConfigDict, field_validator
from interpreter import parse, Engine
from interpreter.errors import AlgoError
from storage import init_db, db, as_dict, new_id, dump, set_teacher_pin, teacher_pin_is_configured, verify_teacher_pin, export_directory, set_export_directory
from assessment import AutomatedAssessmentService, diagnostic
from results_export import export_submission, submission_stem

app = FastAPI(title="NasrAlgo")
app.add_middleware(CORSMiddleware, allow_origins=['http://localhost:5173', 'http://127.0.0.1:5173', 'http://tauri.localhost'], allow_methods=['*'], allow_headers=['*'])
@app.middleware('http')
async def require_desktop_instance(request: Request, call_next):
    token = os.environ.get('NASRALGO_API_TOKEN')
    if token and request.url.path.startswith('/api/') and request.method != 'OPTIONS':
        supplied = request.headers.get('X-Nasralgo-Token', '')
        if not secrets.compare_digest(supplied, token):
            return JSONResponse({'detail': 'Instance NasrAlgo non autorisée.'}, status_code=401)
    return await call_next(request)
sessions = {}
class Source(BaseModel): source: str
class Input(BaseModel): value: str
class Criterion(BaseModel): id: str = ''; title: str; description: str = ''; max_points: float = Field(ge=0); expected: str = ''; comment: str = ''; assessment_dimension: str = 'manual'; rule: str = ''
class FunctionalTest(BaseModel):
    """Stored with the evaluation, never included in a student response."""
    model_config = ConfigDict(extra='allow')
    id: str = Field(min_length=1, max_length=120)
    exercise_id: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=200)
    description: str = ''
    inputs: list[str | int | float | bool] = Field(default_factory=list)
    expected_outputs: list[str | int | float | bool] = Field(default_factory=list)
    weight: float = Field(gt=0, le=100000)
    visibility: str = 'hidden'
    comparison_mode: str = 'exact'
    numeric_tolerance: float = Field(default=0.001, ge=0, le=1000000)
    normalize_whitespace: bool = True
    enabled: bool = True
    @field_validator('visibility')
    @classmethod
    def valid_visibility(cls, value):
        if value not in ('hidden', 'visible'): raise ValueError('visibility doit être hidden ou visible.')
        return value
    @field_validator('comparison_mode')
    @classmethod
    def valid_comparison(cls, value):
        if value not in ('exact', 'numeric', 'boolean'): raise ValueError('comparison_mode invalide.')
        return value
class EvaluationIn(BaseModel):
    title: str = Field(min_length=1); description: str = ''; exercises: list[str] = []; duration_minutes: int = Field(ge=1, le=1440)
    start_mode: str = 'manual'; resumable: bool = True; expiry_action: str = 'submit'; criteria: list[Criterion] = []
    class_name: str = ''; subject: str = ''; chapter: str = ''; group_size: int = Field(default=1, ge=1, le=3)
    functional_tests: list[FunctionalTest] = Field(default_factory=list)
    allowed_classes: list[str] = Field(default_factory=list)
    @field_validator('functional_tests')
    @classmethod
    def unique_test_ids(cls, values):
        if len({item.id for item in values}) != len(values): raise ValueError('Les identifiants des tests doivent être uniques.')
        return values
    @field_validator('allowed_classes')
    @classmethod
    def valid_classes(cls, values):
        cleaned=[value.strip() for value in values if value.strip()]
        if not cleaned or len(cleaned) != len(values) or len(set(cleaned)) != len(cleaned): raise ValueError('Sélectionnez au moins une classe autorisée, sans doublon.')
        return cleaned
class SessionIn(BaseModel): student_id: str = Field(min_length=1, max_length=120); work: list[str] = []
class GroupSessionIn(BaseModel):
    class_name: str = Field(min_length=1, max_length=120)
    member_numbers: list[str] = Field(min_length=1, max_length=3)
    work: list[str] = Field(default_factory=list)
    @field_validator('member_numbers')
    @classmethod
    def valid_numbers(cls, values):
        cleaned=[value.strip() for value in values]
        if any(not value.isdigit() or int(value) < 1 for value in cleaned) or len(set(cleaned)) != len(cleaned): raise ValueError('Les numéros doivent être des entiers positifs distincts.')
        return cleaned
class WorkIn(BaseModel): work: list[str]
class GradeIn(BaseModel): criterion_scores: dict[str, float] = {}; criterion_comments: dict[str, str] = {}; general_feedback: str = ''
class GroupIn(BaseModel): name: str = Field(min_length=1, max_length=120); members: list[str] = Field(min_length=1, max_length=3)
class StatusIn(BaseModel): status: str
class RubricCriterion(BaseModel):
    id: str = Field(min_length=1); title: str = Field(min_length=1); description: str = ''; max_points: float = Field(ge=0); order: int = Field(ge=0)
class RubricIn(BaseModel):
    name: str = Field(min_length=1, max_length=120); max_points: float = Field(gt=0); criteria: list[RubricCriterion] = Field(min_length=1)
class TeacherPinIn(BaseModel):
    pin: str = Field(min_length=4, max_length=128)
class ExportDirectoryIn(BaseModel):
    directory: str = Field(min_length=1, max_length=1000)
_expiry_worker_started = False

def expire_due_sessions():
    """Finalize expired local sessions even when no browser is polling them."""
    with db() as con:
        rows = con.execute("SELECT id FROM evaluation_sessions WHERE status='active' AND deadline_at IS NOT NULL AND deadline_at<=?", (iso(),)).fetchall()
    for row in rows:
        # finish only updates active rows, so repeated worker passes are safe.
        if finish(row['id'], 'expired'):
            persist_assessment(row['id'])

def _expiry_worker():
    while True:
        try:
            expire_due_sessions()
        except Exception:
            # A transient SQLite/filesystem problem must not stop future expiry checks.
            pass
        threading.Event().wait(1)

@app.on_event('startup')
def startup():
    global _expiry_worker_started
    init_db()
    if not _expiry_worker_started:
        threading.Thread(target=_expiry_worker, name='nasralgo-expiry', daemon=True).start()
        _expiry_worker_started = True
def now(): return datetime.now(timezone.utc)
def iso(value=None): return (value or now()).isoformat()
def teacher_guard(x_teacher_pin: str | None = Header(default=None)):
    """Professor-only mutation guard; environment PINs override local settings."""
    if not teacher_pin_is_configured(): raise HTTPException(503, 'Le code PIN professeur doit être configuré sur cette machine.')
    if not verify_teacher_pin(x_teacher_pin): raise HTTPException(403, 'Code PIN professeur incorrect.')
@app.get('/api/teacher/setup-status')
def teacher_setup_status():
    return {'configured': teacher_pin_is_configured()}
@app.post('/api/teacher/setup')
def setup_teacher_pin(data: TeacherPinIn):
    if teacher_pin_is_configured(): raise HTTPException(409, 'Le code PIN professeur est déjà configuré.')
    set_teacher_pin(data.pin)
    return {'configured': True}
@app.get('/api/teacher/export-directory')
def teacher_export_directory(_: None = Depends(teacher_guard)):
    return {'directory': export_directory()}
@app.put('/api/teacher/export-directory')
def update_teacher_export_directory(data: ExportDirectoryIn, _: None = Depends(teacher_guard)):
    try: return {'directory': set_export_directory(data.directory)}
    except OSError as error: raise HTTPException(422, f'Dossier de destination inaccessible : {error}')
def failure(error): return {'status':'error','line':error.line,'error':{'category':error.category,'message':error.message}}
def student_guard(x_student_id: str | None = Header(default=None)) -> str:
    if not x_student_id or not x_student_id.strip(): raise HTTPException(401, 'Identifiant élève requis.')
    return x_student_id.strip()
def get_evaluation(eid):
    with db() as con: row = con.execute('SELECT * FROM evaluations WHERE id=?', (eid,)).fetchone()
    if not row: raise HTTPException(404, 'Évaluation introuvable')
    return as_dict(row)
def student_evaluation(item):
    """The only evaluation representation safe to send to a student."""
    return {key: value for key, value in item.items() if key not in ('criteria', 'rubric_snapshot', 'functional_tests')}
def assigned_to(eid, student_id):
    with db() as con: rows=con.execute('SELECT members FROM evaluation_groups WHERE evaluation_id=?', (eid,)).fetchall()
    return any(student_id in __import__('json').loads(row['members']) for row in rows)
def require_active_assignment(evaluation, student_id):
    if evaluation.get('status') != 'active': raise HTTPException(403, 'Cette évaluation n’est pas ouverte.')
    if not assigned_to(evaluation['id'], student_id): raise HTTPException(403, 'Cette évaluation n’est pas attribuée à cet élève.')
def finish(session_id, kind):
    """Atomically freeze a session.  The database, not the browser clock, wins."""
    with db() as con:
        row = con.execute('SELECT * FROM evaluation_sessions WHERE id=?', (session_id,)).fetchone()
        if not row: raise HTTPException(404, 'Session introuvable')
        evaluation = get_evaluation(row['evaluation_id'])
        expired = row['deadline_at'] and now() >= datetime.fromisoformat(row['deadline_at'])
        actual_kind = 'expired' if expired else kind
        status = 'submitted' if evaluation['expiry_action'] == 'submit' or actual_kind == 'manual' else 'locked'
        cursor = con.execute("UPDATE evaluation_sessions SET status=?, submitted_at=?, submission_kind=?, snapshot=work, updated_at=? WHERE id=? AND status='active'", (status, iso(), actual_kind, iso(), session_id))
        return cursor.rowcount == 1
def read_session(session_id):
    with db() as con: row = con.execute('SELECT * FROM evaluation_sessions WHERE id=?', (session_id,)).fetchone()
    if not row: raise HTTPException(404, 'Session introuvable')
    item = as_dict(row)
    if item['status'] == 'active' and item['deadline_at'] and now() >= datetime.fromisoformat(item['deadline_at']):
        if finish(session_id, 'expired'): persist_assessment(session_id)
        return read_session(session_id)
    return item
@app.post('/api/validate')
def validate(data: Source):
    try:
        program=parse(data.source)
        return {'valid': True, 'diagnostics': [], 'structures': {'variables': list(program.declarations), 'constants': list(program.constants), 'instructions': len(program.body)}}
    except AlgoError as e:
        return {'valid': False, 'diagnostics': [diagnostic(e)], **failure(e)}
@app.post('/api/run')
def run(data: Source):
    try:
        engine = Engine(parse(data.source)); key = str(uuid4()); sessions[key] = engine
        return {'session_id': key, **engine.execute()}
    except AlgoError as e: return failure(e)
@app.post('/api/debug')
def debug(data: Source):
    try:
        engine = Engine(parse(data.source), debug=True); key = str(uuid4()); sessions[key] = engine
        return {'session_id': key, **engine.step()}
    except AlgoError as e: return failure(e)
@app.post('/api/sessions/{key}/step')
def step(key: str):
    if key not in sessions: raise HTTPException(404, 'Session introuvable')
    try: return sessions[key].step()
    except AlgoError as e: return failure(e)
@app.post('/api/sessions/{key}/input')
def input_value(key: str, data: Input):
    if key not in sessions: raise HTTPException(404, 'Session introuvable')
    try:
        engine = sessions[key]
        engine.provide(data.value)
        if engine.s.debug:
            if engine.s.pending:
                return engine.event('waiting_input', engine.s.pending)
            engine.s.resume_debug_after_input = True
            return engine.event('paused', engine.s.last_read)
        return engine.execute()
    except AlgoError as e:
        engine = sessions[key]
        if engine.s.pending:
            return engine.event('waiting_input', engine.s.pending, error={'category':e.category, 'message':e.message})
        return failure(e)
@app.post('/api/sessions/{key}/stop')
def stop(key: str): sessions.pop(key, None); return {'status': 'stopped'}
@app.get('/api/evaluations')
def list_evaluations(_: None = Depends(teacher_guard)):
    with db() as con: rows = con.execute('SELECT * FROM evaluations ORDER BY created_at DESC').fetchall()
    return [as_dict(row) for row in rows]
@app.get('/api/evaluations-public')
def list_public_evaluations(student_id: str = Depends(student_guard)):
    with db() as con: rows = con.execute("SELECT * FROM evaluations WHERE status='active' ORDER BY created_at DESC").fetchall()
    return [student_evaluation(item) for item in map(as_dict, rows) if assigned_to(item['id'], student_id)]
@app.get('/api/open-evaluations')
def open_evaluations():
    """Safe pre-identification list; it contains no tests, grids or answers."""
    with db() as con: rows=con.execute("SELECT * FROM evaluations WHERE status='active' ORDER BY created_at DESC").fetchall()
    return [student_evaluation(as_dict(row)) for row in rows]
@app.get('/api/student/evaluations/{eid}')
def student_evaluation_detail(eid: str, student_id: str = Depends(student_guard)):
    item=get_evaluation(eid); require_active_assignment(item, student_id); return student_evaluation(item)
@app.post('/api/evaluations')
def create_evaluation(data: EvaluationIn, _: None = __import__('fastapi').Depends(teacher_guard)):
    eid = new_id(); item = data.model_dump()
    snapshot = item['criteria']
    with db() as con:
        con.execute('INSERT INTO evaluations (id,title,description,exercises,duration_minutes,start_mode,resumable,expiry_action,criteria,created_at,status,class_name,subject,chapter,group_size,rubric_snapshot,functional_tests,allowed_classes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (eid, item['title'], item['description'], dump(item['exercises']), item['duration_minutes'], item['start_mode'], item['resumable'], item['expiry_action'], dump(item['criteria']), iso(), 'draft', item['class_name'], item['subject'], item['chapter'], item['group_size'], dump(snapshot), dump(item['functional_tests']), dump(item['allowed_classes'])))
        con.execute('INSERT INTO assessment_events VALUES (?,?,?,?,?)', (new_id(), eid, 'created', dump({'status':'draft'}), iso()))
    return get_evaluation(eid)
@app.put('/api/evaluations/{eid}')
def update_evaluation(eid: str, data: EvaluationIn, _: None = __import__('fastapi').Depends(teacher_guard)):
    current=get_evaluation(eid); item = data.model_dump()
    if current.get('status') not in ('draft','ready'): raise HTTPException(409, 'Une évaluation active ou terminée ne peut plus être modifiée.')
    with db() as con: con.execute('UPDATE evaluations SET title=?,description=?,exercises=?,duration_minutes=?,start_mode=?,resumable=?,expiry_action=?,criteria=?,class_name=?,subject=?,chapter=?,group_size=?,rubric_snapshot=?,functional_tests=?,allowed_classes=? WHERE id=?', (item['title'], item['description'], dump(item['exercises']), item['duration_minutes'], item['start_mode'], item['resumable'], item['expiry_action'], dump(item['criteria']), item['class_name'], item['subject'], item['chapter'], item['group_size'], dump(item['criteria']), dump(item['functional_tests']), dump(item['allowed_classes']), eid))
    return get_evaluation(eid)
@app.delete('/api/evaluations/{eid}')
def delete_evaluation(eid: str, _: None = __import__('fastapi').Depends(teacher_guard)):
    get_evaluation(eid)
    with db() as con:
        con.execute('DELETE FROM automated_assessments WHERE session_id IN (SELECT id FROM evaluation_sessions WHERE evaluation_id=?)', (eid,))
        con.execute('DELETE FROM grades WHERE session_id IN (SELECT id FROM evaluation_sessions WHERE evaluation_id=?)', (eid,))
        con.execute('DELETE FROM evaluation_groups WHERE evaluation_id=?', (eid,))
        con.execute('DELETE FROM evaluation_sessions WHERE evaluation_id=?', (eid,)); con.execute('DELETE FROM evaluations WHERE id=?', (eid,))
    return {'deleted': True}
VALID_TRANSITIONS={'draft':{'ready','archived'},'ready':{'active','draft','archived'},'active':{'closed'},'closed':{'grading'},'grading':{'published'},'published':{'archived'},'archived':set()}
@app.post('/api/evaluations/{eid}/status')
def change_evaluation_status(eid: str, data: StatusIn, _: None = __import__('fastapi').Depends(teacher_guard)):
    evaluation=get_evaluation(eid); current=evaluation.get('status','draft')
    if data.status not in VALID_TRANSITIONS.get(current,set()): raise HTTPException(409, f'Transition invalide : {current} vers {data.status}.')
    with db() as con:
        con.execute('UPDATE evaluations SET status=? WHERE id=?',(data.status,eid))
        con.execute('INSERT INTO assessment_events VALUES (?,?,?,?,?)',(new_id(),eid,'status_changed',dump({'from':current,'to':data.status}),iso()))
    return get_evaluation(eid)
@app.get('/api/evaluations/{eid}/groups')
def list_groups(eid: str, _: None = __import__('fastapi').Depends(teacher_guard)):
    get_evaluation(eid)
    with db() as con: rows=con.execute('SELECT * FROM evaluation_groups WHERE evaluation_id=? ORDER BY created_at',(eid,)).fetchall()
    return [as_dict(row) for row in rows]
@app.post('/api/evaluations/{eid}/groups')
def create_group(eid: str, data: GroupIn, _: None = __import__('fastapi').Depends(teacher_guard)):
    evaluation=get_evaluation(eid)
    if evaluation.get('status') not in ('draft','ready'): raise HTTPException(409,'Les groupes ne peuvent être modifiés que avant le lancement.')
    members=[member.strip() for member in data.members if member.strip()]
    if len(members)!=len(data.members) or len(members)>evaluation.get('group_size',1): raise HTTPException(422,'Nombre de membres invalide pour cette évaluation.')
    with db() as con:
        rows=con.execute('SELECT members FROM evaluation_groups WHERE evaluation_id=?',(eid,)).fetchall()
        if any(set(members)&set(__import__('json').loads(row['members'])) for row in rows): raise HTTPException(409,'Un élève appartient déjà à un groupe.')
        gid=new_id(); con.execute('INSERT INTO evaluation_groups VALUES (?,?,?,?,?,?,?,?)',(gid,eid,data.name,dump(members),dump([]),'active',iso(),iso()))
    with db() as con: row=con.execute('SELECT * FROM evaluation_groups WHERE id=?',(gid,)).fetchone()
    return as_dict(row)
@app.get('/api/evaluations/{eid}')
def evaluation(eid: str, _: None = Depends(teacher_guard)): return get_evaluation(eid)
@app.post('/api/evaluations/{eid}/group-sessions')
def start_group_evaluation(eid: str, data: GroupSessionIn):
    """Deliberately password-free classroom identification endpoint."""
    evaluation=get_evaluation(eid)
    if evaluation.get('status') != 'active': raise HTTPException(403, 'Cette évaluation n’est pas ouverte.')
    if data.class_name.strip() not in evaluation.get('allowed_classes', []): raise HTTPException(403, 'Cette classe n’est pas autorisée.')
    if len(data.member_numbers) != evaluation.get('group_size', 1): raise HTTPException(422, 'Le nombre d’élèves ne correspond pas au mode de participation.')
    members=data.member_numbers; group_key=f"{data.class_name.strip()}:{'-'.join(sorted(members, key=int))}"
    with db() as con:
        rows=con.execute('SELECT id,student_id,member_numbers FROM evaluation_sessions WHERE evaluation_id=?',(eid,)).fetchall()
        for row in rows:
            previous=__import__('json').loads(row['member_numbers']) if row['member_numbers'] else []
            if row['student_id'] == group_key:
                existing_id=row['id']; break
            if data.class_name.strip() == row['student_id'].split(':',1)[0] and set(members) & set(previous): raise HTTPException(409, 'Un élève participe déjà à ce contrôle.')
        else:
            existing_id=None
        if existing_id is None:
            started=now(); deadline=started+timedelta(minutes=evaluation['duration_minutes']); sid=new_id()
            con.execute('INSERT INTO evaluation_sessions (id,evaluation_id,student_id,started_at,deadline_at,status,work,updated_at,submitted_at,submission_kind,snapshot,class_name,member_numbers) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',(sid,eid,group_key,iso(started),iso(deadline),'active',dump(data.work),iso(),None,None,None,data.class_name.strip(),dump(members)))
        else:
            existing = read_session(existing_id)
            if existing['status'] != 'active':
                raise HTTPException(409, 'Cette copie a déjà été terminée et ne peut plus être reprise.')
            sid=existing_id
    return read_session(sid)
@app.post('/api/evaluations/{eid}/sessions')
def start_evaluation(eid: str, data: SessionIn, student_id: str = Depends(student_guard)):
    evaluation = get_evaluation(eid)
    if data.student_id.strip() != student_id: raise HTTPException(403, 'Un élève ne peut démarrer que sa propre session.')
    require_active_assignment(evaluation, student_id)
    with db() as con:
        row = con.execute('SELECT * FROM evaluation_sessions WHERE evaluation_id=? AND student_id=?', (eid, data.student_id.strip())).fetchone()
        if row:
            item = read_session(row['id'])
            if item['status'] == 'active' and evaluation['resumable']: return item
            raise HTTPException(409, 'Une session existe déjà pour cet élève.')
        started = now(); deadline = started + timedelta(minutes=evaluation['duration_minutes']); sid = new_id()
        con.execute('INSERT INTO evaluation_sessions (id,evaluation_id,student_id,started_at,deadline_at,status,work,updated_at,submitted_at,submission_kind,snapshot) VALUES (?,?,?,?,?,?,?,?,?,?,?)', (sid, eid, data.student_id.strip(), iso(started), iso(deadline), 'active', dump(data.work), iso(), None, None, None))
    return read_session(sid)
def require_session_student(sid, student_id):
    item=read_session(sid)
    if item['student_id'] != student_id: raise HTTPException(403, 'Accès à la session refusé.')
    return item
@app.get('/api/evaluation-sessions/{sid}')
def get_session(sid: str, student_id: str = Depends(student_guard)): return require_session_student(sid, student_id)
@app.put('/api/evaluation-sessions/{sid}/work')
def save_work(sid: str, data: WorkIn, student_id: str = Depends(student_guard)):
    session=require_session_student(sid, student_id)
    # The deadline predicate closes the check/update race: a late autosave can
    # never replace the snapshot selected by the server.
    with db() as con:
        cursor=con.execute("UPDATE evaluation_sessions SET work=?, updated_at=? WHERE id=? AND status='active' AND (deadline_at IS NULL OR deadline_at>?)", (dump(data.work), iso(), sid, iso()))
    if not cursor.rowcount:
        if session['status'] == 'active' and finish(sid, 'expired'): persist_assessment(sid)
        raise HTTPException(409, 'Cette évaluation ne peut plus être modifiée.')
    return {'saved': True}
def persist_assessment(sid):
    session=read_session(sid); evaluation=get_evaluation(session['evaluation_id'])
    result=AutomatedAssessmentService().assess(session['snapshot'] or session['work'], evaluation)
    with db() as con:
        con.execute('INSERT INTO automated_assessments VALUES (?,?,?) ON CONFLICT(session_id) DO UPDATE SET result=excluded.result, assessed_at=excluded.assessed_at', (sid,dump(result),iso()))
        grade_row=con.execute('SELECT * FROM grades WHERE session_id=?',(sid,)).fetchone()
    export_submission(evaluation, read_session(sid), result, as_dict(grade_row) if grade_row else None)
    return result
@app.post('/api/evaluation-sessions/{sid}/submit')
def submit(sid: str, student_id: str = Depends(student_guard)):
    session=require_session_student(sid, student_id)
    if session['status'] == 'active':
        if finish(sid, 'manual'): persist_assessment(sid)
    elif session['status'] not in ('submitted','locked'): raise HTTPException(409, 'Cette session ne peut pas être soumise.')
    return require_session_student(sid, student_id)
@app.get('/api/evaluations/{eid}/submissions')
def submissions(eid: str, _: None = __import__('fastapi').Depends(teacher_guard)):
    get_evaluation(eid)
    with db() as con: rows = con.execute("SELECT * FROM evaluation_sessions WHERE evaluation_id=? AND status IN ('submitted','locked') ORDER BY submitted_at DESC", (eid,)).fetchall()
    return [as_dict(row) for row in rows]
def score_summary(evaluation, session, grade_row=None, automated_row=None):
    rubric=evaluation.get('rubric_snapshot') or evaluation.get('criteria') or []
    grade=as_dict(grade_row) if grade_row else {'criterion_scores':{}}
    automatic=as_dict(automated_row)['result'] if automated_row else {}
    auto=automatic.get('automatic_earned_points',0); manual=sum(float(v) for v in grade.get('criterion_scores',{}).values())
    return {'automatic_score':auto,'manual_score':manual,'final_score':auto+manual,'maximum_score':sum(float(x.get('max_points',0)) for x in rubric),'corrected':bool(grade_row),'correction_status':'corrected' if grade_row else ('awaiting_correction' if session['status'] in ('submitted','locked') else 'not_submitted')}
@app.get('/api/evaluations/{eid}/results')
def evaluation_results(eid: str, _: None = Depends(teacher_guard)):
    evaluation=get_evaluation(eid)
    with db() as con:
        rows=con.execute('SELECT * FROM evaluation_sessions WHERE evaluation_id=? ORDER BY class_name, started_at',(eid,)).fetchall(); output=[]
        for row in rows:
            session=as_dict(row); grade_row=con.execute('SELECT * FROM grades WHERE session_id=?',(session['id'],)).fetchone(); auto_row=con.execute('SELECT * FROM automated_assessments WHERE session_id=?',(session['id'],)).fetchone()
            output.append({**session,**score_summary(evaluation,session,grade_row,auto_row)})
    return {'evaluation':evaluation,'sessions':output}
@app.get('/api/evaluation-sessions/{sid}/correction')
def correction_detail(sid: str, _: None = Depends(teacher_guard)):
    session=read_session(sid); evaluation=get_evaluation(session['evaluation_id'])
    with db() as con: grade_row=con.execute('SELECT * FROM grades WHERE session_id=?',(sid,)).fetchone(); auto_row=con.execute('SELECT * FROM automated_assessments WHERE session_id=?',(sid,)).fetchone()
    return {'session':session,'rubric':evaluation.get('rubric_snapshot') or evaluation.get('criteria') or [],'grade':as_dict(grade_row) if grade_row else {'criterion_scores':{},'criterion_comments':{},'general_feedback':''},'automated_assessment':as_dict(auto_row)['result'] if auto_row else None,'summary':score_summary(evaluation,session,grade_row,auto_row)}
@app.post('/api/evaluation-sessions/{sid}/grade')
def grade(sid: str, data: GradeIn, _: None = __import__('fastapi').Depends(teacher_guard)):
    session=read_session(sid); evaluation=get_evaluation(session['evaluation_id'])
    manual={str(item.get('id') or item.get('title')):float(item.get('max_points',0)) for item in (evaluation.get('rubric_snapshot') or evaluation.get('criteria') or []) if item.get('assessment_dimension','manual') == 'manual'}
    if any(key not in manual or value < 0 or value > manual[key] for key,value in data.criterion_scores.items()): raise HTTPException(422, 'Note de critère invalide.')
    if read_session(sid)['status'] not in ('submitted', 'locked'): raise HTTPException(409, 'La copie doit être soumise avant correction.')
    with db() as con:
        con.execute('INSERT INTO grade_history VALUES (?,?,?,?,?,?)',(new_id(),sid,dump(data.criterion_scores),dump(data.criterion_comments),data.general_feedback,iso()))
        con.execute('INSERT INTO grades VALUES (?,?,?,?,?) ON CONFLICT(session_id) DO UPDATE SET criterion_scores=excluded.criterion_scores, criterion_comments=excluded.criterion_comments, general_feedback=excluded.general_feedback, saved_at=excluded.saved_at', (sid, dump(data.criterion_scores), dump(data.criterion_comments), data.general_feedback, iso()))
    # Keep the existing local export aligned with the latest manual correction.
    persist_assessment(sid)
    return {'saved': True}
@app.get('/api/evaluation-sessions/{sid}/export/{filename}')
def download_export(sid: str, filename: str, _: None = Depends(teacher_guard)):
    session=read_session(sid); evaluation=get_evaluation(session['evaluation_id'])
    with db() as con:
        automated_row=con.execute('SELECT * FROM automated_assessments WHERE session_id=?',(sid,)).fetchone()
        grade_row=con.execute('SELECT * FROM grades WHERE session_id=?',(sid,)).fetchone()
    if not automated_row: raise HTTPException(404, 'Aucun export disponible pour cette copie.')
    folder=export_submission(evaluation,session,as_dict(automated_row)['result'],as_dict(grade_row) if grade_row else None)
    allowed={f'{submission_stem(session)}.txt', f'{submission_stem(session)}.json'}
    if filename not in allowed: raise HTTPException(404, 'Fichier d’export introuvable.')
    media_type = 'text/plain' if filename.endswith('.txt') else 'application/json'
    return FileResponse(folder / filename, filename=filename, media_type=media_type)
@app.get('/api/evaluation-sessions/{sid}/export-folder')
def export_folder_for_submission(sid: str, _: None = Depends(teacher_guard)):
    session=read_session(sid); evaluation=get_evaluation(session['evaluation_id'])
    with db() as con:
        automated_row=con.execute('SELECT * FROM automated_assessments WHERE session_id=?',(sid,)).fetchone()
        grade_row=con.execute('SELECT * FROM grades WHERE session_id=?',(sid,)).fetchone()
    if not automated_row: raise HTTPException(404, 'Aucun export disponible pour cette copie.')
    folder=export_submission(evaluation, session, as_dict(automated_row)['result'], as_dict(grade_row) if grade_row else None)
    stem=submission_stem(session)
    return {'directory': str(folder), 'root_directory': export_directory(), 'txt_filename': f'{stem}.txt', 'json_filename': f'{stem}.json'}
@app.get('/api/evaluation-sessions/{sid}/grade')
def get_grade(sid: str, _: None = __import__('fastapi').Depends(teacher_guard)):
    read_session(sid)
    with db() as con: row = con.execute('SELECT * FROM grades WHERE session_id=?', (sid,)).fetchone()
    return as_dict(row) if row else {'criterion_scores': {}, 'criterion_comments': {}, 'general_feedback': ''}
@app.get('/api/evaluation-sessions/{sid}/automated-assessment')
def automated_assessment(sid: str, _: None = Depends(teacher_guard)):
    read_session(sid)
    with db() as con: row=con.execute('SELECT * FROM automated_assessments WHERE session_id=?',(sid,)).fetchone()
    if not row: raise HTTPException(404, 'Aucune évaluation automatique disponible.')
    return as_dict(row)

def validate_rubric(data: RubricIn):
    if len({item.id for item in data.criteria}) != len(data.criteria): raise HTTPException(422, 'Les identifiants des critères doivent être uniques.')
    total = sum(item.max_points for item in data.criteria)
    if abs(total - data.max_points) > 0.0001: raise HTTPException(422, 'Le total des critères doit correspondre à la note maximale.')
@app.get('/api/rubrics')
def list_rubrics(_: None = __import__('fastapi').Depends(teacher_guard)):
    with db() as con: rows=con.execute('SELECT * FROM rubrics ORDER BY updated_at DESC').fetchall()
    return [as_dict(row) for row in rows]
@app.post('/api/rubrics')
def create_rubric(data: RubricIn, _: None = __import__('fastapi').Depends(teacher_guard)):
    validate_rubric(data); rid=new_id()
    with db() as con: con.execute('INSERT INTO rubrics VALUES (?,?,?,?,?,?)',(rid,data.name,data.max_points,dump([item.model_dump() for item in data.criteria]),iso(),iso()))
    return {'id':rid, **data.model_dump()}
@app.put('/api/rubrics/{rid}')
def update_rubric(rid: str, data: RubricIn, _: None = __import__('fastapi').Depends(teacher_guard)):
    validate_rubric(data)
    with db() as con:
        if not con.execute('SELECT 1 FROM rubrics WHERE id=?',(rid,)).fetchone(): raise HTTPException(404,'Grille introuvable')
        con.execute('UPDATE rubrics SET name=?,max_points=?,criteria=?,updated_at=? WHERE id=?',(data.name,data.max_points,dump([item.model_dump() for item in data.criteria]),iso(),rid))
    return {'id':rid, **data.model_dump()}
@app.delete('/api/rubrics/{rid}')
def delete_rubric(rid: str, _: None = __import__('fastapi').Depends(teacher_guard)):
    with db() as con: con.execute('DELETE FROM rubrics WHERE id=?',(rid,))
    return {'deleted':True}
