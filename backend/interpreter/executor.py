import ast, re, time
from dataclasses import dataclass, field
from .errors import AlgoError
from .ast_nodes import *
from .parser import fold

@dataclass
class Session:
    program: Program; debug: bool=False; values: dict=field(default_factory=dict); output:list=field(default_factory=list)
    pending: object=None; pending_names:list=field(default_factory=list); stopped:bool=False; steps:int=0; max_steps:int=10000; started:float=field(default_factory=time.monotonic)
    input_history: list=field(default_factory=list)
    completed_reads: int=0
    resume_debug_after_input: bool=False
    last_read: object=None

class Engine:
    def __init__(self, program, debug=False):
        self.s=Session(program, debug)
        self.inputs = iter(())
        self.iterator = None
        # Constants are evaluated once, in declaration order, and then remain read-only.
        for name, expression in program.constants.items():
            self.s.values[name] = self.expression(expression, 0)
    def event(self, status='paused', node=None, changed=None, error=None):
        variables = [{'name':n,'type':'Constante','value':self.s.values.get(n), 'constant':True} for n in self.s.program.constants]
        variables += [{'name':n,'type':t,'value':self.s.values.get(n)} for n,t in self.s.program.declarations.items()]
        event = {'status':status, 'line':node.line if node else None, 'instruction':type(node).__name__ if node else None, 'variables':variables, 'changed_variables':changed or [], 'output':self.s.output[:], 'error':error}
        if self.s.pending:
            event['input_variables'] = [{'name':name, 'type':self.s.program.declarations[name.lower()]} for name in self.s.pending_names]
        return event
    def expression(self, source, line):
        text=source
        text=re.sub(r'(?<![<>=!])=(?!=)', '==', text); text=text.replace('≠','!=').replace('≤','<=').replace('≥','>=')
        text=re.sub(r'\bDiv\b','//',text,flags=re.I); text=re.sub(r'\bMod\b','%',text,flags=re.I)
        text=re.sub(r'\bET\b','and',text,flags=re.I); text=re.sub(r'\bOU\b','or',text,flags=re.I); text=re.sub(r'\bNON\b','not ',text,flags=re.I)
        text=re.sub(r'\bVrai\b','True',text,flags=re.I); text=re.sub(r'\bFaux\b','False',text,flags=re.I)
        names={n:v for n,v in self.s.values.items() if v is not None}
        try:
            tree=ast.parse(text,mode='eval')
            allowed=(ast.Expression,ast.BinOp,ast.UnaryOp,ast.BoolOp,ast.Compare,ast.Name,ast.Load,ast.Constant,ast.Add,ast.Sub,ast.Mult,ast.Div,ast.FloorDiv,ast.Mod,ast.USub,ast.Not,ast.And,ast.Or,ast.Eq,ast.NotEq,ast.Lt,ast.LtE,ast.Gt,ast.GtE)
            if any(not isinstance(x,allowed) for x in ast.walk(tree)): raise ValueError()
            return self._evaluate(tree.body, names)
        except NameError as e: raise AlgoError('sémantique',f'Variable non déclarée ou non initialisée : {e.args[0].split(chr(39))[1]}.',line)
        except ZeroDivisionError: raise AlgoError('exécution','Division par zéro.',line)
        except Exception: raise AlgoError('sémantique',f'Expression invalide : « {source} ». ',line)
    def _evaluate(self, node, names):
        """Evaluate the already-whitelisted expression AST; never execute Python source."""
        if isinstance(node, ast.Constant): return node.value
        if isinstance(node, ast.Name): return names[node.id.lower()]
        if isinstance(node, ast.UnaryOp):
            value=self._evaluate(node.operand,names); return -value if isinstance(node.op,ast.USub) else not value
        if isinstance(node, ast.BinOp):
            a,b=self._evaluate(node.left,names),self._evaluate(node.right,names)
            return {ast.Add:lambda:a+b,ast.Sub:lambda:a-b,ast.Mult:lambda:a*b,ast.Div:lambda:a/b,ast.FloorDiv:lambda:a//b,ast.Mod:lambda:a%b}[type(node.op)]()
        if isinstance(node, ast.BoolOp):
            values=[self._evaluate(v,names) for v in node.values]
            return all(values) if isinstance(node.op,ast.And) else any(values)
        if isinstance(node, ast.Compare):
            a=self._evaluate(node.left,names)
            for op,right in zip(node.ops,node.comparators):
                b=self._evaluate(right,names); ok={ast.Eq:a==b,ast.NotEq:a!=b,ast.Lt:a<b,ast.LtE:a<=b,ast.Gt:a>b,ast.GtE:a>=b}[type(op)]
                if not ok:return False
                a=b
            return True
        raise ValueError('Expression non autorisée')
    def check(self):
        self.s.steps+=1
        if self.s.steps>self.s.max_steps or time.monotonic()-self.s.started>5: raise AlgoError('exécution','Limite d’exécution dépassée (boucle potentiellement infinie).')
    def run_nodes(self,nodes):
        for node in nodes:
            self.check(); yield node
            if isinstance(node,Assignment):
                n=node.name.lower()
                if n in self.s.program.constants: raise AlgoError('sémantique',f'La constante « {node.name} » ne peut pas être modifiée.',node.line)
                if n not in self.s.program.declarations: raise AlgoError('sémantique',f'La variable « {node.name} » n’est pas déclarée.',node.line)
                self.s.values[n]=self.expression(node.expression,node.line)
            elif isinstance(node,Write): self.s.output += [str(self.expression(x,node.line)) for x in node.expressions]
            elif isinstance(node,Read):
                for name in node.names:
                    if name.lower() not in self.s.program.declarations: raise AlgoError('sémantique',f'La variable « {name} » n’est pas déclarée.',node.line)
                # During a replay, consume values already supplied. Otherwise
                # stop here and let the console request the next value.
                self.s.pending = node
                self.s.pending_names = list(node.names)
                while self.s.pending_names:
                    try: self.provide(next(self.inputs), remember=False)
                    except StopIteration: return
            elif isinstance(node,If): yield from self.run_nodes(node.yes if self.expression(node.condition,node.line) else node.no)
            elif isinstance(node,For):
                n=node.name.lower(); start=self.expression(node.start,node.line); end=self.expression(node.end,node.line); step=self.expression(node.step,node.line)
                if not step: raise AlgoError('exécution','Le pas ne peut pas être zéro.',node.line)
                value=start
                while (step>0 and value<=end) or (step<0 and value>=end): self.s.values[n]=value; yield from self.run_nodes(node.body); value+=step
            elif isinstance(node,While):
                while self.expression(node.condition,node.line): yield from self.run_nodes(node.body)
            elif isinstance(node,Repeat):
                while True:
                    yield from self.run_nodes(node.body)
                    if self.expression(node.condition,node.line): break
    def execute(self, inputs=None):
        # An interrupted program is deterministically replayed with the values
        # already supplied. This keeps the execution model small and safe while
        # preserving the exact visible state at each input boundary.
        if inputs is None and self.s.input_history:
            self.s.values={}; self.s.output=[]; self.s.pending=None; self.s.pending_names=[]; self.s.steps=0; self.s.started=time.monotonic()
            for name, expression in self.s.program.constants.items():
                self.s.values[name] = self.expression(expression, 0)
        self.inputs=iter(self.s.input_history if inputs is None else inputs or [])
        for node in self.run_nodes(self.s.program.body):
            pass
        if self.s.pending:
            return self.event('waiting_input', self.s.pending)
        return self.event('completed')
    def step(self):
        """Advance exactly to the next executable instruction.

        ``run_nodes`` yields immediately before applying an instruction, which
        makes the displayed line and the RAM state deterministic for the visual
        debugger. Resuming the generator applies that instruction then stops at
        the following one.
        """
        if self.s.resume_debug_after_input:
            return self.resume_debug_after_input()
        if self.iterator is None:
            self.iterator = self.run_nodes(self.s.program.body)
        try:
            node = next(self.iterator)
            return self.event('paused', node)
        except StopIteration:
            self.iterator = None
            return self.event('waiting_input', self.s.pending) if self.s.pending else self.event('completed')
    def provide(self, value, remember=True):
        if not self.s.pending: raise AlgoError('exécution','Aucune entrée n’est attendue.')
        node=self.s.pending
        name=self.s.pending_names[0]
        typ=self.s.program.declarations[name.lower()]
        if typ=='Booléen' and fold(str(value)) not in ('vrai', 'faux'):
            raise AlgoError('entrée',f'Valeur invalide pour {name} ({typ}).',node.line)
        try: v={'Entier':int,'Réel':float,'Booléen':lambda x: fold(str(x))=='vrai','Chaîne':str,'Caractère':str}[typ](value)
        except ValueError: raise AlgoError('entrée',f'Valeur invalide pour {name} ({typ}).',node.line)
        if typ=='Caractère' and len(v)!=1: raise AlgoError('entrée',f'{name} doit contenir un caractère.',node.line)
        if remember: self.s.input_history.append(value)
        self.s.pending_names.pop(0)
        self.s.values[name.lower()]=v
        if not self.s.pending_names:
            self.s.pending=None
            self.s.completed_reads += 1
            self.s.last_read=node

    def resume_debug_after_input(self):
        """Replay accepted values up to the instruction following ``Lire``."""
        target = self.s.completed_reads
        self.s.values={}; self.s.output=[]; self.s.pending=None; self.s.pending_names=[]
        self.s.steps=0; self.s.started=time.monotonic(); self.s.completed_reads=0
        for name, expression in self.s.program.constants.items():
            self.s.values[name] = self.expression(expression, 0)
        self.inputs=iter(self.s.input_history)
        self.iterator=self.run_nodes(self.s.program.body)
        self.s.resume_debug_after_input=False
        try:
            while True:
                node=next(self.iterator)
                if self.s.completed_reads >= target:
                    return self.event('paused', node)
        except StopIteration:
            self.iterator=None
            return self.event('completed')
