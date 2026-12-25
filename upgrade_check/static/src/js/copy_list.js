// Copies the list shown on the Upgrade Check screen. Plain DOM code: it works the same in every Odoo version.
(function () {
    "use strict";

    // Browsers offer navigator.clipboard on HTTPS only; the selection also works on HTTP.
    function copySelection(element) {
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.selectAllChildren(element);
        const withPlainText = (ev) => {
            ev.clipboardData.setData("text/plain", element.textContent.trim());
            ev.preventDefault();
            ev.stopImmediatePropagation();
        };
        document.addEventListener("copy", withPlainText, true);
        const copied = document.execCommand("copy");
        document.removeEventListener("copy", withPlainText, true);
        if (copied) {
            selection.removeAllRanges();
        }
        return copied;
    }

    async function copy(element) {
        try {
            await navigator.clipboard.writeText(element.textContent.trim());
            return true;
        } catch (_error) {
            return copySelection(element);
        }
    }

    document.addEventListener("click", async (ev) => {
        const button = ev.target.closest && ev.target.closest(".o_upgrade_check_copy");
        if (!button) {
            return;
        }
        ev.preventDefault();
        ev.stopPropagation();
        const screen = button.closest(".o_upgrade_check");
        const copied = await copy(screen.querySelector(".o_upgrade_check_list"));
        screen.querySelector(".o_upgrade_check_copied").classList.toggle("d-none", !copied);
        screen.querySelector(".o_upgrade_check_failed").classList.toggle("d-none", copied);
    }, true);
})();
