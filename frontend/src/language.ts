import type * as monaco from 'monaco-editor';

export function registerAlgoLab(api: typeof monaco) {
  api.languages.register({ id: 'algolab' });
  api.languages.setMonarchTokensProvider('algolab', {
    ignoreCase: true,
    keywords: ['Algorithme','Constantes','Variables','Début','Debut','Fin','Si','Alors','Sinon','FinSi','Pour','de','à','Pas','Faire','FinPour','TantQue','FinTantQue','Répéter','Repeter','Jusqu','Jusqua','Lire','Ecrire','Div','Mod','ET','OU','NON','Vrai','Faux'],
    typeKeywords: ['Entier','Réel','Reel','Booléen','Booleen','Chaîne','Chaine','Caractère','Caractere'],
    tokenizer: { root: [
      [/\/\/.*$/, 'comment'], [/["].*?["]/, 'string'],
      [/[a-zA-ZÀ-ÿ_][\wÀ-ÿ]*/, {cases:{'@keywords':'keyword','@typeKeywords':'type','@default':'identifier'}}],
      [/←|≤|≥|≠|!=|<=|>=|[+\-*/=<>]/, 'operator'], [/\d+(\.\d+)?/, 'number']
    ]}
  });
  api.editor.defineTheme('algolab-dark', {base:'vs-dark',inherit:true,rules:[
    {token:'keyword',foreground:'c084fc',fontStyle:'bold'}, {token:'type',foreground:'22d3ee'}, {token:'string',foreground:'a3e635'}, {token:'number',foreground:'fb923c'}, {token:'comment',foreground:'64748b'}, {token:'operator',foreground:'fda4af'}
  ],colors:{}});
  api.editor.defineTheme('algolab-light', {base:'vs',inherit:true,rules:[
    {token:'keyword',foreground:'0f766e',fontStyle:'bold'}, {token:'type',foreground:'7c3aed',fontStyle:'bold'}, {token:'string',foreground:'b45309'}, {token:'number',foreground:'2563eb'}, {token:'comment',foreground:'64748b',fontStyle:'italic'}, {token:'operator',foreground:'0f766e'}
  ],colors:{'editor.background':'#ffffff','editor.foreground':'#1e293b','editorLineNumber.foreground':'#94a3b8','editorLineNumber.activeForeground':'#0f766e','editor.lineHighlightBackground':'#f0fdfa','editor.selectionBackground':'#ccfbf1','editor.inactiveSelectionBackground':'#e2e8f0','editorIndentGuide.background1':'#e2e8f0'}});
}
