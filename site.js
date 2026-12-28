/*
 * site.js — small progressive enhancements. Every page works without it.
 *
 *   1. a Copy button on each code block (plus a bar naming the file, if any)
 *   2. a "#" link on each heading, for sharing a link to a section
 */
(() => {
    "use strict";

    const COPIED_MS = 1600;

    /* navigator.clipboard needs a secure context, which file:// pages aren't. */
    async function copyText(text) {
        if (navigator.clipboard && window.isSecureContext) {
            return navigator.clipboard.writeText(text);
        }
        const area = document.createElement("textarea");
        area.value = text;
        area.style.position = "fixed";
        area.style.opacity = "0";
        document.body.append(area);
        area.select();
        const ok = document.execCommand("copy");
        area.remove();
        if (!ok) throw new Error("copy command was refused");
    }

    function copyButton(code, label) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "copy-button";
        button.textContent = "Copy";
        button.setAttribute("aria-label", label);
        let timer;
        button.addEventListener("click", async () => {
            let result = "Copied";
            try {
                await copyText(code.textContent);
            } catch (error) {
                console.warn("Copy failed:", error);
                result = "Press Ctrl+C";
                getSelection().selectAllChildren(code);   // leave it selected for a manual copy
            }
            button.textContent = result;
            clearTimeout(timer);
            timer = setTimeout(() => { button.textContent = "Copy"; }, COPIED_MS);
        });
        return button;
    }

    for (const pre of document.querySelectorAll("pre")) {
        const code = pre.querySelector("code");
        if (!code) continue;
        const wrap = document.createElement("div");
        wrap.className = "code-block";
        pre.replaceWith(wrap);
        const file = pre.dataset.file;
        if (file) {
            const head = document.createElement("div");
            head.className = "code-head";
            head.textContent = file;
            wrap.classList.add("has-head");
            wrap.append(head);
        }
        wrap.append(pre, copyButton(code, file ? `Copy ${file}` : "Copy code"));
    }

    for (const heading of document.querySelectorAll("section > h2[id], section > h3[id]")) {
        const link = document.createElement("a");
        link.className = "heading-link";
        link.href = `#${heading.id}`;
        link.textContent = "#";
        link.setAttribute("aria-label", `Link to “${heading.textContent.trim()}”`);
        heading.append(link);
    }
})();
