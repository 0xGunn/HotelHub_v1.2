(() => {
    const key = "hotelhub-theme";
    const root = document.documentElement;
    const systemTheme = window.matchMedia("(prefers-color-scheme: dark)");
    let preference = null;

    try {
        const saved = localStorage.getItem(key);
        if (saved === "light" || saved === "dark") preference = saved;
    } catch {
        // Giao diện vẫn đổi được nếu trình duyệt chặn bộ nhớ cục bộ.
    }

    function applyTheme() {
        const theme = preference ?? (systemTheme.matches ? "dark" : "light");
        root.dataset.theme = theme;

        const toggle = document.querySelector("[data-theme-toggle]");
        if (toggle) {
            toggle.setAttribute("aria-pressed", String(theme === "dark"));
            toggle.hidden = false;
        }

        for (const chart of document.querySelectorAll("[data-dark-src]")) {
            const source = theme === "dark" ? chart.dataset.darkSrc : chart.dataset.lightSrc;
            if (chart.getAttribute("src") !== source) chart.src = source;
        }
    }

    applyTheme();
    document.addEventListener("DOMContentLoaded", () => {
        document.querySelector("[data-theme-toggle]")?.addEventListener("click", () => {
            preference = root.dataset.theme === "dark" ? "light" : "dark";
            try {
                localStorage.setItem(key, preference);
            } catch {
                // Giữ lựa chọn trong trang hiện tại.
            }
            applyTheme();
        });
        applyTheme();
    });

    systemTheme.addEventListener("change", applyTheme);
})();
