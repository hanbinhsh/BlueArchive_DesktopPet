export function setupFilterDisclosure(buttonId: string) {
  const button = document.getElementById(buttonId)!;
  const controls = document.getElementById(button.getAttribute('aria-controls')!)!;
  button.addEventListener('click', () => {
    controls.hidden = !controls.hidden;
    button.setAttribute('aria-expanded', String(!controls.hidden));
  });
}
