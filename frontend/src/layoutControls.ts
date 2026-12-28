/** Small local layout controls; kept independent from execution state. */
export function mountLayoutControls() {
  window.setTimeout(() => {
    const main = document.querySelector('main') as HTMLElement | null;
    const work = document.querySelector('.work') as HTMLElement | null;
    const toolbar = document.querySelector('.symbols') as HTMLElement | null;
    if (!main || !work || !toolbar || document.querySelector('.layout-controls')) return;
    const controls = document.createElement('span');
    controls.className = 'layout-controls';
    controls.innerHTML = '<button type="button" aria-pressed="true">Masquer la RAM</button> Console <input aria-label="Hauteur de la console" type="range" min="120" max="420" value="190">';
    const button = controls.querySelector('button') as HTMLButtonElement;
    const height = controls.querySelector('input') as HTMLInputElement;
    button.addEventListener('click', () => {
      const hidden = work.classList.contains('ram-hidden');
      work.classList.toggle('ram-hidden', !hidden);
      button.textContent = hidden ? 'Masquer la RAM' : 'Afficher la RAM';
      button.setAttribute('aria-pressed', String(hidden));
    });
    height.addEventListener('input', () => {
      main.style.setProperty('--console-height', `${height.value}px`);
    });
    toolbar.insertBefore(controls, toolbar.lastElementChild);
  }, 0);
}
