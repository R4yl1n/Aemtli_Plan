// Kopiert den Text aus data-kopieren in die Zwischenablage (Einladungscode und -link, wg/detail.html).
// Die Rückmeldung erscheint im Button selbst, weil eine kurze Änderung dort am ehesten gesehen wird.
document.querySelectorAll("[data-kopieren]").forEach((knopf) => {
  const beschriftung = knopf.textContent;
  knopf.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(knopf.dataset.kopieren);
      knopf.textContent = "Kopiert ✓";               // Haken plus Text, nicht nur Farbe (Persona Marco)
    } catch {
      // Ohne HTTPS oder ohne Berechtigung gibt es keine Zwischenablage: Text zum Kopieren von Hand anbieten
      window.prompt("Zum Kopieren markieren:", knopf.dataset.kopieren);
      return;
    }
    setTimeout(() => { knopf.textContent = beschriftung; }, 2000);
  });
});
