import { invoke } from '@tauri-apps/api/core';

const CLASSES = ['TCLSFH-1', 'TCLSFH-2', 'TCS-1', 'TCS-2'];
type Hooks = { getCode: () => string };
const isDesktop = () => '__TAURI_INTERNALS__' in window;

const el = <T extends keyof HTMLElementTagNameMap>(tag: T, text?: string) => {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  return node;
};

export function mountSubmission(hooks: Hooks) {
  const header = document.querySelector('header');
  if (!header) { requestAnimationFrame(() => mountSubmission(hooks)); return; }
  if (header.querySelector('.submission-entry')) return;
  const button = el('button', 'Soumettre mon algorithme');
  button.className = 'accent submission-entry';
  button.type = 'button';
  button.onclick = () => openSubmission(hooks);
  const teacher = el('button', 'Copies');
  teacher.type = 'button';
  teacher.title = 'Ouvrir le dossier des copies (professeur)';
  teacher.onclick = () => {
    if (!isDesktop()) { alert('Cette action est disponible dans la version Windows installée de NasrAlgo.'); return; }
    invoke('open_submissions_folder').catch(() => alert('Impossible d’ouvrir le dossier des copies.'));
  };
  header.append(button, teacher);
}

function openSubmission(hooks: Hooks) {
  const dialog = document.createElement('dialog');
  dialog.className = 'evaluation-panel';
  const close = () => dialog.remove();
  dialog.addEventListener('close', close);
  const title = el('h2', 'Soumettre mon algorithme');
  const form = el('form'); form.className = 'form';
  const group = document.createElement('select');
  [['1', 'Monôme'], ['2', 'Binôme'], ['3', 'Trinôme']].forEach(([value, label]) => group.append(new Option(label, value)));
  const classSelect = document.createElement('select');
  classSelect.append(new Option('Sélectionnez votre classe', ''));
  CLASSES.forEach(name => classSelect.append(new Option(name, name)));
  const numbers = el('div');
  const redraw = () => { numbers.replaceChildren(); for (let i = 0; i < Number(group.value); i++) { const input = document.createElement('input'); input.required = true; input.inputMode = 'numeric'; input.placeholder = `Numéro de l’élève ${i + 1}`; input.pattern = '[0-9]+'; numbers.append(input); } };
  group.onchange = redraw; redraw();
  const field = (label: string, input: HTMLElement) => { const wrap = el('label', label); wrap.append(input); return wrap; };
  const message = el('p'); message.className = 'form-error';
  const submit = el('button', 'Vérifier avant la soumission'); submit.className = 'accent'; submit.type = 'submit';
  form.append(field('Composition du groupe', group), field('Classe', classSelect), numbers, message, submit);
  form.onsubmit = event => { event.preventDefault(); const memberNumbers = [...numbers.querySelectorAll('input')].map(input => input.value.trim());
    if (!hooks.getCode().trim()) { message.textContent = 'L’algorithme ne peut pas être vide.'; return; }
    if (!classSelect.value) { message.textContent = 'Sélectionnez votre classe.'; return; }
    if (memberNumbers.some(value => !/^\d+$/.test(value))) { message.textContent = 'Saisissez tous les numéros d’élèves.'; return; }
    if (new Set(memberNumbers).size !== memberNumbers.length) { message.textContent = 'Un même numéro ne peut pas être répété.'; return; }
    confirm(dialog, hooks, classSelect.value, Number(group.value), memberNumbers);
  };
  dialog.append(title, form); document.body.append(dialog); dialog.showModal();
}

function confirm(dialog: HTMLDialogElement, hooks: Hooks, className: string, groupSize: number, memberNumbers: string[]) {
  const groupName = ['Monôme', 'Binôme', 'Trinôme'][groupSize - 1];
  const base = `${className}_${['Monome', 'Binome', 'Trinome'][groupSize - 1]}_${memberNumbers.join('-')}`;
  const notice = el('p', `Classe : ${className} · ${groupName} · Élève(s) : ${memberNumbers.join(', ')}`);
  const files = el('p', `Fichiers : ${base}_horodatage.algo et ${base}_horodatage.txt`);
  const error = el('p'); error.className = 'form-error';
  const back = el('button', 'Modifier'); back.type = 'button'; back.onclick = () => { dialog.close(); openSubmission(hooks); };
  const send = el('button', 'Confirmer la soumission'); send.className = 'accent'; send.type = 'button';
  send.onclick = async () => { send.disabled = true; error.textContent = 'Enregistrement des fichiers…'; try {
      const result = isDesktop()
        ? await invoke<{directory:string; algoFilename:string; txtFilename:string}>('save_student_submission', { request: { className, groupSize, memberNumbers, source: hooks.getCode() } })
        : { algoFilename: `${base}.algo`, txtFilename: `${base}.txt`, directory: 'Téléchargements (mode développement navigateur)' };
      const closeButton = el('button', 'Fermer'); closeButton.type = 'button'; closeButton.onclick = () => dialog.close();
      const storageMessage = isDesktop()
        ? `Fichiers créés automatiquement : ${result.algoFilename} et ${result.txtFilename}`
        : 'En mode navigateur, la sauvegarde automatique dans Documents est disponible uniquement dans l’application Windows installée.';
      dialog.replaceChildren(el('h2', 'Soumission réussie'), el('p', 'Votre algorithme a été soumis avec succès.'), notice, el('p', storageMessage), el('p', `Emplacement : ${result.directory}`), closeButton);
    } catch (reason) { error.textContent = reason instanceof Error ? reason.message : 'Écriture impossible. Réessayez.'; send.disabled = false; }
  };
  dialog.replaceChildren(el('h2', 'Confirmer la soumission'), notice, files, error, back, send);
}

