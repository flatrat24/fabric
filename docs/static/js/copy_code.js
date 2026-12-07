const translator = (key) => (window.GOYO_CONFIG?.i18n?.[key] ?? key);

const COPY_ICON_SVG =
    '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>' +
    '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>' +
    "</svg>";

const CHECK_ICON_SVG =
    '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<polyline points="20 6 9 17 4 12"></polyline>' +
    "</svg>";

function makeIconCopyButton(getText, extraClass) {
    const button = document.createElement("button");
    button.className = "copy-code-button copy-icon-btn" + (extraClass ? " " + extraClass : "");
    button.type = "button";
    button.setAttribute("aria-label", translator("copy"));
    button.title = translator("copy");
    button.innerHTML = COPY_ICON_SVG;

    button.addEventListener("click", () => {
        if (!navigator.clipboard || button.dataset.busy) return;
        const textToCopy = getText().trim();
        if (!textToCopy) return;
        button.dataset.busy = "1";

        navigator.clipboard
            .writeText(textToCopy)
            .then(() => {
                button.innerHTML = CHECK_ICON_SVG;
                button.classList.add("is-copied");
                button.title = translator("copied");
                setTimeout(() => {
                    button.innerHTML = COPY_ICON_SVG;
                    button.classList.remove("is-copied");
                    button.title = translator("copy");
                    delete button.dataset.busy;
                }, 1600);
            })
            .catch(() => {
                delete button.dataset.busy;
            });
    });

    return button;
}

document.addEventListener("DOMContentLoaded", () => {
    if (!navigator.clipboard) return;

    // 1. Standard Markdown fenced code blocks (<pre><code>)
    document.querySelectorAll("pre > code").forEach((codeBlock) => {
        const pre = codeBlock.parentNode;
        if (!pre || pre.classList.contains("mermaid")) return;
        if (pre.querySelector(".copy-code-button")) return;

        const text = codeBlock.innerText || "";
        const lineCount = text.trimEnd().split("\n").length;
        if (lineCount <= 1) {
            pre.classList.add("pre-single-line");
        }
        const btn = makeIconCopyButton(() => codeBlock.innerText);
        pre.appendChild(btn);
    });

    // 2. Homepage Quick Commands sh blocks
    document.querySelectorAll(".install-code-block").forEach((block) => {
        const codeEl = block.querySelector(".install-code");
        const lineEl = block.querySelector(".install-code-line") || block;
        if (!codeEl || lineEl.querySelector(".copy-code-button")) return;
        const btn = makeIconCopyButton(() => codeEl.innerText, "copy-shell-button");
        lineEl.appendChild(btn);
    });
});

function copyToClipboard(text, button) {
    if (!navigator.clipboard) {
        alert("Clipboard not supported in this browser.");
        return;
    }
    if (button.dataset.busy) return;
    button.dataset.busy = "1";

    navigator.clipboard
        .writeText(text)
        .then(function () {
            let originalText = button.innerText;
            button.innerText = translator("copied");
            button.classList.add("btn-success");
            setTimeout(() => {
                button.innerText = originalText;
                button.classList.remove("btn-success");
                delete button.dataset.busy;
            }, 2000);
        })
        .catch(function () {
            delete button.dataset.busy;
        });
}

function copyURL(text, button) {
    if (!navigator.clipboard) {
        alert("Clipboard not supported in this browser.");
        return;
    }
    if (button.dataset.busy) return;
    button.dataset.busy = "1";

    const label = button.querySelector("span") || button;
    navigator.clipboard
        .writeText(text)
        .then(function () {
            let originalText = label.innerText;
            label.innerText = translator("copied");
            setTimeout(() => {
                label.innerText = originalText;
                delete button.dataset.busy;
            }, 2000);
        })
        .catch(function () {
            delete button.dataset.busy;
        });
}
