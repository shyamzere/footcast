"use strict";
/* Runs before the page is drawn, so a saved light or dark choice never flashes the wrong way. Without one, the device decides. */
try {
  const t = localStorage.getItem("footcast-theme");
  if (t === "light" || t === "dark") document.documentElement.dataset.theme = t;
} catch { /* private window */ }
