"use strict";
const base = "/api/tokens/mobile-pairings";
const byId = (id) => document.getElementById(id);
let expiryTimer;
const clearQr = () => {
    clearTimeout(expiryTimer);
    byId("qr").removeAttribute("src");
    byId("payload").value = "";
    byId("reveal").hidden = true;
};
async function api(path, options = {}) {
    const response = await fetch(path, {
        credentials: "same-origin", cache: "no-store", redirect: "error", ...options,
    });
    if (!response.ok) throw new Error("Request refused (" + response.status + "). Sign in as administrator over HTTPS.");
    return response.json();
}
async function refresh() {
    try {
        const rows = await api(base);
        byId("devices").replaceChildren();
        for (const row of rows) {
            const item = document.createElement("li");
            item.textContent = row.device_name + " — " + row.status + " — " + row.company_file;
            if (row.status === "pending" || row.status === "active") {
                const button = document.createElement("button");
                button.textContent = "Revoke";
                button.addEventListener("click", async () => {
                    if (!confirm("Revoke this device or unused pairing permanently?")) return;
                    try {
                        await api(base + "/" + encodeURIComponent(row.id) + "/revoke", {method: "POST"});
                        clearQr();
                        await refresh();
                    } catch (e) { byId("status").textContent = e.message; }
                });
                item.append(button);
            }
            byId("devices").append(item);
        }
        byId("status").textContent = "";
    } catch (e) { byId("status").textContent = e.message; }
}
byId("create").addEventListener("submit", async (event) => {
    event.preventDefault();
    clearQr();
    if (location.protocol !== "https:") {
        byId("status").textContent = "Open this page over trusted HTTPS first.";
        return;
    }
    const submit = event.target.querySelector("button");
    submit.disabled = true;
    try {
        const data = await api(base, {
            method: "POST", headers: {"Content-Type": "application/json"},
            body: JSON.stringify({device_name: byId("name").value}),
        });
        byId("qr").src = "data:image/svg+xml;base64," + data.qr_svg_base64;
        byId("payload").value = data.qr_payload;
        byId("reveal").hidden = false;
        expiryTimer = setTimeout(clearQr, 300000);
        await refresh();
    } catch (e) { byId("status").textContent = e.message; }
    finally { submit.disabled = false; }
});
byId("hide").addEventListener("click", clearQr);
byId("refresh").addEventListener("click", refresh);
addEventListener("pagehide", clearQr);
refresh();
