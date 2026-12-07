(() => {
    const icon = (path) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">${path}</svg>`;
    const copyIcon = icon('<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V4H4v12h4"/>');
    const checkIcon = icon('<path d="m5 12 4 4L19 6"/>');
    const errorIcon = icon('<path d="m6 6 12 12M6 18 18 6"/>');
    const translate = (key) => window.GOYO_CONFIG?.i18n?.[key] ?? key;
    let mermaidQueue = Promise.resolve();

    // The theme calls this hook on initial load and each theme toggle.
    window.initMermaid = () => {
        mermaidQueue = mermaidQueue.then(async () => {
            if (!window.mermaid) return;
            const nodes = [...document.querySelectorAll(".mermaid")];
            if (!nodes.length) return;
            const css = getComputedStyle(document.documentElement);
            const color = (token) => css.getPropertyValue(`--fi-${token}`).trim();
            mermaid.initialize({
                startOnLoad: false,
                theme: "base",
                themeVariables: {
                    darkMode: document.documentElement.dataset.theme === "goyo-dark",
                    background: color("bg01"),
                    primaryColor: color("bg02"),
                    primaryTextColor: color("fg02"),
                    primaryBorderColor: color("grey02"),
                    secondaryColor: color("bg00"),
                    secondaryTextColor: color("fg00"),
                    secondaryBorderColor: color("grey02"),
                    tertiaryColor: color("bg01"),
                    tertiaryTextColor: color("fg02"),
                    tertiaryBorderColor: color("grey02"),
                    lineColor: color("fg01"),
                    textColor: color("fg00"),
                    edgeLabelBackground: color("bg01"),
                    clusterBkg: color("bg00"),
                    clusterBorder: color("grey02"),
                    fontFamily: "monospace",
                },
            });
            nodes.forEach((node) => {
                node.dataset.source ??= node.textContent;
                node.style.minHeight = `${node.offsetHeight}px`;
                node.textContent = node.dataset.source;
                node.removeAttribute("data-processed");
            });
            try {
                await mermaid.run({ nodes });
            } finally {
                nodes.forEach((node) => { node.style.minHeight = ""; });
            }
        }).catch((error) => { console.error("Mermaid rendering failed:", error); });
        return mermaidQueue;
    };

    document.addEventListener("DOMContentLoaded", () => {
        const closeMenus = () => {
            if (document.activeElement?.closest(".navbar .dropdown")) {
                document.activeElement.blur();
            }
        };
        document.addEventListener("pointerdown", (event) => {
            if (!event.target.closest(".navbar .dropdown")) closeMenus();
        });
        document.addEventListener("keydown", (event) => {
            if (event.key === "Escape") closeMenus();
        });
        const feedback = document.createElement("span");
        feedback.className = "copy-feedback";
        feedback.setAttribute("role", "status");
        document.body.append(feedback);
        let feedbackTimer;

        document.querySelectorAll("pre > code, .install-code").forEach((code) => {
            const container = code.closest("pre, .install-code-block");
            container.querySelectorAll(".copy-code-button").forEach((button) => button.remove());
            const wrapper = document.createElement("div");
            wrapper.className = "code-copy-wrapper";
            container.before(wrapper);
            wrapper.append(container);
            const button = document.createElement("button");
            button.className = "fabric-copy-icon";
            button.type = "button";
            button.innerHTML = copyIcon;
            button.title = translate("copy");
            button.setAttribute("aria-label", translate("copy"));
            wrapper.append(button);
            button.addEventListener("click", async () => {
                button.disabled = true;
                let message;
                try {
                    if (!navigator.clipboard) throw new Error("Clipboard API unavailable; use HTTPS.");
                    await navigator.clipboard.writeText(code.innerText);
                    message = translate("copied");
                    button.innerHTML = checkIcon;
                } catch (error) {
                    console.error("Failed to copy code:", error);
                    message = translate("failed_to_copy");
                    button.innerHTML = errorIcon;
                }
                button.setAttribute("aria-label", message);
                button.title = message;
                clearTimeout(feedbackTimer);
                feedback.textContent = message;
                feedbackTimer = setTimeout(() => { feedback.textContent = ""; }, 2000);
                setTimeout(() => {
                    button.innerHTML = copyIcon;
                    button.title = translate("copy");
                    button.setAttribute("aria-label", translate("copy"));
                    button.disabled = false;
                }, 2000);
            });
        });

        const images = [...document.querySelectorAll('main img[src*="/images/showcase/"]')];
        images.forEach((image) => { image.dataset.lightSrc = image.src; });
        const syncImages = () => {
            const dark = document.documentElement.dataset.theme === "goyo-dark";
            images.forEach((image) => {
                image.src = dark
                    ? image.dataset.lightSrc.replace("/images/showcase/", "/images/showcase/dark/")
                    : image.dataset.lightSrc;
            });
        };
        syncImages();
        new MutationObserver(syncImages).observe(document.documentElement, {
            attributes: true, attributeFilter: ["data-theme"],
        });
    });
})();
