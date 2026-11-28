// Use the platform only to order the links. Both stores remain available.
const isAndroid = /Android/i.test(navigator.userAgent);
if (isAndroid) {
  for (const links of document.querySelectorAll("[data-store-links]")) {
    const android = links.querySelector('[data-store="android"]');
    if (android) links.prepend(android);
  }
}
