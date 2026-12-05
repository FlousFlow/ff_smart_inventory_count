/** @odoo-module */

// Keep the counting workflow fast without changing Odoo's list navigation globally.
const GRID_SELECTORS = [
    ".o_ff_inventory_count_lines",
    ".o_ff_quick_adjustment_lines",
];

function isVisible(element) {
    return Boolean(element.offsetWidth || element.offsetHeight || element.getClientRects().length);
}

function editableFields(row) {
    return [...row.querySelectorAll("input, select, textarea, [contenteditable='true']")].filter(
        (field) => !field.disabled && !field.readOnly && isVisible(field) && field.type !== "hidden"
    );
}

function focusField(field) {
    if (!field) {
        return;
    }
    window.setTimeout(() => {
        field.focus();
        field.select?.();
    }, 0);
}

function rows(grid) {
    return [...grid.querySelectorAll("tbody tr.o_data_row")].filter(isVisible);
}

document.addEventListener(
    "keydown",
    (event) => {
        if (event.isComposing || !(event.target instanceof HTMLElement)) {
            return;
        }
        const grid = GRID_SELECTORS.map((selector) => event.target.closest(selector)).find(Boolean);
        const row = event.target.closest("tr.o_data_row");
        if (!grid || !row) {
            return;
        }

        // Let Odoo's product autocomplete own navigation while its dropdown is open.
        // Otherwise the grid handler would steal ArrowUp/ArrowDown before the
        // user can select a product suggestion.
        if (
            ["ArrowUp", "ArrowDown", "Enter", "Escape"].includes(event.key)
            && document.querySelector(".o-autocomplete--dropdown-menu:not(.d-none)")
        ) {
            return;
        }

        const rowFields = editableFields(row);
        const fieldIndex = rowFields.indexOf(event.target);
        if (fieldIndex < 0) {
            return;
        }

        const gridRows = rows(grid);
        const rowIndex = gridRows.indexOf(row);
        let target;

        if (event.key === "ArrowUp" || event.key === "ArrowDown") {
            const nextRowIndex = rowIndex + (event.key === "ArrowDown" ? 1 : -1);
            target = editableFields(gridRows[nextRowIndex] || row)[fieldIndex];
        } else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
            // In RTL, left/right are mirrored so the key follows the visible grid direction.
            const rtl = getComputedStyle(grid).direction === "rtl";
            const delta = event.key === "ArrowRight" ? (rtl ? -1 : 1) : (rtl ? 1 : -1);
            target = rowFields[fieldIndex + delta];
        } else if (event.key === "Enter") {
            target = rowFields[fieldIndex + 1];
            if (!target) {
                const nextRow = gridRows[rowIndex + 1];
                target = nextRow ? editableFields(nextRow)[0] : null;
            }
        }

        if (!target) {
            // Keep Odoo's native Enter behavior on the last editable cell (it
            // creates a new line), then focus that new line's first field.
            if (event.key === "Enter") {
                window.setTimeout(() => {
                    const latestRows = rows(grid);
                    const latestRow = latestRows[latestRows.length - 1];
                    focusField(editableFields(latestRow)[0]);
                }, 0);
            }
            return;
        }
        event.preventDefault();
        event.stopImmediatePropagation();
        focusField(target);
    },
    true
);
