(() => {
    const links = Array.from(document.querySelectorAll('.race-article .jump a'));
    const sections = links.map(link => document.getElementById(link.getAttribute('href').slice(1)));
    if (!links.length || sections.some(section => !section)) return;
    let previous = -1;

    function updateTOC() {
        let active = 0;
        sections.forEach((section, i) => {
            if (section.getBoundingClientRect().top < Math.max(140, window.innerHeight * .32)) active = i;
        });
        if (window.scrollY > 0 && window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2) active = sections.length - 1;
        if (active === previous) return;
        previous = active;
        links.forEach((link, i) => {
            if (i === active) link.setAttribute('aria-current', 'location');
            else link.removeAttribute('aria-current');
        });
        const current = links[active];
        const nav = current.parentElement;
        if (nav && nav.scrollWidth > nav.clientWidth) {
            nav.scrollLeft += current.getBoundingClientRect().left - nav.getBoundingClientRect().left
                - Math.max(0, (nav.clientWidth - current.offsetWidth) / 2);
        }
    }
    addEventListener('scroll', updateTOC, { passive: true });
    addEventListener('resize', updateTOC);
    updateTOC();
})();
