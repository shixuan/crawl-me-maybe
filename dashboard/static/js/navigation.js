import { fetchVersion } from "./api.js";

function bindDrawer() {
  const menu = document.querySelector("#menu");
  const drawer = document.querySelector("#drawer");
  menu.onclick = () => {
    drawer.showModal();
    menu.setAttribute("aria-expanded", "true");
  };
  drawer.onclose = () => menu.setAttribute("aria-expanded", "false");
  drawer.onclick = event => {
    if (event.target.closest("a")) drawer.close();
    if (event.target !== drawer) return;
    const box = drawer.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right) drawer.close();
  };
  return drawer;
}

export function bindNavigation(initializers) {
  const drawer = bindDrawer();
  const pages = new Map([...document.querySelectorAll("[data-page]")].map(el => [el.dataset.page, el]));
  const links = drawer.querySelectorAll("nav a");
  const positions = new Map();
  let current;
  history.scrollRestoration = "manual";

  function navigate() {
    const route = location.hash.slice(2) || "dashboard";
    const next = pages.has(route) ? route : "dashboard";
    if (location.hash && location.hash !== `#/${next}`) history.replaceState(null, "", `#/${next}`);
    if (next === current) return;
    // Browser history can change the page while a modal is still open.
    for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close();

    if (current) {
      positions.set(current, window.scrollY);
      pages.get(current).hidden = true;
    }
    const page = pages.get(next);
    page.hidden = false;
    for (const link of links) {
      if (link.hash === `#/${next}`) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    document.title = next === "dashboard" ? "crawl me maybe" : `${page.querySelector("h2").textContent} · crawl me maybe`;
    if (!positions.has(next)) initializers[next]?.();
    current = next;
    window.scrollTo(0, positions.get(next) ?? 0);
  }

  window.addEventListener("hashchange", navigate);
  navigate();
  fetchVersion().then(version => {
    if (version) document.querySelector("#version").textContent = `v${version}`;
  }).catch(error => console.warn("Could not load the installed version", error));
}
