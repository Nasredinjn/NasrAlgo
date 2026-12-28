"""Parser for AlgoLab's intentionally small, documented French pseudocode."""
import re
import unicodedata
from .ast_nodes import *
from .errors import AlgoError

def fold(value: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFD', value.lower()) if unicodedata.category(c) != 'Mn')

def clean(line: str) -> str:
    # comments outside strings
    quote = False; result = []
    for i, char in enumerate(line):
        if char == '"' and (i == 0 or line[i-1] != '\\'): quote = not quote
        if not quote and line[i:i+2] == '//': break
        result.append(char)
    return ''.join(result).strip()

class Parser:
    def __init__(self, source: str):
        self.lines = [(i + 1, clean(v)) for i, v in enumerate(source.splitlines())]
        self.index = 0
    def current(self):
        while self.index < len(self.lines) and not self.lines[self.index][1]: self.index += 1
        return self.lines[self.index] if self.index < len(self.lines) else (0, '')
    def take(self):
        item = self.current(); self.index += 1; return item
    def parse(self):
        line, text = self.take()
        found = re.match(r'^algorithme\s+([\w_]+)$', text, re.I)
        if not found: raise AlgoError('syntaxique', 'Le programme doit commencer par « Algorithme Nom ». ', line)
        declarations = {}; constants = {}
        # Header sections may be placed in either order, but only before Début.
        seen_sections = set()
        while True:
            line, text = self.current(); section = fold(text)
            if section == 'debut': self.take(); break
            if section not in ('constantes', 'variables'):
                raise AlgoError('syntaxique', 'Les mots-clés Constantes, Variables ou Début sont attendus.', line)
            if section in seen_sections:
                raise AlgoError('syntaxique', f'La section « {text} » ne peut apparaître qu’une fois.', line)
            seen_sections.add(section); self.take()
            if section == 'constantes':
                while True:
                    line, text = self.current()
                    if fold(text) in ('variables', 'debut', 'constantes'): break
                    m = re.match(r'^(\w+)\s*(?:←|=)\s*(.+)$', text)
                    if not m: raise AlgoError('syntaxique', 'Constante attendue : NOM ← valeur.', line)
                    key=m.group(1).lower()
                    if key in constants or key in declarations: raise AlgoError('sémantique', f'Nom déjà utilisé : « {m.group(1)} ».', line)
                    constants[key]=m.group(2); self.take()
            else:
                while True:
                    line, text = self.current()
                    if fold(text) in ('constantes', 'debut', 'variables'): break
                    m = re.match(r'^([\w_\s,]+)\s*:\s*(Entier|Réel|Reel|Booléen|Booleen|Chaine|Chaîne|Caractere|Caractère)$', text, re.I)
                    if not m: raise AlgoError('syntaxique', 'Déclaration attendue : a, b : Entier.', line)
                    typ = {
                        'entier': 'Entier',
                        'reel': 'Réel',
                        'booleen': 'Booléen',
                        'chaine': 'Chaîne',
                        'caractere': 'Caractère',
                    }[fold(m.group(2))]
                    for name in [x.strip() for x in m.group(1).split(',')]:
                        if not re.match(r'^[A-Za-z_]\w*$', name): raise AlgoError('sémantique', f'Nom de variable invalide : « {name} ». ', line)
                        key = name.lower()
                        if key in declarations or key in constants: raise AlgoError('sémantique', f'Nom déjà utilisé : « {name} ».', line)
                        declarations[key] = typ
                    self.take()
        body = self.block({'fin'})
        line, text = self.take()
        if fold(text) != 'fin': raise AlgoError('syntaxique', 'Le mot-clé Fin est attendu.', line)
        return Program(1, found.group(1), declarations, body, constants)
    def block(self, endings):
        nodes=[]
        while True:
            line, text = self.current(); token = fold(text.split()[0]) if text else ''
            # Calls such as Ecrire(x) have no whitespace after their keyword.
            keyword = re.match(r'^([A-Za-zÀ-ÿ]+)', text)
            if keyword: token = fold(keyword.group(1))
            if token in endings or not text: return nodes
            self.take()
            if token == 'ecrire': nodes.append(Write(line, self.args(text, 'Ecrire')))
            elif token == 'lire': nodes.append(Read(line, self.args(text, 'Lire')))
            elif token == 'si':
                m=re.match(r'^si\s+(.+)\s+alors$', text, re.I)
                if not m: raise AlgoError('syntaxique','Syntaxe : Si condition Alors.',line)
                yes=self.block({'sinon','finsi'}); _, end=self.current(); no=[]
                if fold(end)=='sinon': self.take(); no=self.block({'finsi'})
                l,end=self.take()
                if fold(end)!='finsi': raise AlgoError('syntaxique','FinSi attendu.',l)
                nodes.append(If(line,m.group(1),yes,no))
            elif token == 'pour':
                m=re.match(r'^pour\s+(\w+)\s+de\s+(.+)\s+[àa]\s+(.+?)(?:\s+pas\s+(.+?))?\s+faire$',text,re.I)
                if not m: raise AlgoError('syntaxique','Syntaxe : Pour i de 1 à 10 [Pas 1] Faire.',line)
                body=self.block({'finpour'}); l,end=self.take()
                if fold(end)!='finpour': raise AlgoError('syntaxique','FinPour attendu.',l)
                nodes.append(For(line,m.group(1),m.group(2),m.group(3),m.group(4) or '1',body))
            elif token == 'tantque':
                m=re.match(r'^tantque\s+(.+)\s+faire$',text,re.I)
                if not m: raise AlgoError('syntaxique','Syntaxe : TantQue condition Faire.',line)
                body=self.block({'fintantque'}); l,end=self.take()
                if fold(end)!='fintantque': raise AlgoError('syntaxique','FinTantQue attendu.',l)
                nodes.append(While(line,m.group(1),body))
            elif token == 'repeter':
                body=self.block({'jusqua'}); l,end=self.take(); m=re.match(r"^jusqu(?:'|’)a\s+(.+)$",fold(end),re.I)
                if not m: raise AlgoError('syntaxique',"Jusqu'à condition attendu.",l)
                nodes.append(Repeat(line,body,m.group(1)))
            else:
                m=re.match(r'^(\w+)\s*←\s*(.+)$',text)
                if not m: raise AlgoError('syntaxique',f'Instruction inconnue : « {text} ». ',line)
                nodes.append(Assignment(line,m.group(1),m.group(2)))
    def args(self, text, word):
        m=re.match(r'^'+word+r'\s*\((.*)\)$',text,re.I)
        if not m: raise AlgoError('syntaxique',f'Syntaxe : {word}(...).', self.lines[self.index-1][0])
        return [x.strip() for x in re.split(r',(?=(?:[^\"]*\"[^\"]*\")*[^\"]*$)',m.group(1)) if x.strip()]
def parse(source): return Parser(source).parse()
